# banking/services.py
# Geschäftslogik der Komponente banking (Konten & Zahlungsverkehr).
# Projektteam: Otto Detki, Michael Öschlberger
#
#   AccountService  -> erfüllt core.interfaces.Accounts      (Adapter für die Konten-Modelle)
#   TransferService -> erfüllt core.interfaces.FundsTransfer (Use Case 2 Überweisung)
#
# Beide Services erben NICHT von den Interfaces; sie erfüllen sie strukturell.
# Nach außen gehen nur Records aus core.domain, nie Modelle.
from decimal import Decimal
from typing import Optional

from django.core.exceptions import ObjectDoesNotExist
from django.db import transaction

from banking.models import (
    Account,
    AuditEntry,
    CheckingAccount,
    CustodyAccount,
    Customer,
    SavingAccount,
    Transaction,
)
from core.domain import (
    AccountInfo,
    AccountType,
    BookingInfo,
    Channel,
    CustomerInfo,
    TransferRequest,
    TransferResult,
)
from core.errors import (
    AccessDenied,
    AccountNotFound,
    InsufficientFunds,
    InvalidInput,
    TransferNotAllowed,
)

ZERO = Decimal("0.00")
CENT = Decimal("0.01")

_TYPE_BY_CLASS = {
    CheckingAccount: AccountType.CHECKING,
    SavingAccount: AccountType.SAVING,
    CustodyAccount: AccountType.CUSTODY,
}


# ---------------------------------------------------------------------------
# Hilfsfunktionen: Validierung, Fachregeln, Umwandlung Modell -> Record
# ---------------------------------------------------------------------------

def validate_amount(amount) -> Decimal:
    """Betrag > 0 und centgenau (höchstens zwei Nachkommastellen), sonst InvalidInput."""
    if isinstance(amount, bool) or not isinstance(amount, (Decimal, int)):
        raise InvalidInput("Der Betrag muss als Decimal angegeben werden.")
    amount = Decimal(amount)
    if not amount.is_finite() or amount <= 0:
        raise InvalidInput("Der Betrag muss größer als 0,00 € sein.")
    if amount != amount.quantize(CENT):
        raise InvalidInput("Der Betrag darf höchstens zwei Nachkommastellen haben.")
    return amount.quantize(CENT)


def check_transfer_rules(source: AccountInfo, target: AccountInfo) -> None:
    """Verträglichkeit der Kontoarten (FA-11, UC2 Abläufe 7b und 7c).

    Arbeitet nur mit Records -> ohne Datenbank testbar.
    """
    if AccountType.CUSTODY in (source.account_type, target.account_type):
        raise TransferNotAllowed("Ein Depot nimmt nicht an Überweisungen teil.")
    if source.account_type == AccountType.SAVING and target.id != source.reference_account_id:
        raise TransferNotAllowed("Ein Sparkonto überweist nur auf sein Referenz-Girokonto.")
    if target.account_type == AccountType.SAVING and source.id != target.reference_account_id:
        raise TransferNotAllowed(
            "Auf ein Sparkonto kann nur von seinem Referenz-Girokonto überwiesen werden."
        )


def _specific(account: Account) -> Account:
    """Liefert die konkrete Kontoart (Girokonto, Sparkonto oder Depot) zu einem Konto.

    Ein Objekt aus Account.objects ist nur die Basisklasse; die Kontoart steckt in der
    Kindtabelle und ist über die Rückwärts-Beziehung (z. B. account.savingaccount) erreichbar.
    """
    if isinstance(account, tuple(_TYPE_BY_CLASS)):
        return account
    for attr in ("checkingaccount", "savingaccount", "custodyaccount"):
        try:
            return getattr(account, attr)
        except ObjectDoesNotExist:
            continue
    raise ValueError(f"Konto {account.iban} hat keine Kontoart.")


def to_account_info(account: Account) -> AccountInfo:
    """Modell -> Record. Der Überziehungsrahmen gilt nur für Girokonten (FA-06)."""
    specific = _specific(account)
    account_type = _TYPE_BY_CLASS[type(specific)]
    customer = account.customer
    overdraft = customer.group.overdraft_limit if account_type == AccountType.CHECKING else ZERO
    return AccountInfo(
        id=account.id,
        iban=account.iban,
        label=account.label,
        account_type=account_type,
        balance=account.balance,
        customer_id=account.customer_id,
        bank_bic=customer.bank.bic,
        overdraft_limit=overdraft,
        reference_account_id=getattr(specific, "reference_account_id", None),
    )


def to_customer_info(customer: Customer) -> CustomerInfo:
    return CustomerInfo(
        id=customer.id,
        customer_number=customer.customer_number,
        name=customer.name,
        bank_name=customer.bank.name,
        bank_bic=customer.bank.bic,
        group_name=customer.group.name,
        overdraft_limit=customer.group.overdraft_limit,
    )


def to_booking_info(booking: Transaction, iban: str) -> BookingInfo:
    return BookingInfo(
        id=booking.id,
        account_iban=iban,
        value_date=booking.value_date,
        text=booking.text,
        amount=booking.amount,
        executed_at=booking.executed_at,
        channel=Channel(booking.channel),
        counterparty_iban=booking.counterparty_iban,
        counterparty_bic=booking.counterparty_bic,
    )


# ---------------------------------------------------------------------------
# AccountService: Adapter für das Interface Accounts
# ---------------------------------------------------------------------------

class AccountService:
    """Konten und Kunden für andere Komponenten (Interface core.interfaces.Accounts)."""

    def __init__(self, repo=None, customer_repo=None, booking_repo=None, audit_repo=None):
        # Standard sind die echten Manager; Tests können Fakes/Mocks übergeben
        self.repo = repo if repo is not None else Account.objects
        self.customer_repo = customer_repo if customer_repo is not None else Customer.objects
        self.booking_repo = booking_repo if booking_repo is not None else Transaction.objects
        self.audit_repo = audit_repo if audit_repo is not None else AuditEntry.objects

    def find_customer(self, user_id: int) -> Optional[CustomerInfo]:
        customer = self.customer_repo.get_by_user(user_id)
        return to_customer_info(customer) if customer else None

    def get_accounts(self, user_id: int) -> list[AccountInfo]:
        return [to_account_info(account) for account in self.repo.of_user(user_id)]

    def get_account(self, iban: str) -> Optional[AccountInfo]:
        account = self.repo.get_by_iban(iban)
        return to_account_info(account) if account else None

    def get_account_by_id(self, account_id: int) -> Optional[AccountInfo]:
        account = self.repo.get_by_id(account_id)
        return to_account_info(account) if account else None

    def get_bookings(self, iban: str, limit: int = 50) -> list[BookingInfo]:
        return [to_booking_info(booking, iban) for booking in self.booking_repo.of_iban(iban, limit)]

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
        amount = validate_amount(amount)
        channel = Channel(channel)
        # transaction.atomic: läuft der Aufrufer (z. B. der Aktienkauf) schon in einer
        # Transaktion, wird dies ein Savepoint darin -> alles oder nichts für den Aufrufer.
        with transaction.atomic():
            account = self.repo.get_by_id(account_id)
            if account is None:
                raise AccountNotFound("Das Konto existiert nicht.")
            info = to_account_info(account)
            if info.account_type == AccountType.CUSTODY:
                raise TransferNotAllowed("Ein Depot hat kein Geldkonto und kann nicht belastet werden.")
            if not self.repo.debit_if_covered(info.id, amount, info.overdraft_limit):
                raise InsufficientFunds(f"Keine ausreichende Deckung auf {info.iban}.")
            booking = self.booking_repo.create(
                account_id=info.id,
                text=text,
                amount=-amount,
                channel=channel.value,
                counterparty_iban=counterparty_iban,
            )
            self.audit_repo.create(
                user_id=user_id,
                channel=channel.value,
                action=action,
                source_account_id=info.id,
                amount=amount,
                details=details or text,
            )
        return to_booking_info(booking, info.iban)


# ---------------------------------------------------------------------------
# TransferService: Use Case 2 Überweisung durchführen
# ---------------------------------------------------------------------------

class TransferService:
    """Überweisung zwischen zwei Konten des Verbunds (Interface core.interfaces.FundsTransfer)."""

    def __init__(self, repo=None, customer_repo=None, booking_repo=None, audit_repo=None):
        self.repo = repo if repo is not None else Account.objects
        self.customer_repo = customer_repo if customer_repo is not None else Customer.objects
        self.booking_repo = booking_repo if booking_repo is not None else Transaction.objects
        self.audit_repo = audit_repo if audit_repo is not None else AuditEntry.objects

    def transfer(self, user_id: int, request: TransferRequest) -> TransferResult:
        # UC2 Schritt 4: Eingaben prüfen (Ablauf 4a)
        amount = validate_amount(request.amount)
        text = request.text.strip()
        if not text:
            raise InvalidInput("Bitte einen Buchungstext angeben.")
        if request.source_iban == request.target_iban:
            raise InvalidInput("Quell- und Zielkonto dürfen nicht gleich sein.")
        channel = Channel(request.channel)

        # UC2 Schritt 7 und 8: prüfen und buchen in EINER Transaktion (FA-12, NFA-03).
        # Jede Exception in diesem Block rollt alles zurück -> keine Teilbuchungen.
        with transaction.atomic():
            customer = self.customer_repo.get_by_user(user_id)
            source = self.repo.get_by_iban(request.source_iban)
            if source is None:
                raise AccountNotFound("Das Quellkonto existiert nicht.")
            if customer is None or source.customer_id != customer.id:
                raise AccessDenied("Das Quellkonto gehört nicht dem angemeldeten Kunden.")
            target = self.repo.get_by_iban(request.target_iban)
            if target is None:
                raise AccountNotFound("Zielkonto unbekannt.")          # Ablauf 4b

            src = to_account_info(source)
            tgt = to_account_info(target)
            check_transfer_rules(src, tgt)                            # Abläufe 7b, 7c

            # Konten immer in derselben Reihenfolge (nach ID) ändern: so können sich
            # zwei gegenläufige Überweisungen A->B und B->A nicht gegenseitig blockieren.
            for account_id in sorted((src.id, tgt.id)):
                if account_id == src.id:
                    if not self.repo.debit_if_covered(src.id, amount, src.overdraft_limit):
                        raise InsufficientFunds("Keine ausreichende Deckung.")   # Ablauf 7a
                else:
                    self.repo.credit(tgt.id, amount)

            debit = self.booking_repo.create(
                account_id=src.id,
                text=text,
                amount=-amount,
                channel=channel.value,
                payment_reference=request.payment_reference,
                remittance_purpose=request.remittance_purpose,
                counterparty_iban=tgt.iban,
                counterparty_bic=tgt.bank_bic,
            )
            credit = self.booking_repo.create(
                account_id=tgt.id,
                text=text,
                amount=amount,
                channel=channel.value,
                payment_reference=request.payment_reference,
                remittance_purpose=request.remittance_purpose,
                counterparty_iban=src.iban,
                counterparty_bic=src.bank_bic,
            )
            self.audit_repo.create(
                user_id=user_id,
                channel=channel.value,
                action="TRANSFER",
                source_account_id=src.id,
                target_account_id=tgt.id,
                amount=amount,
                details=text,
            )
        return TransferResult(
            debit=to_booking_info(debit, src.iban),
            credit=to_booking_info(credit, tgt.iban),
        )
