# banking/models.py
# Stammdaten (Bank, Kundengruppe, Kunde, Konten) und Bewegungsdaten
# (Buchung, Kontoauszug, Audit-Eintrag) der Bank.
# Projektteam: Otto Detki, Michael Öschlberger
# Wichtig: Modelle enthalten nur die STRUKTUR. Geschäftsregeln (Deckung,
# Sparkonto-Regel, atomare Ausführung) stehen in banking/services.py.
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from banking.managers import AccountManager, BankManager, CustomerManager, TransactionManager

# Geldbeträge immer als Decimal, nie float (0.1 + 0.2 != 0.3)
MONEY = {"max_digits": 12, "decimal_places": 2}


# ---------------------------------------------------------------------------
# Stammdaten
# ---------------------------------------------------------------------------

class Bank(models.Model):
    """Bank des Verbunds (Bank A, Bank B), eindeutig über den BIC (FA-01)."""

    objects: BankManager = BankManager()

    name: str = models.CharField(max_length=100)
    address: str = models.CharField(max_length=255)
    bic: str = models.CharField("BIC", max_length=11, unique=True)

    class Meta:
        verbose_name = "Bank"
        verbose_name_plural = "Banken"
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.bic})"


class CustomerGroup(models.Model):
    """Kundengruppe (Privat, Gewerbe); bestimmt den Überziehungsrahmen (FA-06)."""

    name: str = models.CharField(max_length=50, unique=True)
    overdraft_limit: Decimal = models.DecimalField(**MONEY, default=Decimal("0.00"))

    class Meta:
        verbose_name = "Kundengruppe"
        verbose_name_plural = "Kundengruppen"

    def __str__(self) -> str:
        return self.name


class Customer(models.Model):
    """Kunde einer Bank; Kundennummer ist je Bank eindeutig (FA-02)."""

    objects: CustomerManager = CustomerManager()

    bank = models.ForeignKey(Bank, on_delete=models.PROTECT, related_name="customers")
    group = models.ForeignKey(CustomerGroup, on_delete=models.PROTECT, related_name="customers")
    # Login über das swappable User-Modell -> nie die konkrete Klasse referenzieren
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="customer",
    )
    customer_number: str = models.CharField(max_length=20)
    name: str = models.CharField(max_length=100)
    address: str = models.CharField(max_length=255)

    class Meta:
        verbose_name = "Kunde"
        verbose_name_plural = "Kunden"
        constraints = [
            models.UniqueConstraint(
                fields=["bank", "customer_number"],
                name="unique_customer_number_per_bank",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.customer_number} {self.name}"


class Account(models.Model):
    """Gemeinsame Basis aller Konten (FA-03).

    Multi-Table-Inheritance: Account hat eine eigene Tabelle, jede Kontoart
    eine Zusatztabelle. So kann eine Buchung auf jede Kontoart zeigen.
    """

    objects: AccountManager = AccountManager()

    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="accounts")
    iban: str = models.CharField("IBAN", max_length=34, unique=True)
    label: str = models.CharField(max_length=100)
    opened_on = models.DateField(default=timezone.localdate)
    # Anfangssaldo bei Eröffnung 0,00 € (FA-03)
    balance: Decimal = models.DecimalField(**MONEY, default=Decimal("0.00"))
    # Vorbereitung für die spätere Leitzins-Anbindung (FA-07, Z6)
    interest_rate: Decimal = models.DecimalField(
        max_digits=5, decimal_places=3, default=Decimal("0.000")
    )

    class Meta:
        verbose_name = "Konto"
        verbose_name_plural = "Konten"
        ordering = ["iban"]

    def __str__(self) -> str:
        return f"{self.iban} ({self.label})"


class CheckingAccount(Account):
    """Girokonto: darf bis zum Überziehungsrahmen der Kundengruppe ins Minus."""

    class Meta:
        verbose_name = "Girokonto"
        verbose_name_plural = "Girokonten"


class SavingAccount(Account):
    """Sparkonto: nie negativ, Geldfluss nur mit dem Referenz-Girokonto (FA-04)."""

    reference_account = models.ForeignKey(
        CheckingAccount, on_delete=models.PROTECT, related_name="saving_accounts"
    )

    class Meta:
        verbose_name = "Sparkonto"
        verbose_name_plural = "Sparkonten"


class CustodyAccount(Account):
    """Depot: Geldfluss ausschließlich über das Referenz-Girokonto (FA-04)."""

    reference_account = models.ForeignKey(
        CheckingAccount, on_delete=models.PROTECT, related_name="custody_accounts"
    )

    class Meta:
        verbose_name = "Depot"
        verbose_name_plural = "Depots"


# ---------------------------------------------------------------------------
# Bewegungsdaten
# ---------------------------------------------------------------------------

class Channel(models.TextChoices):
    """Kanal, über den eine Buchung entsteht (FA-32)."""

    BRANCH = "BRANCH", "Filiale"
    ATM = "ATM", "Geldautomat"
    NETBANKING = "NETBANKING", "Netbanking"


class Statement(models.Model):
    """Kontoauszug mit Verweis auf den Vorgänger (FA-31)."""

    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="statements")
    previous = models.OneToOneField(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="next"
    )
    start_date = models.DateField()
    end_date = models.DateField()
    opening_balance: Decimal = models.DecimalField(**MONEY)
    closing_balance: Decimal = models.DecimalField(**MONEY)
    credit_count: int = models.PositiveIntegerField(default=0)
    credit_total: Decimal = models.DecimalField(**MONEY, default=Decimal("0.00"))
    debit_count: int = models.PositiveIntegerField(default=0)
    debit_total: Decimal = models.DecimalField(**MONEY, default=Decimal("0.00"))

    class Meta:
        verbose_name = "Kontoauszug"
        verbose_name_plural = "Kontoauszüge"
        ordering = ["account", "start_date"]
        constraints = [
            models.CheckConstraint(
                condition=Q(end_date__gte=models.F("start_date")),
                name="statement_end_after_start",
            ),
        ]

    def __str__(self) -> str:
        return f"Auszug {self.account.iban} {self.start_date}–{self.end_date}"


class Transaction(models.Model):
    """Buchung auf genau einem Konto (FA-30).

    amount > 0 = Gutschrift, amount < 0 = Lastschrift.
    Eine Überweisung erzeugt zwei Buchungen (Quell- und Zielkonto, FA-12).
    """

    objects: TransactionManager = TransactionManager()

    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="transactions")
    # wird beim Erstellen des Kontoauszugs zugeordnet
    statement = models.ForeignKey(
        Statement, on_delete=models.PROTECT, null=True, blank=True, related_name="transactions"
    )
    value_date = models.DateField(default=timezone.localdate)
    text: str = models.CharField(max_length=140)
    amount: Decimal = models.DecimalField(**MONEY)
    payment_reference: str = models.CharField(max_length=35, blank=True)
    remittance_purpose: str = models.CharField(max_length=140, blank=True)
    executed_at = models.DateTimeField(auto_now_add=True)
    channel: str = models.CharField(max_length=10, choices=Channel.choices)
    # Gegenkonto bei Zahlungen von/an andere Institute (FA-13)
    counterparty_iban: str = models.CharField("IBAN Gegenkonto", max_length=34, blank=True)
    counterparty_bic: str = models.CharField("BIC Gegenkonto", max_length=11, blank=True)

    class Meta:
        verbose_name = "Buchung"
        verbose_name_plural = "Buchungen"
        ordering = ["-executed_at"]
        constraints = [
            models.CheckConstraint(condition=~Q(amount=0), name="transaction_amount_not_zero"),
        ]

    def __str__(self) -> str:
        return f"{self.value_date} {self.account.iban} {self.amount:+} {self.text}"


class AuditEntry(models.Model):
    """Audit-Eintrag je Buchung (FA-34, NFA-03): wer, wann, über welchen Kanal."""

    timestamp = models.DateTimeField(auto_now_add=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
        related_name="audit_entries",
    )
    channel: str = models.CharField(max_length=10, choices=Channel.choices)
    action: str = models.CharField(max_length=50)  # z. B. "TRANSFER", "STOCK_PURCHASE"
    source_account = models.ForeignKey(
        Account, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    target_account = models.ForeignKey(
        Account, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    amount: Decimal = models.DecimalField(**MONEY, null=True, blank=True)
    details: str = models.TextField(blank=True)

    class Meta:
        verbose_name = "Audit-Eintrag"
        verbose_name_plural = "Audit-Einträge"
        ordering = ["-timestamp"]

    def __str__(self) -> str:
        return f"{self.timestamp:%Y-%m-%d %H:%M} {self.action} {self.amount or ''}"