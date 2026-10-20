# trading/admin.py
from django.contrib import admin

from trading.models import Stock, StockLot


@admin.register(Stock)
class StockAdmin(admin.ModelAdmin):
    list_display = ("name", "isin", "price", "available_quantity")
    search_fields = ("name", "isin")


@admin.register(StockLot)
class StockLotAdmin(admin.ModelAdmin):
    list_display = ("custody_account", "stock", "quantity", "purchase_price", "purchase_date")
    list_filter = ("stock",)