# trading/management/commands/seed_stocks.py
# Seed-Daten der Komponente trading: Liste handelbarer Aktien (fiktive Kurse).
# Aufruf: uv run python manage.py seed_stocks
# Projektteam: Otto Detki, Michael Öschlberger
from decimal import Decimal

from django.core.management.base import BaseCommand

from trading.models import Stock

STOCKS = [
    # ISIN,          Name,                    Kurs (fiktiv), verfügbare Menge
    ("AT0000937503", "voestalpine AG", Decimal("25.40"), 1000),
    ("AT0000652011", "Erste Group Bank AG", Decimal("60.10"), 800),
    ("AT0000743059", "OMV AG", Decimal("47.80"), 1200),
    ("AT0000746409", "Verbund AG", Decimal("70.25"), 500),
    ("AT0000730007", "Andritz AG", Decimal("58.90"), 600),
]


class Command(BaseCommand):
    help = "Legt die Liste handelbarer Aktien an bzw. setzt Kurs und Menge zurück."

    def handle(self, *args, **options) -> None:
        for isin, name, price, quantity in STOCKS:
            Stock.objects.update_or_create(
                isin=isin, defaults={"name": name, "price": price, "available_quantity": quantity})
        self.stdout.write(self.style.SUCCESS(f"Seed trading fertig: {len(STOCKS)} Aktien."))
