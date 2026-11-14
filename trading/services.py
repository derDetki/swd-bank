# trading/services.py
# Geschäftslogik der Komponente trading (Wertpapierhandel).
# Projektteam: Otto Detki, Michael Öschlberger
#
#   StockService    -> erfüllt core.interfaces.StockCatalog (Adapter für das Modell Stock)
#   PurchaseService -> erfüllt core.interfaces.StockTrading (Use Case 1 Aktie kaufen)
#
# Abhängigkeitsregel: diese Datei importiert nur aus core und aus trading,
# NIE aus banking. Konten erreicht der PurchaseService über das Interface
# core.interfaces.Accounts, das ihm der Container im Konstruktor übergibt.
from decimal import Decimal
from typing import Optional

from django.db import IntegrityError, transaction
from django.utils import timezone

from core.domain import (
    AccountInfo,
    AccountType,
    Channel,
    LotInfo,
    PurchaseQuote,
    PurchaseResult,
    StockInfo,
)
from core.errors import (
    AccessDenied,
    AccountNotFound,
    DailyPurchaseLimitReached,
    InsufficientStock,
    InvalidInput,
    StockNotFound,
)
from core.interfaces import Accounts
from trading.models import Stock, StockLot

CENT = Decimal("0.01")


def validate_quantity(quantity) -> int:
    """Stückzahl muss eine ganze Zahl größer 0 sein (UC1 Ablauf 3a)."""
    if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
        raise InvalidInput("Die Stückzahl muss eine ganze Zahl größer 0 sein.")
    return quantity


def to_stock_info(stock: Stock) -> StockInfo:
    """Modell -> Record."""
    return StockInfo(
        id=stock.id,
        isin=stock.isin,
        name=stock.name,
        price=stock.price,
        available_quantity=stock.available_quantity,
    )


def to_lot_info(lot: StockLot, stock: Stock) -> LotInfo:
    return LotInfo(
        id=lot.id,
        stock=to_stock_info(stock),
        quantity=lot.quantity,
        purchase_price=lot.purchase_price,
        purchase_date=lot.purchase_date,
        booking_id=lot.booking_id,
    )


# ---------------------------------------------------------------------------
# StockService: Adapter für das Interface StockCatalog
# ---------------------------------------------------------------------------

class StockService:
    """Liste handelbarer Aktien (Interface core.interfaces.StockCatalog)."""

    def __init__(self, repo=None):
        # Standard ist Stock.objects; Tests können einen Mock übergeben
        self.repo = repo if repo is not None else Stock.objects

    def get_tradable_stocks(self) -> list[StockInfo]:
        return [to_stock_info(stock) for stock in self.repo.tradable()]

    def get_stock(self, isin: str) -> Optional[StockInfo]:
        stock = self.repo.get_by_isin(isin)
        return to_stock_info(stock) if stock else None


# ---------------------------------------------------------------------------
# PurchaseService: Use Case 1 Aktie kaufen
# ---------------------------------------------------------------------------

class PurchaseService:
    """Aktienkauf aus dem Depot (Interface core.interfaces.StockTrading)."""

    def __init__(self, accounts: Accounts, repo=None, lot_repo=None):
        # Benötigte Schnittstelle (Socket im Komponentendiagramm): wird von außen
        # übergeben (Inversion of Control). Welche Klasse dahintersteckt, entscheidet
        # its_project/containers.py.
        self.accounts = accounts
        self.repo = repo if repo is not None else Stock.objects
        self.lot_repo = lot_repo if lot_repo is not None else StockLot.objects

    def quote(self, user_id: int, custody_iban: str, isin: str, quantity: int) -> PurchaseQuote:
        quantity = validate_quantity(quantity)
        custody, reference = self._custody_of(user_id, custody_iban)
        stock = self._stock(isin)
        if quantity > stock.available_quantity:
            raise InsufficientStock(isin, quantity, stock.available_quantity)
        info = to_stock_info(stock)
        return PurchaseQuote(
            stock=info,
            quantity=quantity,
            total=(info.price * quantity).quantize(CENT),
            custody_account=custody,
            reference_account=reference,
        )

    def purchase(
        self,
        user_id: int,
        custody_iban: str,
        isin: str,
        quantity: int,
        channel: Channel = Channel.NETBANKING,
    ) -> PurchaseResult:
        quantity = validate_quantity(quantity)
        custody, reference = self._custody_of(user_id, custody_iban)
        stock = self._stock(isin)
        today = timezone.localdate()

        # Ablauf 6c früh erkennen; die eigentliche Absicherung gegen parallele Käufe
        # ist der Unique-Constraint auf StockLot (siehe IntegrityError unten).
        if self.lot_repo.exists_for_day(custody.id, stock.id, today):
            raise DailyPurchaseLimitReached("Diese Aktie wurde heute bereits für dieses Depot gekauft.")

        try:
            # UC1 Schritt 7: alles oder nichts (FA-22, NFA-03)
            with transaction.atomic():
                # 1. verfügbare Menge reduzieren (bedingtes UPDATE, kein Überverkauf)
                if not self.repo.reduce_if_available(stock.id, quantity):
                    current = self.repo.get_by_id(stock.id)
                    raise InsufficientStock(isin, quantity, current.available_quantity)  # 6b

                # Kurs innerhalb der Transaktion lesen: gilt als Ausführungskurs
                stock = self.repo.get_by_id(stock.id)
                total = (stock.price * quantity).quantize(CENT)

                # 2. Referenz-Girokonto belasten (über das Interface Accounts).
                #    Läuft in unserer Transaktion mit; wirft InsufficientFunds (6a).
                booking = self.accounts.debit(
                    reference.id,
                    total,
                    f"Aktienkauf {quantity} × {stock.name}",
                    channel=channel,
                    user_id=user_id,
                    action="STOCK_PURCHASE",
                    counterparty_iban=custody.iban,
                    details=f"ISIN {stock.isin}, {quantity} Stück zu {stock.price} EUR, Depot {custody.iban}",
                )

                # 3. Depotposten anlegen (Kaufdatum, Menge, Kaufkurs, Verweis auf die Lastschrift)
                lot = self.lot_repo.create(
                    custody_account_id=custody.id,
                    stock_id=stock.id,
                    booking_id=booking.id,
                    purchase_date=today,
                    quantity=quantity,
                    purchase_price=stock.price,
                )
        except IntegrityError as exc:
            # Unique-Constraint "one_purchase_per_stock_per_day" hat gegriffen: ein
            # paralleler Kauf war schneller. Die Transaktion ist bereits zurückgerollt.
            raise DailyPurchaseLimitReached(
                "Diese Aktie wurde heute bereits für dieses Depot gekauft."
            ) from exc

        return PurchaseResult(lot=to_lot_info(lot, stock), booking=booking)

    def get_lots(self, user_id: int, custody_iban: str) -> list[LotInfo]:
        custody, _ = self._custody_of(user_id, custody_iban)
        return [to_lot_info(lot, lot.stock) for lot in self.lot_repo.of_custody_account(custody.id)]

    # -- Hilfsmethoden -------------------------------------------------------

    def _custody_of(self, user_id: int, custody_iban: str) -> tuple[AccountInfo, AccountInfo]:
        """Depot des angemeldeten Kunden samt Referenz-Girokonto, sonst Fehler."""
        customer = self.accounts.find_customer(user_id)
        if customer is None:
            raise AccessDenied("Der Benutzer ist keinem Kunden zugeordnet.")
        custody = self.accounts.get_account(custody_iban)
        if custody is None or custody.account_type != AccountType.CUSTODY:
            raise AccountNotFound("Das Depot existiert nicht.")
        if custody.customer_id != customer.id:
            raise AccessDenied("Das Depot gehört nicht dem angemeldeten Kunden.")
        reference = self.accounts.get_account_by_id(custody.reference_account_id)
        if reference is None:
            raise AccountNotFound("Das Referenz-Girokonto des Depots existiert nicht.")
        return custody, reference

    def _stock(self, isin: str) -> Stock:
        stock = self.repo.get_by_isin(isin)
        if stock is None:
            raise StockNotFound(f"Keine handelbare Aktie mit ISIN {isin}.")
        return stock
