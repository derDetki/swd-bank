# banking/managers.py
# Manager = "Repository" für unsere Modelle: hier stehen die benannten Abfragen,
# damit Services und Views später keine Query-Details kennen müssen.
from typing import TYPE_CHECKING, Optional

from django.db import models

if TYPE_CHECKING:
    # banking/models.py importiert dieses Modul -> Import nur für die Typprüfung
    from banking.models import Account, Bank, Customer


class BankManager(models.Manager):
    def get_by_bic(self, bic: str) -> Optional["Bank"]:
        return self.get_queryset().filter(bic=bic).first()


class CustomerManager(models.Manager):
    def get_by_number(self, bank: "Bank", customer_number: str) -> Optional["Customer"]:
        return self.get_queryset().filter(bank=bank, customer_number=customer_number).first()


class AccountManager(models.Manager):
    def get_by_iban(self, iban: str) -> Optional["Account"]:
        return self.get_queryset().filter(iban=iban).first()

    def of_customer(self, customer: "Customer") -> models.QuerySet:
        return self.get_queryset().filter(customer=customer)