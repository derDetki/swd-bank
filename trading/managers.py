# trading/managers.py
from typing import TYPE_CHECKING, Optional

from django.db import models

if TYPE_CHECKING:
    from trading.models import Stock


class StockManager(models.Manager):
    def get_by_isin(self, isin: str) -> Optional["Stock"]:
        return self.get_queryset().filter(isin=isin).first()

    def tradable(self) -> models.QuerySet:
        """Aktien, von denen noch Stück verfügbar sind (Liste für UC1, Schritt 2)."""
        return self.get_queryset().filter(available_quantity__gt=0)


class StockLotManager(models.Manager):
    def of_custody_account(self, custody_account) -> models.QuerySet:
        """Alle Depotposten eines Depots (Basis für die Depotübersicht, FA-24)."""
        return self.get_queryset().filter(custody_account=custody_account)