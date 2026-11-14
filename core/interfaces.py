# core/interfaces.py
# Schnittstellen (Protocols) zwischen den Komponenten.
# Projektteam: Otto Detki, Michael Öschlberger
#
# - Nur Methodensignaturen, keine Implementierung.
# - Parameter und Rückgabewerte sind Records aus core.domain oder einfache Typen,
#   niemals Django-Modelle.
# - Der angemeldete Benutzer wird als user_id (int) übergeben, nicht als Modell.
# - Ein Service erfüllt ein Protocol strukturell: er erbt NICHT davon, sondern hat
#   einfach Methoden mit diesen Namen und Signaturen.
# - @runtime_checkable erlaubt isinstance(service, Accounts); geprüft wird dabei
#   nur, ob die Methoden existieren, nicht ihre Parameter.
from decimal import Decimal
from typing import Optional, Protocol, runtime_checkable

from core.domain import (
    AccountInfo,
    BookingInfo,
    Channel,
    CustomerInfo,
    LotInfo,
    PurchaseQuote,
    PurchaseResult,
    StockInfo,
    TransferRequest,
    TransferResult,
)


@runtime_checkable
class Accounts(Protocol):
    """Konten und Kunden. Angeboten von: banking (AccountService). Genutzt von: trading."""

    def find_customer(self, user_id: int) -> Optional[CustomerInfo]:
        """Kunde, der mit dem Benutzer `user_id` verknüpft ist, oder None."""
        ...

    def get_accounts(self, user_id: int) -> list[AccountInfo]:
        """Alle Konten des Kunden, der mit `user_id` verknüpft ist."""
        ...

    def get_account(self, iban: str) -> Optional[AccountInfo]:
        """Konto zur IBAN (beliebige Bank des Verbunds) oder None."""
        ...

    def get_account_by_id(self, account_id: int) -> Optional[AccountInfo]:
        """Konto zur internen ID oder None (z. B. das Referenz-Girokonto eines Depots)."""
        ...

    def get_bookings(self, iban: str, limit: int = 50) -> list[BookingInfo]:
        """Die letzten Buchungen eines Kontos, neueste zuerst."""
        ...

    def debit(
        self,
        account_id: int,
        amount: Decimal,
        text: str,
        *,
        channel: Channel,
        user_id: Optional[int],
        action: str,
        counterparty_iban: str = "",
        details: str = "",
    ) -> BookingInfo:
        """Lastschrift über `amount` inkl. Deckungsprüfung, Buchung und Audit-Eintrag.

        Läuft atomar. Wird debit innerhalb einer Transaktion des Aufrufers aufgerufen,
        wird sie Teil dieser Transaktion: bricht der Aufrufer ab, wird auch die
        Lastschrift zurückgerollt.
        Wirft InsufficientFunds, InvalidInput, AccountNotFound oder TransferNotAllowed
        und schreibt im Fehlerfall nichts.
        """
        ...


@runtime_checkable
class FundsTransfer(Protocol):
    """Use Case 2 Überweisung durchführen. Angeboten von: banking (TransferService)."""

    def transfer(self, user_id: int, request: TransferRequest) -> TransferResult:
        """Führt die Überweisung atomar aus (Lastschrift, Gutschrift, zwei Buchungen, Audit).

        Wirft InvalidInput, AccountNotFound, AccessDenied, TransferNotAllowed oder
        InsufficientFunds; im Fehlerfall wird nichts geschrieben.
        """
        ...


@runtime_checkable
class StockCatalog(Protocol):
    """Liste handelbarer Aktien. Angeboten von: trading (StockService)."""

    def get_tradable_stocks(self) -> list[StockInfo]:
        """Alle Aktien mit verfügbarer Menge > 0 (UC1, Schritt 2)."""
        ...

    def get_stock(self, isin: str) -> Optional[StockInfo]:
        """Aktie zur ISIN oder None."""
        ...


@runtime_checkable
class StockTrading(Protocol):
    """Use Case 1 Aktie kaufen. Angeboten von: trading (PurchaseService)."""

    def quote(self, user_id: int, custody_iban: str, isin: str, quantity: int) -> PurchaseQuote:
        """Kaufvorschau mit Gesamtbetrag und Referenz-Girokonto (UC1, Schritt 4). Bucht nichts."""
        ...

    def purchase(
        self,
        user_id: int,
        custody_iban: str,
        isin: str,
        quantity: int,
        channel: Channel = Channel.NETBANKING,
    ) -> PurchaseResult:
        """Führt den Kauf atomar aus (UC1, Schritt 6 und 7).

        Wirft InvalidInput, AccountNotFound, AccessDenied, StockNotFound,
        InsufficientStock, InsufficientFunds oder DailyPurchaseLimitReached;
        im Fehlerfall wird nichts geschrieben.
        """
        ...

    def get_lots(self, user_id: int, custody_iban: str) -> list[LotInfo]:
        """Alle Depotposten eines Depots mit Bewertung zum aktuellen Kurs (FA-24)."""
        ...
