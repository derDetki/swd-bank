# its_project/test_dependency.py
# Prüft, dass der Container jeden Service samt Abhängigkeiten erzeugen kann.
# Projektteam: Otto Detki, Michael Öschlberger
from django.test import TestCase

import its_project
from core.interfaces import Accounts, FundsTransfer, StockCatalog, StockTrading


class TestDependencyContainer(TestCase):

    # wird vor jedem Test aufgerufen
    def setUp(self) -> None:
        self.container = its_project.get_container()

    def test_container_is_shared(self) -> None:
        self.assertIs(its_project.get_container(), self.container)

    def test_account_service(self) -> None:
        service = self.container.account_service()
        self.assertIsNotNone(service)
        self.assertIsInstance(service, Accounts)

    def test_transfer_service(self) -> None:
        service = self.container.transfer_service()
        self.assertIsNotNone(service)
        self.assertIsInstance(service, FundsTransfer)

    def test_stock_service(self) -> None:
        service = self.container.stock_service()
        self.assertIsNotNone(service)
        self.assertIsInstance(service, StockCatalog)

    def test_purchase_service(self) -> None:
        service = self.container.purchase_service()
        self.assertIsNotNone(service)
        self.assertIsInstance(service, StockTrading)
        # der Container hat die benötigte Schnittstelle Accounts injiziert ...
        self.assertIsInstance(service.accounts, Accounts)
        # ... und zwar dieselbe Singleton-Instanz, die auch alle anderen bekommen
        self.assertIs(service.accounts, self.container.account_service())
