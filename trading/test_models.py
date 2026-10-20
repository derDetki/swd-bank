# trading/test_models.py
# Unit-Test 2: Assoziationen zwischen Objekten (auch app-übergreifend) prüfen.
from datetime import date
from decimal import Decimal

from django.db import IntegrityError
from django.test import TestCase

from banking.models import Bank, CheckingAccount, CustodyAccount, Customer, CustomerGroup
from trading.models import Stock, StockLot


class TestStockLotAssociations(TestCase):
    def setUp(self) -> None:
        bank = Bank.objects.create(name="Bank B", address="Mirabellplatz 4, 5020 Salzburg",
                                   bic="BKBBATWWXXX")
        group = CustomerGroup.objects.create(name="Gewerbekunde",
                                             overdraft_limit=Decimal("5000.00"))
        self.customer = Customer.objects.create(
            bank=bank, group=group, customer_number="20001",
            name="Muster GmbH", address="Alpenstraße 10, 5020 Salzburg",
        )
        self.checking = CheckingAccount.objects.create(
            customer=self.customer, iban="AT021100000012345678", label="Geschäftskonto"
        )
        self.custody = CustodyAccount.objects.create(
            customer=self.customer, iban="AT021100000087654321", label="Depot",
            reference_account=self.checking,
        )
        self.stock = Stock.objects.create(
            isin="AT0000937503", name="voestalpine AG",
            available_quantity=1000, price=Decimal("25.40"),
        )

    def test_stock_lot_associations(self) -> None:
        lot = StockLot.objects.create(
            custody_account=self.custody, stock=self.stock, quantity=10,
            purchase_price=Decimal("25.40"), purchase_date=date(2026, 10, 20),
        )

        reloaded = StockLot.objects.get(pk=lot.pk)

        # Vorwärts-Assoziationen: Posten -> Depot -> Referenz-Girokonto -> Kunde -> Bank
        self.assertEqual(reloaded.stock, self.stock)
        self.assertEqual(reloaded.custody_account, self.custody)
        self.assertEqual(reloaded.custody_account.reference_account, self.checking)
        self.assertEqual(reloaded.custody_account.customer, self.customer)
        self.assertEqual(reloaded.custody_account.customer.bank.bic, "BKBBATWWXXX")

        # Rückwärts-Assoziationen über related_name
        self.assertEqual(list(self.custody.lots.all()), [lot])
        self.assertEqual(list(self.stock.lots.all()), [lot])
        self.assertEqual(list(self.checking.custody_accounts.all()), [self.custody])
        self.assertEqual(self.customer.accounts.count(), 2)   # Girokonto + Depot

    def test_only_one_purchase_per_stock_and_day(self) -> None:
        # FA-23: zweiter Kauf derselben ISIN im selben Depot am selben Tag -> abgelehnt
        StockLot.objects.create(custody_account=self.custody, stock=self.stock, quantity=5,
                                purchase_price=Decimal("25.40"), purchase_date=date(2026, 10, 20))
        with self.assertRaises(IntegrityError):
            StockLot.objects.create(custody_account=self.custody, stock=self.stock, quantity=3,
                                    purchase_price=Decimal("25.50"),
                                    purchase_date=date(2026, 10, 20))