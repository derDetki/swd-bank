# trading/models.py
# Handelbare Aktien und die gekauften Depotposten.
# Modelle der App "banking" werden per String referenziert, nicht importiert.
from decimal import Decimal

from django.db import models
from django.db.models import Q
from django.utils import timezone

from trading.managers import StockLotManager, StockManager


class Stock(models.Model):
    """Handelbare Aktie, eindeutig über die ISIN (FA-05)."""

    objects: StockManager = StockManager()

    isin: str = models.CharField("ISIN", max_length=12, unique=True)
    name: str = models.CharField(max_length=100)
    available_quantity: int = models.PositiveIntegerField(default=0)
    price: Decimal = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        verbose_name = "Aktie"
        verbose_name_plural = "Aktien"
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.isin})"


class StockLot(models.Model):
    """Depotposten: ein Kauf mit Kaufdatum, Menge und Kaufkurs (FA-22)."""

    objects: StockLotManager = StockLotManager()

    # Referenz auf ein Modell einer anderen App als String "app_label.ModelName"
    custody_account = models.ForeignKey(
        "banking.CustodyAccount", on_delete=models.PROTECT, related_name="lots"
    )
    stock = models.ForeignKey(Stock, on_delete=models.PROTECT, related_name="lots")
    # Lastschrift am Referenz-Girokonto, die zu diesem Kauf gehört
    booking = models.OneToOneField(
        "banking.Transaction", on_delete=models.PROTECT, null=True, blank=True,
        related_name="stock_lot",
    )
    purchase_date = models.DateField(default=timezone.localdate)
    quantity: int = models.PositiveIntegerField()
    purchase_price: Decimal = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        verbose_name = "Depotposten"
        verbose_name_plural = "Depotposten"
        ordering = ["-purchase_date"]
        constraints = [
            # FA-23: höchstens ein Kauf derselben Aktie je Depot und Tag.
            # Als DB-Constraint greift die Regel auch bei parallelem Zugriff (NFA-01).
            models.UniqueConstraint(
                fields=["custody_account", "stock", "purchase_date"],
                name="one_purchase_per_stock_per_day",
            ),
            models.CheckConstraint(condition=Q(quantity__gt=0), name="stocklot_quantity_positive"),
        ]

    def __str__(self) -> str:
        return f"{self.quantity} × {self.stock.isin} @ {self.purchase_price} ({self.purchase_date})"