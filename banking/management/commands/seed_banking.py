# banking/management/commands/seed_banking.py
# Seed-Daten der Komponente banking: 2 Banken, 2 Kundengruppen, 2 Kunden mit Login,
# Girokonto, Sparkonto und Depot. Kann mehrfach ausgeführt werden (idempotent).
# Aufruf: uv run python manage.py seed_banking
# Projektteam: Otto Detki, Michael Öschlberger
#
# Alle Daten sind fiktiv (DSGVO). Startguthaben entsteht über eine Bareinzahlung in
# der Filiale, damit Saldo und Buchungen zusammenpassen (Z5).
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction

from banking.models import (
    AuditEntry,
    Bank,
    Channel,
    CheckingAccount,
    CustodyAccount,
    Customer,
    CustomerGroup,
    SavingAccount,
    Transaction,
)

PASSWORD = "test1234!"


class Command(BaseCommand):
    help = "Legt Demo-Stammdaten für Bank A und Bank B an."

    @transaction.atomic
    def handle(self, *args, **options) -> None:
        bank_a, _ = Bank.objects.get_or_create(
            bic="BKAAATWWXXX", defaults={"name": "Bank A", "address": "Getreidegasse 1, 5020 Salzburg"})
        bank_b, _ = Bank.objects.get_or_create(
            bic="BKBBATWWXXX", defaults={"name": "Bank B", "address": "Mirabellplatz 4, 5020 Salzburg"})
        privat, _ = CustomerGroup.objects.get_or_create(
            name="Privatkunde", defaults={"overdraft_limit": Decimal("1000.00")})
        gewerbe, _ = CustomerGroup.objects.get_or_create(
            name="Gewerbekunde", defaults={"overdraft_limit": Decimal("5000.00")})

        max_customer = self._customer("max", bank_a, privat, "10001", "Max Mustermann",
                                      "Linzer Gasse 5, 5020 Salzburg")
        erika_customer = self._customer("erika", bank_b, gewerbe, "20001", "Erika Musterfrau e.U.",
                                        "Kaigasse 2, 5020 Salzburg")

        max_giro = self._checking(max_customer, "AT611904300234573201", "Girokonto Max", Decimal("5000.00"))
        self._saving(max_customer, "AT611904300234573202", "Sparkonto Max", max_giro)
        self._custody(max_customer, "AT611904300234573203", "Depot Max", max_giro)
        self._checking(erika_customer, "AT021100000012345678", "Geschäftskonto Erika", Decimal("2000.00"))

        self.stdout.write(self.style.SUCCESS(
            f"Seed banking fertig. Login: max / erika, Passwort: {PASSWORD}"))

    # -- Hilfsmethoden ---------------------------------------------------------

    def _customer(self, username, bank, group, number, name, address) -> Customer:
        user_model = get_user_model()
        user, created = user_model.objects.get_or_create(username=username)
        if created:
            user.set_password(PASSWORD)
            user.save()
        customer, _ = Customer.objects.get_or_create(
            bank=bank, customer_number=number,
            defaults={"group": group, "name": name, "address": address, "user": user})
        return customer

    def _checking(self, customer, iban, label, deposit: Decimal) -> CheckingAccount:
        account, created = CheckingAccount.objects.get_or_create(
            iban=iban, defaults={"customer": customer, "label": label})
        if created and deposit > 0:
            # Anfangssaldo 0,00 € (FA-03) + Bareinzahlung in der Filiale
            Transaction.objects.create(account=account, text="Bareinzahlung (Seed)", amount=deposit,
                                       channel=Channel.BRANCH)
            AuditEntry.objects.create(channel=Channel.BRANCH, action="CASH_DEPOSIT",
                                      target_account=account, amount=deposit, details="Seed-Daten")
            account.balance = deposit
            account.save(update_fields=["balance"])
        return account

    def _saving(self, customer, iban, label, reference) -> SavingAccount:
        account, _ = SavingAccount.objects.get_or_create(
            iban=iban, defaults={"customer": customer, "label": label, "reference_account": reference})
        return account

    def _custody(self, customer, iban, label, reference) -> CustodyAccount:
        account, _ = CustodyAccount.objects.get_or_create(
            iban=iban, defaults={"customer": customer, "label": label, "reference_account": reference})
        return account
