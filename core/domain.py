# core/domain.py
# Records (DTOs), die zwischen den Komponenten ausgetauscht werden.
# Projektteam: Otto Detki, Michael Öschlberger
#
# Regeln:
# - Records sind unveränderlich (frozen=True): Hat ein Record eine Komponentengrenze
#   überquert, darf er sich beim Aufrufer nicht mehr ändern.
# - slots=True: kein __dict__ je Instanz -> kleiner und schneller.
# - Keine Django-Modelle in Records: nur einfache Python-Typen.
# - Geldbeträge immer als Decimal (centgenau), nie als float.
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Optional


class Channel(StrEnum):
    """Kanal, über den eine Buchung entsteht (FA-32). Werte wie banking.models.Channel."""

    BRANCH = "BRANCH"
    ATM = "ATM"
    NETBANKING = "NETBANKING"


class AccountType(StrEnum):
    """Kontoarten des Produktportfolios (FA-03)."""

    CHECKING = "CHECKING"
    SAVING = "SAVING"
    CUSTODY = "CUSTODY"


# ---------------------------------------------------------------------------
# Konten und Kunden (Komponente banking)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CustomerInfo:
    """Kunde, wie ihn andere Komponenten sehen (FA-02)."""

    id: int
    customer_number: str
    name: str
    bank_name: str
    bank_bic: str
    group_name: str
    overdraft_limit: Decimal


@dataclass(frozen=True, slots=True)
class AccountInfo:
    """Konto mit Saldo und den Angaben, die für Deckungs- und Kontoartregeln nötig sind."""

    id: int
    iban: str
    label: str
    account_type: AccountType
    balance: Decimal
    customer_id: int
    bank_bic: str
    # Überziehungsrahmen: beim Girokonto aus der Kundengruppe (FA-06), sonst 0,00
    overdraft_limit: Decimal
    # nur bei Sparkonto und Depot gesetzt (FA-04)
    reference_account_id: Optional[int] = None

    @property
    def available_funds(self) -> Decimal:
        """Verfügbarer Betrag = Saldo + Überziehungsrahmen."""
        return self.balance + self.overdraft_limit


@dataclass(frozen=True, slots=True)
class BookingInfo:
    """Eine Buchung (Umsatz) auf genau einem Konto (FA-30)."""

    id: int
    account_iban: str
    value_date: date
    text: str
    amount: Decimal          # > 0 Gutschrift, < 0 Lastschrift
    executed_at: datetime
    channel: Channel
    counterparty_iban: str = ""
    counterparty_bic: str = ""

    @property
    def is_credit(self) -> bool:
        return self.amount > 0


@dataclass(frozen=True, slots=True)
class TransferRequest:
    """Eingabe für Use Case 2: Überweisung durchführen (FA-10)."""

    source_iban: str
    target_iban: str
    amount: Decimal
    text: str
    channel: Channel = Channel.NETBANKING
    payment_reference: str = ""
    remittance_purpose: str = ""


@dataclass(frozen=True, slots=True)
class TransferResult:
    """Ergebnis einer Überweisung: je eine Buchung auf Quell- und Zielkonto (FA-12)."""

    debit: BookingInfo
    credit: BookingInfo


# ---------------------------------------------------------------------------
# Wertpapierhandel (Komponente trading)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class StockInfo:
    """Handelbare Aktie (FA-05)."""

    id: int
    isin: str
    name: str
    price: Decimal
    available_quantity: int


@dataclass(frozen=True, slots=True)
class PurchaseQuote:
    """Kaufvorschau für die Bestätigung (UC1, Schritt 4). Es wird noch nichts gebucht."""

    stock: StockInfo
    quantity: int
    total: Decimal
    custody_account: AccountInfo
    reference_account: AccountInfo


@dataclass(frozen=True, slots=True)
class LotInfo:
    """Depotposten: ein Kauf mit Kaufdatum, Menge und Kaufkurs (FA-22)."""

    id: int
    stock: StockInfo
    quantity: int
    purchase_price: Decimal
    purchase_date: date
    booking_id: Optional[int] = None

    @property
    def purchase_value(self) -> Decimal:
        return self.purchase_price * self.quantity

    @property
    def current_value(self) -> Decimal:
        """Bewertung zum aktuellen Kurs (Basis für die Depotübersicht, FA-24)."""
        return self.stock.price * self.quantity


@dataclass(frozen=True, slots=True)
class PurchaseResult:
    """Ergebnis eines Aktienkaufs: neuer Depotposten und Lastschrift am Referenz-Girokonto."""

    lot: LotInfo
    booking: BookingInfo
