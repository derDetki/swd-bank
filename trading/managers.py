# trading/managers.py
# Repositories für Aktien und Depotposten.
# Projektteam: Otto Detki, Michael Öschlberger
from datetime import date
from typing import TYPE_CHECKING, Optional

from django.db import models
from django.db.models import F

if TYPE_CHECKING:
    from trading.models import Stock


class StockManager(models.Manager):
    def get_by_isin(self, isin: str) -> Optional["Stock"]:
        return self.get_queryset().filter(isin=isin).first()

    def get_by_id(self, stock_id: int) -> Optional["Stock"]:
        return self.get_queryset().filter(id=stock_id).first()

    def tradable(self) -> models.QuerySet:
        """Aktien, von denen noch Stück verfügbar sind (Liste für UC1, Schritt 2)."""
        return self.get_queryset().filter(available_quantity__gt=0)

    def reduce_if_available(self, stock_id: int, quantity: int) -> bool:
        """Verfügbare Menge in EINER SQL-Anweisung reduzieren (NFA-01, kein Überverkauf).

        UPDATE stock SET available_quantity = available_quantity - quantity
        WHERE id = stock_id AND available_quantity >= quantity

        Rückgabe False = nicht genug Stück verfügbar; dann wurde nichts geändert.
        """
        updated = (
            self.get_queryset()
            .filter(id=stock_id, available_quantity__gte=quantity)
            .update(available_quantity=F("available_quantity") - quantity)
        )
        return updated == 1


class StockLotManager(models.Manager):
    def of_custody_account(self, custody_account) -> models.QuerySet:
        """Alle Depotposten eines Depots (Basis für die Depotübersicht, FA-24).

        `custody_account` darf ein Depot-Objekt oder dessen ID sein.
        """
        return self.get_queryset().select_related("stock").filter(custody_account=custody_account)

    def exists_for_day(self, custody_account_id: int, stock_id: int, day: date) -> bool:
        """Gibt es heute schon einen Kauf dieser Aktie in diesem Depot? (FA-23)"""
        return (
            self.get_queryset()
            .filter(custody_account_id=custody_account_id, stock_id=stock_id, purchase_date=day)
            .exists()
        )
