# trading/test_purchase_branches.py
# LB-05: Unit-Tests für Use Case 1 "Aktie kaufen" (PurchaseService.purchase).
# Projektteam: Otto Detki, Michael Öschlberger
#
# Ein Test pro alt-Zweig des Sequenzdiagramms docs/sequence_purchase.puml.
#
# Was ist gemockt und warum (LB-05, Abschnitt 4.1):
# - Accounts (Komponente banking): hat eigene Regeln und Seiteneffekte (Deckungsprüfung,
#   Buchung, Audit), die in banking/test_services.py getestet werden. Der Mock sitzt genau
#   dort, wo das Sequenzdiagramm aufhört: an der Schnittstelle Accounts.
# - StockLotManager (Depotposten-Repository): Ein echter Depotposten bräuchte ein echtes
#   Depot und eine echte Buchung aus banking. Der Mock hält den Test innerhalb von trading.
# - timezone in trading.services: "heute" wird festgelegt, damit der Test an jedem Tag
#   gleich läuft (patch dort, wo es verwendet wird).
# Echt bleibt das Modell Stock in der Testdatenbank: Die Reduktion der verfügbaren Menge
# und deren Rollback sind genau das, was hier geprüft wird.
from datetime import date, datetime
from decimal import Decimal
from unittest.mock import Mock, patch

from django.db import IntegrityError
from django.test import TestCase

from core.domain import AccountInfo, AccountType, BookingInfo, Channel, CustomerInfo
from core.errors import (
    AccessDenied,
    DailyPurchaseLimitReached,
    InsufficientFunds,
    InsufficientStock,
    StockNotFound,
)
from core.interfaces import Accounts
from trading.managers import StockLotManager
from trading.models import Stock, StockLot
from trading.services import PurchaseService

USER_ID = 42
ISIN_VOEST = "AT0000937503"
IBAN_GIRO = "AT611904300234573201"
IBAN_DEPOT = "AT611904300234573203"
TODAY = date(2026, 11, 27)

CUSTOMER = CustomerInfo(
    id=1, customer_number="10001", name="Max Mustermann", bank_name="Bank A",
    bank_bic="BKAAATWWXXX", group_name="Privatkunde", overdraft_limit=Decimal("0.00"),
)
DEPOT = AccountInfo(
    id=2, iban=IBAN_DEPOT, label="Depot Max", account_type=AccountType.CUSTODY,
    balance=Decimal("0.00"), customer_id=1, bank_bic="BKAAATWWXXX",
    overdraft_limit=Decimal("0.00"), reference_account_id=1,
)
GIRO = AccountInfo(
    id=1, iban=IBAN_GIRO, label="Girokonto Max", account_type=AccountType.CHECKING,
    balance=Decimal("1000.00"), customer_id=1, bank_bic="BKAAATWWXXX",
    overdraft_limit=Decimal("0.00"),
)
BOOKING = BookingInfo(
    id=99, account_iban=IBAN_GIRO, value_date=TODAY, text="Aktienkauf 10 × voestalpine AG",
    amount=Decimal("-254.00"), executed_at=datetime(2026, 11, 27, 10, 0),
    channel=Channel.NETBANKING, counterparty_iban=IBAN_DEPOT,
)


class TestPurchaseBranches(TestCase):
    def setUp(self) -> None:
        # echte Aktie in der Testdatenbank: echter Kurs, echte verfügbare Menge
        self.voest = Stock.objects.create(isin=ISIN_VOEST, name="voestalpine AG",
                                          available_quantity=100, price=Decimal("25.40"))

        # spec: der Mock kennt nur die Methoden des Interfaces Accounts (Tippfehler = Testfehler)
        self.accounts = Mock(spec=Accounts)
        self.accounts.find_customer.return_value = CUSTOMER
        self.accounts.get_account.return_value = DEPOT
        self.accounts.get_account_by_id.return_value = GIRO
        self.accounts.debit.return_value = BOOKING

        # Depotposten-Repository: liefert ein nicht gespeichertes StockLot zurück
        self.lots = Mock(spec=StockLotManager)
        self.lots.exists_for_day.return_value = False
        self.lots.create.side_effect = lambda **fields: StockLot(id=7, **fields)

        # "heute" festlegen, und zwar dort, wo es verwendet wird: in trading.services
        patcher = patch("trading.services.timezone")
        self.timezone = patcher.start()
        self.addCleanup(patcher.stop)
        self.timezone.localdate.return_value = TODAY

        # Abhängigkeiten über den Konstruktor, wie im Container
        self.service = PurchaseService(accounts=self.accounts, lot_repo=self.lots)

    def _available(self) -> int:
        return Stock.objects.get(pk=self.voest.id).available_quantity

    # -- alt: Deckung vorhanden (Hauptablauf) ----------------------------------

    def test_purchase_debits_reference_account_and_creates_lot(self) -> None:
        result = self.service.purchase(USER_ID, IBAN_DEPOT, ISIN_VOEST, 10)

        # banking wurde genau einmal angewiesen, das Referenz-Girokonto zu belasten
        self.accounts.debit.assert_called_once_with(
            GIRO.id,
            Decimal("254.00"),                                  # 10 × 25,40
            "Aktienkauf 10 × voestalpine AG",
            channel=Channel.NETBANKING,
            user_id=USER_ID,
            action="STOCK_PURCHASE",
            counterparty_iban=IBAN_DEPOT,
            details=f"ISIN {ISIN_VOEST}, 10 Stück zu 25.40 EUR, Depot {IBAN_DEPOT}",
        )
        # Depotposten mit Kaufdatum, Menge, Kaufkurs und Verweis auf die Lastschrift
        self.lots.create.assert_called_once_with(
            custody_account_id=DEPOT.id,
            stock_id=self.voest.id,
            booking_id=BOOKING.id,
            purchase_date=TODAY,
            quantity=10,
            purchase_price=Decimal("25.40"),
        )
        self.assertEqual(self._available(), 90)
        self.assertEqual(result.lot.purchase_value, Decimal("254.00"))
        self.assertEqual(result.booking, BOOKING)

    # -- alt: Deckung fehlt (UC1 Ablauf 6a) ------------------------------------

    def test_insufficient_funds_rolls_back_everything(self) -> None:
        self.accounts.debit.side_effect = InsufficientFunds("Keine ausreichende Deckung.")

        with self.assertRaises(InsufficientFunds):
            self.service.purchase(USER_ID, IBAN_DEPOT, ISIN_VOEST, 10)

        self.assertEqual(self._available(), 100)     # Reduktion zurückgerollt
        self.lots.create.assert_not_called()         # kein Depotposten

    # -- alt: nicht genug Stück verfügbar (UC1 Ablauf 6b) ----------------------

    def test_insufficient_stock_never_touches_account(self) -> None:
        with self.assertRaises(InsufficientStock):
            self.service.purchase(USER_ID, IBAN_DEPOT, ISIN_VOEST, 101)

        self.accounts.debit.assert_not_called()
        self.lots.create.assert_not_called()
        self.assertEqual(self._available(), 100)

    # -- alt: heute schon gekauft (UC1 Ablauf 6c, FA-23) -----------------------

    def test_second_purchase_today_is_rejected_before_debit(self) -> None:
        self.lots.exists_for_day.return_value = True

        with self.assertRaises(DailyPurchaseLimitReached):
            self.service.purchase(USER_ID, IBAN_DEPOT, ISIN_VOEST, 10)

        self.lots.exists_for_day.assert_called_once_with(DEPOT.id, self.voest.id, TODAY)
        self.accounts.debit.assert_not_called()
        self.assertEqual(self._available(), 100)

    def test_parallel_purchase_hits_unique_constraint(self) -> None:
        # Ein paralleler Kauf war schneller: der Unique-Constraint greift beim Anlegen
        self.lots.create.side_effect = IntegrityError("one_purchase_per_stock_per_day")

        with self.assertRaises(DailyPurchaseLimitReached):
            self.service.purchase(USER_ID, IBAN_DEPOT, ISIN_VOEST, 10)

        self.assertEqual(self._available(), 100)     # ganze Transaktion zurückgerollt

    # -- alt: Aktie unbekannt ---------------------------------------------------

    def test_unknown_stock_never_touches_account(self) -> None:
        with self.assertRaises(StockNotFound):
            self.service.purchase(USER_ID, IBAN_DEPOT, "XX0000000000", 10)

        self.accounts.debit.assert_not_called()

    # -- alt: Depot gehört einem anderen Kunden ---------------------------------

    def test_foreign_custody_account_is_denied(self) -> None:
        self.accounts.find_customer.return_value = CustomerInfo(
            id=5, customer_number="10002", name="Erika Musterfrau", bank_name="Bank A",
            bank_bic="BKAAATWWXXX", group_name="Privatkunde", overdraft_limit=Decimal("0.00"),
        )

        with self.assertRaises(AccessDenied):
            self.service.purchase(USER_ID, IBAN_DEPOT, ISIN_VOEST, 10)

        self.accounts.get_account_by_id.assert_not_called()   # Referenzkonto nie gelesen
        self.accounts.debit.assert_not_called()
