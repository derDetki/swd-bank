# banking/managers.py
# Manager = "Repository" für unsere Modelle: hier stehen die benannten Abfragen,
# damit Services keine Query-Details kennen müssen.
# Projektteam: Otto Detki, Michael Öschlberger
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from django.db import models
from django.db.models import F

if TYPE_CHECKING:
    # banking/models.py importiert dieses Modul -> Import nur für die Typprüfung
    from banking.models import Account, Bank, Customer

# Die Kontoarten sind Kindtabellen von Account (Multi-Table-Inheritance).
# select_related auf diese Rückwärts-Beziehungen lädt die Kontoart in derselben Abfrage.
ACCOUNT_RELATED = (
    "customer__bank",
    "customer__group",
    "checkingaccount",
    "savingaccount",
    "custodyaccount",
)


class BankManager(models.Manager):
    def get_by_bic(self, bic: str) -> Optional["Bank"]:
        return self.get_queryset().filter(bic=bic).first()


class CustomerManager(models.Manager):
    def get_by_number(self, bank: "Bank", customer_number: str) -> Optional["Customer"]:
        return self.get_queryset().filter(bank=bank, customer_number=customer_number).first()

    def get_by_user(self, user_id: int) -> Optional["Customer"]:
        """Kunde, der mit dem Login-Benutzer verknüpft ist."""
        return (
            self.get_queryset()
            .select_related("bank", "group")
            .filter(user_id=user_id)
            .first()
        )


class AccountManager(models.Manager):
    def get_by_iban(self, iban: str) -> Optional["Account"]:
        return self.get_queryset().select_related(*ACCOUNT_RELATED).filter(iban=iban).first()

    def get_by_id(self, account_id: int) -> Optional["Account"]:
        return self.get_queryset().select_related(*ACCOUNT_RELATED).filter(id=account_id).first()

    def of_customer(self, customer: "Customer") -> models.QuerySet:
        return self.get_queryset().filter(customer=customer)

    def of_user(self, user_id: int) -> models.QuerySet:
        """Alle Konten des Kunden, der mit dem Login-Benutzer verknüpft ist."""
        return self.get_queryset().select_related(*ACCOUNT_RELATED).filter(customer__user_id=user_id)

    def debit_if_covered(self, account_id: int, amount: Decimal, overdraft_limit: Decimal) -> bool:
        """Bedingte Lastschrift in EINER SQL-Anweisung (NFA-01).

        UPDATE account SET balance = balance - amount
        WHERE id = account_id AND balance >= amount - overdraft_limit

        Prüfung und Änderung passieren atomar in der Datenbank. Zwei parallele
        Lastschriften können sich deshalb nicht gegenseitig "überholen": die zweite
        sieht bereits den reduzierten Saldo. Rückgabe False = keine Deckung.
        """
        updated = (
            self.get_queryset()
            .filter(id=account_id, balance__gte=amount - overdraft_limit)
            .update(balance=F("balance") - amount)
        )
        return updated == 1

    def credit(self, account_id: int, amount: Decimal) -> None:
        """Gutschrift, ebenfalls als einzelne SQL-Anweisung mit F()-Ausdruck."""
        self.get_queryset().filter(id=account_id).update(balance=F("balance") + amount)


class TransactionManager(models.Manager):
    def of_iban(self, iban: str, limit: int = 50) -> models.QuerySet:
        """Die letzten Buchungen eines Kontos, neueste zuerst."""
        return self.get_queryset().filter(account__iban=iban).order_by("-executed_at", "-id")[:limit]
