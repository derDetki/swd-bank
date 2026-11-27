# banking/test_transfer_branches.py
# LB-05: Unit-Tests für Use Case 2 "Überweisung durchführen" mit gemockten Repositories.
# Projektteam: Otto Detki, Michael Öschlberger
#
# Die Tests gegen die echte Testdatenbank stehen in banking/test_services.py.
# Hier wird der Ablauf von TransferService.transfer isoliert geprüft: Die Repositories
# (Manager) sind gemockt, damit sichtbar wird, WELCHE Schritte in welchem Zweig
# ausgeführt werden und welche nicht.
# TestCase statt SimpleTestCase, weil transfer() eine echte Transaktion öffnet.
from decimal import Decimal
from unittest.mock import Mock

from django.test import TestCase

from banking.managers import AccountManager, CustomerManager, TransactionManager
from banking.models import Bank, CheckingAccount, Customer, CustomerGroup, Transaction
from banking.services import TransferService
from core.domain import Channel, TransferRequest
from core.errors import AccessDenied, AccountNotFound, InsufficientFunds

USER_ID = 42
IBAN_MAX = "AT611904300234573201"
IBAN_ERIKA = "AT021100000012345678"


class TestTransferBranches(TestCase):
    def setUp(self) -> None:
        # nicht gespeicherte Modell-Instanzen: sie dienen nur als Rückgabewerte der Mocks
        bank_a = Bank(id=1, name="Bank A", address="Salzburg", bic="BKAAATWWXXX")
        bank_b = Bank(id=2, name="Bank B", address="Linz", bic="BKBBATWWXXX")
        group = CustomerGroup(id=1, name="Privatkunde", overdraft_limit=Decimal("500.00"))
        self.max = Customer(id=1, bank=bank_a, group=group, customer_number="10001",
                            name="Max Mustermann", address="Salzburg")
        erika = Customer(id=2, bank=bank_b, group=group, customer_number="20001",
                         name="Erika Musterfrau", address="Linz")
        self.source = CheckingAccount(id=1, customer=self.max, iban=IBAN_MAX,
                                      label="Girokonto Max", balance=Decimal("100.00"))
        self.target = CheckingAccount(id=2, customer=erika, iban=IBAN_ERIKA,
                                      label="Girokonto Erika", balance=Decimal("0.00"))

        self.accounts = Mock(spec=AccountManager)
        self.accounts.get_by_iban.side_effect = {IBAN_MAX: self.source, IBAN_ERIKA: self.target}.get
        self.accounts.debit_if_covered.return_value = True
        self.customers = Mock(spec=CustomerManager)
        self.customers.get_by_user.return_value = self.max
        self.bookings = Mock(spec=TransactionManager)
        self.bookings.create.side_effect = lambda **fields: Transaction(id=fields["account_id"] + 10, **fields)
        self.audit = Mock(spec=["create"])

        self.service = TransferService(repo=self.accounts, customer_repo=self.customers,
                                       booking_repo=self.bookings, audit_repo=self.audit)
        self.request = TransferRequest(source_iban=IBAN_MAX, target_iban=IBAN_ERIKA,
                                       amount=Decimal("150.00"), text="Rechnung 4711")

    # -- alt: Deckung vorhanden (Hauptablauf) ----------------------------------

    def test_transfer_debits_source_and_credits_target(self) -> None:
        result = self.service.transfer(USER_ID, self.request)

        # Deckung inkl. Überziehungsrahmen 500,00 wird in EINER Anweisung geprüft und gebucht
        self.accounts.debit_if_covered.assert_called_once_with(1, Decimal("150.00"), Decimal("500.00"))
        self.accounts.credit.assert_called_once_with(2, Decimal("150.00"))
        self.assertEqual(self.bookings.create.call_count, 2)            # je eine Buchung
        self.audit.create.assert_called_once()
        self.assertEqual(result.debit.amount, Decimal("-150.00"))
        self.assertEqual(result.credit.amount, Decimal("150.00"))
        self.assertEqual(result.credit.counterparty_bic, "BKAAATWWXXX")
        self.assertEqual(result.debit.channel, Channel.NETBANKING)

    # -- alt: Deckung fehlt (UC2 Ablauf 7a) ------------------------------------

    def test_insufficient_funds_books_nothing(self) -> None:
        self.accounts.debit_if_covered.return_value = False

        with self.assertRaises(InsufficientFunds):
            self.service.transfer(USER_ID, self.request)

        self.accounts.credit.assert_not_called()
        self.bookings.create.assert_not_called()
        self.audit.create.assert_not_called()

    # -- alt: Zielkonto unbekannt (UC2 Ablauf 4b) ------------------------------

    def test_unknown_target_never_touches_balances(self) -> None:
        self.accounts.get_by_iban.side_effect = {IBAN_MAX: self.source}.get

        with self.assertRaises(AccountNotFound):
            self.service.transfer(USER_ID, self.request)

        self.accounts.debit_if_covered.assert_not_called()
        self.accounts.credit.assert_not_called()

    # -- alt: Quellkonto gehört nicht dem angemeldeten Kunden -------------------

    def test_foreign_source_account_is_denied(self) -> None:
        self.customers.get_by_user.return_value = None

        with self.assertRaises(AccessDenied):
            self.service.transfer(USER_ID, self.request)

        self.customers.get_by_user.assert_called_once_with(USER_ID)
        self.accounts.debit_if_covered.assert_not_called()
