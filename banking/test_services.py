# banking/test_services.py
# Unit-Tests der Komponente banking: AccountService (Adapter) und TransferService (UC2).
# Projektteam: Otto Detki, Michael Öschlberger
from decimal import Decimal
from unittest.mock import Mock

from django.test import SimpleTestCase, TestCase

from banking.managers import AccountManager
from banking.models import (
    Account,
    AuditEntry,
    Bank,
    CheckingAccount,
    CustodyAccount,
    Customer,
    CustomerGroup,
    SavingAccount,
    Transaction,
)
from banking.services import AccountService, TransferService, check_transfer_rules
from core.domain import AccountInfo, AccountType, Channel, TransferRequest
from core.errors import (
    AccessDenied,
    AccountNotFound,
    InsufficientFunds,
    InvalidInput,
    TransferNotAllowed,
)
from users.models import User

IBAN_MAX_GIRO = "AT611904300234573201"
IBAN_MAX_SPAR = "AT611904300234573202"
IBAN_MAX_DEPOT = "AT611904300234573203"
IBAN_ERIKA_GIRO = "AT021100000012345678"


# ---------------------------------------------------------------------------
# 1. Isolierter Unit-Test mit gemocktem Repository (ohne Datenbank)
# ---------------------------------------------------------------------------

class TestAccountServiceWithMockedRepo(SimpleTestCase):
    """SimpleTestCase sperrt den Datenbankzugriff: Der Test beweist, dass der
    AccountService nur über das übergebene Repository auf Daten zugreift."""

    def setUp(self) -> None:
        # nicht gespeicherte Modell-Instanzen brauchen keine Datenbank
        bank = Bank(id=1, name="Bank A", address="Getreidegasse 1, 5020 Salzburg", bic="BKAAATWWXXX")
        group = CustomerGroup(id=1, name="Privatkunde", overdraft_limit=Decimal("1000.00"))
        customer = Customer(id=7, bank=bank, group=group, customer_number="10001",
                            name="Max Mustermann", address="Linzer Gasse 5, 5020 Salzburg")
        self.giro = CheckingAccount(id=3, customer=customer, iban=IBAN_MAX_GIRO,
                                    label="Girokonto Max", balance=Decimal("250.00"))
        self.repo = Mock(spec=AccountManager)
        self.service = AccountService(repo=self.repo, customer_repo=Mock(),
                                      booking_repo=Mock(), audit_repo=Mock())

    def test_get_account_converts_model_to_record(self) -> None:
        # Arrange
        self.repo.get_by_iban.return_value = self.giro
        # Act
        info = self.service.get_account(IBAN_MAX_GIRO)
        # Assert
        self.assertEqual(info, AccountInfo(
            id=3, iban=IBAN_MAX_GIRO, label="Girokonto Max", account_type=AccountType.CHECKING,
            balance=Decimal("250.00"), customer_id=7, bank_bic="BKAAATWWXXX",
            overdraft_limit=Decimal("1000.00"), reference_account_id=None,
        ))
        self.assertEqual(info.available_funds, Decimal("1250.00"))
        self.repo.get_by_iban.assert_called_once_with(IBAN_MAX_GIRO)

    def test_get_account_returns_none_for_unknown_iban(self) -> None:
        self.repo.get_by_iban.return_value = None
        self.assertIsNone(self.service.get_account("AT000000000000000000"))

    def test_record_is_immutable(self) -> None:
        self.repo.get_by_iban.return_value = self.giro
        info = self.service.get_account(IBAN_MAX_GIRO)
        with self.assertRaises(AttributeError):   # FrozenInstanceError ist ein AttributeError
            info.balance = Decimal("1000000.00")


# ---------------------------------------------------------------------------
# 2. Fachregeln der Kontoarten: reine Funktion auf Records, ohne Datenbank
# ---------------------------------------------------------------------------

def _account(id: int, account_type: AccountType, reference: int | None = None) -> AccountInfo:
    return AccountInfo(id=id, iban=f"AT{id:018d}", label="Test", account_type=account_type,
                       balance=Decimal("100.00"), customer_id=1, bank_bic="BKAAATWWXXX",
                       overdraft_limit=Decimal("0.00"), reference_account_id=reference)


class TestTransferRules(SimpleTestCase):
    def setUp(self) -> None:
        self.giro = _account(1, AccountType.CHECKING)
        self.other_giro = _account(2, AccountType.CHECKING)
        self.saving = _account(3, AccountType.SAVING, reference=1)
        self.custody = _account(4, AccountType.CUSTODY, reference=1)

    def test_checking_to_checking_is_allowed(self) -> None:
        check_transfer_rules(self.giro, self.other_giro)   # wirft nichts

    def test_saving_and_its_reference_account_are_allowed(self) -> None:
        check_transfer_rules(self.saving, self.giro)
        check_transfer_rules(self.giro, self.saving)

    def test_saving_with_other_account_is_rejected(self) -> None:
        with self.assertRaises(TransferNotAllowed):
            check_transfer_rules(self.saving, self.other_giro)
        with self.assertRaises(TransferNotAllowed):
            check_transfer_rules(self.other_giro, self.saving)

    def test_custody_account_is_rejected(self) -> None:
        with self.assertRaises(TransferNotAllowed):
            check_transfer_rules(self.giro, self.custody)
        with self.assertRaises(TransferNotAllowed):
            check_transfer_rules(self.custody, self.giro)


# ---------------------------------------------------------------------------
# 3. TransferService gegen die Testdatenbank (UC2)
# ---------------------------------------------------------------------------

class TestTransferService(TestCase):
    def setUp(self) -> None:
        bank_a = Bank.objects.create(name="Bank A", address="Getreidegasse 1, 5020 Salzburg",
                                     bic="BKAAATWWXXX")
        bank_b = Bank.objects.create(name="Bank B", address="Mirabellplatz 4, 5020 Salzburg",
                                     bic="BKBBATWWXXX")
        privat = CustomerGroup.objects.create(name="Privatkunde", overdraft_limit=Decimal("100.00"))
        self.max_user = User.objects.create_user(username="max", password="test1234!")
        self.erika_user = User.objects.create_user(username="erika", password="test1234!")
        max_customer = Customer.objects.create(bank=bank_a, group=privat, user=self.max_user,
                                               customer_number="10001", name="Max Mustermann",
                                               address="Linzer Gasse 5, 5020 Salzburg")
        erika_customer = Customer.objects.create(bank=bank_b, group=privat, user=self.erika_user,
                                                 customer_number="20001", name="Erika Musterfrau",
                                                 address="Kaigasse 2, 5020 Salzburg")
        self.giro = CheckingAccount.objects.create(customer=max_customer, iban=IBAN_MAX_GIRO,
                                                   label="Girokonto Max", balance=Decimal("500.00"))
        self.saving = SavingAccount.objects.create(customer=max_customer, iban=IBAN_MAX_SPAR,
                                                   label="Sparkonto Max", balance=Decimal("100.00"),
                                                   reference_account=self.giro)
        self.custody = CustodyAccount.objects.create(customer=max_customer, iban=IBAN_MAX_DEPOT,
                                                     label="Depot Max", reference_account=self.giro)
        self.erika_giro = CheckingAccount.objects.create(customer=erika_customer,
                                                         iban=IBAN_ERIKA_GIRO, label="Girokonto Erika")
        self.service = TransferService()

    def _transfer(self, source: str, target: str, amount: str, user: User | None = None):
        request = TransferRequest(source_iban=source, target_iban=target,
                                  amount=Decimal(amount), text="Miete November")
        return self.service.transfer((user or self.max_user).id, request)

    def _balance(self, account: Account) -> Decimal:
        return Account.objects.get(pk=account.id).balance

    def _total_balance(self) -> Decimal:
        return sum((a.balance for a in Account.objects.all()), Decimal("0.00"))

    def test_transfer_to_other_bank_books_both_accounts(self) -> None:
        total_before = self._total_balance()

        result = self._transfer(IBAN_MAX_GIRO, IBAN_ERIKA_GIRO, "200.00")

        self.assertEqual(self._balance(self.giro), Decimal("300.00"))
        self.assertEqual(self._balance(self.erika_giro), Decimal("200.00"))
        self.assertEqual(self._total_balance(), total_before)          # Summe im Verbund konstant
        # je eine Buchung mit Gegenkonto inkl. BIC der anderen Bank (FA-12, FA-13)
        self.assertEqual(result.debit.amount, Decimal("-200.00"))
        self.assertEqual(result.debit.counterparty_iban, IBAN_ERIKA_GIRO)
        self.assertEqual(result.debit.counterparty_bic, "BKBBATWWXXX")
        self.assertEqual(result.credit.amount, Decimal("200.00"))
        self.assertEqual(result.credit.counterparty_bic, "BKAAATWWXXX")
        self.assertEqual(result.debit.channel, Channel.NETBANKING)
        self.assertEqual(Transaction.objects.count(), 2)
        # Audit-Eintrag (NFA-03)
        audit = AuditEntry.objects.get()
        self.assertEqual(audit.action, "TRANSFER")
        self.assertEqual(audit.user, self.max_user)
        self.assertEqual(audit.amount, Decimal("200.00"))

    def test_overdraft_within_limit_is_allowed(self) -> None:
        # Saldo 500 + Rahmen 100 = 600 verfügbar
        self._transfer(IBAN_MAX_GIRO, IBAN_ERIKA_GIRO, "600.00")
        self.assertEqual(self._balance(self.giro), Decimal("-100.00"))

    def test_insufficient_funds_changes_nothing(self) -> None:
        with self.assertRaises(InsufficientFunds):
            self._transfer(IBAN_MAX_GIRO, IBAN_ERIKA_GIRO, "600.01")
        # Rollback: keine Teilbuchung (NFA-03)
        self.assertEqual(self._balance(self.giro), Decimal("500.00"))
        self.assertEqual(self._balance(self.erika_giro), Decimal("0.00"))
        self.assertEqual(Transaction.objects.count(), 0)
        self.assertEqual(AuditEntry.objects.count(), 0)

    def test_saving_to_reference_account_is_allowed(self) -> None:
        self._transfer(IBAN_MAX_SPAR, IBAN_MAX_GIRO, "100.00")
        self.assertEqual(self._balance(self.saving), Decimal("0.00"))
        self.assertEqual(self._balance(self.giro), Decimal("600.00"))

    def test_saving_never_negative(self) -> None:
        with self.assertRaises(InsufficientFunds):
            self._transfer(IBAN_MAX_SPAR, IBAN_MAX_GIRO, "100.01")
        self.assertEqual(self._balance(self.saving), Decimal("100.00"))

    def test_saving_to_other_account_is_rejected(self) -> None:
        with self.assertRaises(TransferNotAllowed):
            self._transfer(IBAN_MAX_SPAR, IBAN_ERIKA_GIRO, "10.00")

    def test_custody_account_is_rejected(self) -> None:
        with self.assertRaises(TransferNotAllowed):
            self._transfer(IBAN_MAX_GIRO, IBAN_MAX_DEPOT, "10.00")

    def test_foreign_source_account_is_denied(self) -> None:
        # Erika versucht, vom Konto von Max zu überweisen
        with self.assertRaises(AccessDenied):
            self._transfer(IBAN_MAX_GIRO, IBAN_ERIKA_GIRO, "10.00", user=self.erika_user)
        self.assertEqual(self._balance(self.giro), Decimal("500.00"))

    def test_unknown_target_account(self) -> None:
        with self.assertRaises(AccountNotFound):
            self._transfer(IBAN_MAX_GIRO, "AT999999999999999999", "10.00")

    def test_invalid_input_is_rejected(self) -> None:
        for amount in ("0.00", "-5.00", "1.234"):
            with self.subTest(amount=amount):
                with self.assertRaises(InvalidInput):
                    self._transfer(IBAN_MAX_GIRO, IBAN_ERIKA_GIRO, amount)
        with self.assertRaises(InvalidInput):
            self._transfer(IBAN_MAX_GIRO, IBAN_MAX_GIRO, "10.00")   # Quelle = Ziel
