# trading/test_services.py
# Unit-Tests der Komponente trading: StockService (Adapter) und PurchaseService (UC1).
# Projektteam: Otto Detki, Michael Öschlberger
#
# Tests dürfen Komponenten-Grenzen überschreiten: Für die Integrationstests wird der
# echte AccountService aus banking eingesetzt, für den Rollback-Test ein Mock.
from decimal import Decimal
from unittest.mock import Mock

from django.test import SimpleTestCase, TestCase

from banking.models import (
    Account,
    AuditEntry,
    Bank,
    CheckingAccount,
    CustodyAccount,
    Customer,
    CustomerGroup,
    Transaction,
)
from banking.services import AccountService
from core.domain import AccountInfo, AccountType, Channel, CustomerInfo, StockInfo
from core.errors import (
    AccessDenied,
    AccountNotFound,
    DailyPurchaseLimitReached,
    InsufficientFunds,
    InsufficientStock,
    InvalidInput,
    StockNotFound,
)
from core.interfaces import Accounts
from trading.managers import StockManager
from trading.models import Stock, StockLot
from trading.services import PurchaseService, StockService
from users.models import User

ISIN_VOEST = "AT0000937503"
IBAN_GIRO = "AT611904300234573201"
IBAN_DEPOT = "AT611904300234573203"


# ---------------------------------------------------------------------------
# 1. StockService mit gemocktem Repository (ohne Datenbank)
# ---------------------------------------------------------------------------

class TestStockServiceWithMockedRepo(SimpleTestCase):
    def setUp(self) -> None:
        self.voest = Stock(id=1, isin=ISIN_VOEST, name="voestalpine AG",
                           available_quantity=1000, price=Decimal("25.40"))
        self.repo = Mock(spec=StockManager)
        self.service = StockService(repo=self.repo)

    def test_get_stock_converts_model_to_record(self) -> None:
        self.repo.get_by_isin.return_value = self.voest

        item = self.service.get_stock(ISIN_VOEST)

        self.assertEqual(item, StockInfo(id=1, isin=ISIN_VOEST, name="voestalpine AG",
                                         price=Decimal("25.40"), available_quantity=1000))
        self.repo.get_by_isin.assert_called_once_with(ISIN_VOEST)

    def test_get_tradable_stocks_returns_records(self) -> None:
        self.repo.tradable.return_value = [self.voest]

        items = self.service.get_tradable_stocks()

        self.assertEqual([i.isin for i in items], [ISIN_VOEST])
        self.assertIsInstance(items[0], StockInfo)


# ---------------------------------------------------------------------------
# 2. PurchaseService mit echtem AccountService (Integration über das Interface)
# ---------------------------------------------------------------------------

class TestPurchaseService(TestCase):
    def setUp(self) -> None:
        bank = Bank.objects.create(name="Bank A", address="Getreidegasse 1, 5020 Salzburg",
                                   bic="BKAAATWWXXX")
        # Überziehungsrahmen 0, damit die Deckungsgrenze genau beim Saldo liegt
        group = CustomerGroup.objects.create(name="Privatkunde", overdraft_limit=Decimal("0.00"))
        self.user = User.objects.create_user(username="max", password="test1234!")
        self.other_user = User.objects.create_user(username="erika", password="test1234!")
        customer = Customer.objects.create(bank=bank, group=group, user=self.user,
                                           customer_number="10001", name="Max Mustermann",
                                           address="Linzer Gasse 5, 5020 Salzburg")
        Customer.objects.create(bank=bank, group=group, user=self.other_user,
                                customer_number="10002", name="Erika Musterfrau",
                                address="Kaigasse 2, 5020 Salzburg")
        self.giro = CheckingAccount.objects.create(customer=customer, iban=IBAN_GIRO,
                                                   label="Girokonto Max", balance=Decimal("1000.00"))
        self.depot = CustodyAccount.objects.create(customer=customer, iban=IBAN_DEPOT,
                                                   label="Depot Max", reference_account=self.giro)
        self.voest = Stock.objects.create(isin=ISIN_VOEST, name="voestalpine AG",
                                          available_quantity=100, price=Decimal("25.40"))
        # Komponenten zusammensetzen wie im Container: trading bekommt Accounts injiziert
        self.service = PurchaseService(accounts=AccountService())

    def _giro_balance(self) -> Decimal:
        return Account.objects.get(pk=self.giro.id).balance

    def _available(self) -> int:
        return Stock.objects.get(pk=self.voest.id).available_quantity

    def test_quote_shows_total_and_reference_account(self) -> None:
        quote = self.service.quote(self.user.id, IBAN_DEPOT, ISIN_VOEST, 10)

        self.assertEqual(quote.total, Decimal("254.00"))
        self.assertEqual(quote.reference_account.iban, IBAN_GIRO)
        self.assertEqual(quote.custody_account.account_type, AccountType.CUSTODY)
        # die Vorschau bucht nichts
        self.assertEqual(self._giro_balance(), Decimal("1000.00"))
        self.assertEqual(self._available(), 100)

    def test_purchase_books_everything_atomically(self) -> None:
        result = self.service.purchase(self.user.id, IBAN_DEPOT, ISIN_VOEST, 10)

        # Referenz-Girokonto belastet (10 × 25,40)
        self.assertEqual(self._giro_balance(), Decimal("746.00"))
        # verfügbare Menge reduziert
        self.assertEqual(self._available(), 90)
        # Depotposten mit Menge, Kaufkurs, Kaufdatum und Verweis auf die Lastschrift
        lot = StockLot.objects.get()
        self.assertEqual(lot.custody_account_id, self.depot.id)
        self.assertEqual(lot.quantity, 10)
        self.assertEqual(lot.purchase_price, Decimal("25.40"))
        self.assertEqual(lot.booking_id, result.booking.id)
        # Buchung in der Umsatzhistorie des Girokontos
        booking = Transaction.objects.get()
        self.assertEqual(booking.account_id, self.giro.id)
        self.assertEqual(booking.amount, Decimal("-254.00"))
        self.assertEqual(booking.counterparty_iban, IBAN_DEPOT)
        # Audit-Eintrag
        self.assertEqual(AuditEntry.objects.get().action, "STOCK_PURCHASE")
        # Rückgabe sind Records, keine Modelle
        self.assertEqual(result.lot.quantity, 10)
        self.assertEqual(result.lot.purchase_value, Decimal("254.00"))
        self.assertEqual(result.booking.amount, Decimal("-254.00"))

    def test_insufficient_funds_rolls_back_stock(self) -> None:
        # 40 × 25,40 = 1016,00 > 1000,00
        with self.assertRaises(InsufficientFunds):
            self.service.purchase(self.user.id, IBAN_DEPOT, ISIN_VOEST, 40)
        self.assertEqual(self._available(), 100)         # Menge wieder zurück
        self.assertEqual(self._giro_balance(), Decimal("1000.00"))
        self.assertEqual(StockLot.objects.count(), 0)
        self.assertEqual(Transaction.objects.count(), 0)

    def test_insufficient_stock(self) -> None:
        with self.assertRaises(InsufficientStock) as ctx:
            self.service.purchase(self.user.id, IBAN_DEPOT, ISIN_VOEST, 101)
        self.assertEqual(ctx.exception.available, 100)
        self.assertEqual(self._giro_balance(), Decimal("1000.00"))

    def test_second_purchase_same_day_is_rejected(self) -> None:
        self.service.purchase(self.user.id, IBAN_DEPOT, ISIN_VOEST, 5)
        with self.assertRaises(DailyPurchaseLimitReached):
            self.service.purchase(self.user.id, IBAN_DEPOT, ISIN_VOEST, 5)
        self.assertEqual(StockLot.objects.count(), 1)
        self.assertEqual(self._giro_balance(), Decimal("873.00"))   # nur einmal belastet
        self.assertEqual(self._available(), 95)

    def test_foreign_custody_account_is_denied(self) -> None:
        with self.assertRaises(AccessDenied):
            self.service.purchase(self.other_user.id, IBAN_DEPOT, ISIN_VOEST, 1)

    def test_checking_account_is_not_a_custody_account(self) -> None:
        with self.assertRaises(AccountNotFound):
            self.service.purchase(self.user.id, IBAN_GIRO, ISIN_VOEST, 1)

    def test_unknown_stock(self) -> None:
        with self.assertRaises(StockNotFound):
            self.service.purchase(self.user.id, IBAN_DEPOT, "XX0000000000", 1)

    def test_invalid_quantity(self) -> None:
        for quantity in (0, -3, 2.5, "10", True):
            with self.subTest(quantity=quantity):
                with self.assertRaises(InvalidInput):
                    self.service.purchase(self.user.id, IBAN_DEPOT, ISIN_VOEST, quantity)

    def test_get_lots_values_positions_at_current_price(self) -> None:
        self.service.purchase(self.user.id, IBAN_DEPOT, ISIN_VOEST, 10)
        Stock.objects.filter(pk=self.voest.id).update(price=Decimal("30.00"))   # Kurs steigt

        lots = self.service.get_lots(self.user.id, IBAN_DEPOT)

        self.assertEqual(len(lots), 1)
        self.assertEqual(lots[0].purchase_value, Decimal("254.00"))
        self.assertEqual(lots[0].current_value, Decimal("300.00"))


# ---------------------------------------------------------------------------
# 3. Rollback-Test mit gemockter Komponente banking (NFA-03)
# ---------------------------------------------------------------------------

class TestPurchaseServiceWithMockedAccounts(TestCase):
    """trading wird hier ohne banking getestet: Accounts ist ein Mock, der nur Records liefert."""

    def setUp(self) -> None:
        self.voest = Stock.objects.create(isin=ISIN_VOEST, name="voestalpine AG",
                                          available_quantity=100, price=Decimal("25.40"))
        self.accounts = Mock(spec=Accounts)
        self.accounts.find_customer.return_value = CustomerInfo(
            id=1, customer_number="10001", name="Max Mustermann", bank_name="Bank A",
            bank_bic="BKAAATWWXXX", group_name="Privatkunde", overdraft_limit=Decimal("0.00"))
        self.accounts.get_account.return_value = AccountInfo(
            id=2, iban=IBAN_DEPOT, label="Depot Max", account_type=AccountType.CUSTODY,
            balance=Decimal("0.00"), customer_id=1, bank_bic="BKAAATWWXXX",
            overdraft_limit=Decimal("0.00"), reference_account_id=1)
        self.accounts.get_account_by_id.return_value = AccountInfo(
            id=1, iban=IBAN_GIRO, label="Girokonto Max", account_type=AccountType.CHECKING,
            balance=Decimal("10.00"), customer_id=1, bank_bic="BKAAATWWXXX",
            overdraft_limit=Decimal("0.00"))
        self.service = PurchaseService(accounts=self.accounts)

    def test_failed_debit_rolls_back_stock_reduction(self) -> None:
        # Arrange: die Lastschrift scheitert
        self.accounts.debit.side_effect = InsufficientFunds("Keine ausreichende Deckung.")

        # Act
        with self.assertRaises(InsufficientFunds):
            self.service.purchase(42, IBAN_DEPOT, ISIN_VOEST, 10)

        # Assert: die bereits reduzierte Menge wurde zurückgerollt, kein Depotposten
        self.assertEqual(Stock.objects.get(pk=self.voest.id).available_quantity, 100)
        self.assertEqual(StockLot.objects.count(), 0)
        # debit wurde genau einmal mit dem Referenz-Girokonto und dem Kaufbetrag aufgerufen
        self.accounts.debit.assert_called_once()
        args, kwargs = self.accounts.debit.call_args
        self.assertEqual(args[0], 1)                    # Referenz-Girokonto
        self.assertEqual(args[1], Decimal("254.00"))    # 10 × 25,40
        self.assertEqual(kwargs["action"], "STOCK_PURCHASE")
        self.assertEqual(kwargs["channel"], Channel.NETBANKING)
