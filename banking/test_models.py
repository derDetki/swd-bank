# banking/test_models.py
# Unit-Test 1: Geschäftsobjekte anlegen, speichern, neu aus der DB laden, prüfen.
from decimal import Decimal

from django.db import IntegrityError
from django.test import TestCase

from banking.models import Account, Bank, CheckingAccount, Customer, CustomerGroup


class TestBankingPersistence(TestCase):
    def setUp(self) -> None:
        # Stammdaten, die jeder Test braucht
        self.bank = Bank.objects.create(
            name="Bank A", address="Getreidegasse 1, 5020 Salzburg", bic="BKAAATWWXXX"
        )
        self.group = CustomerGroup.objects.create(
            name="Privatkunde", overdraft_limit=Decimal("1000.00")
        )
        self.customer = Customer.objects.create(
            bank=self.bank, group=self.group, customer_number="10001",
            name="Max Mustermann", address="Linzer Gasse 5, 5020 Salzburg",
        )

    def test_create_and_reload_checking_account(self) -> None:
        # anlegen und speichern
        account = CheckingAccount.objects.create(
            customer=self.customer, iban="AT611904300234573201", label="Girokonto Max"
        )

        # frisch aus der Datenbank laden (eigene Abfrage, nicht das Objekt im Speicher)
        reloaded = CheckingAccount.objects.get(pk=account.pk)

        # Felder prüfen
        self.assertEqual(reloaded.iban, "AT611904300234573201")
        self.assertEqual(reloaded.label, "Girokonto Max")
        self.assertEqual(reloaded.balance, Decimal("0.00"))   # Anfangssaldo 0,00 € (FA-03)
        self.assertIsNotNone(reloaded.opened_on)
        # über den Manager (Repository) auffindbar, auch über die Basisklasse
        self.assertEqual(Account.objects.get_by_iban("AT611904300234573201").pk, account.pk)

    def test_customer_number_unique_per_bank(self) -> None:
        # gleiche Kundennummer in derselben Bank -> Datenbank lehnt ab (FA-02)
        with self.assertRaises(IntegrityError):
            Customer.objects.create(
                bank=self.bank, group=self.group, customer_number="10001",
                name="Erika Musterfrau", address="Kaigasse 2, 5020 Salzburg",
            )