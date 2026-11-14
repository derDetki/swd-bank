# its_project/containers.py
# Verdrahtung der Komponenten (Assembly-Konnektoren im Komponentendiagramm).
# Projektteam: Otto Detki, Michael Öschlberger
#
# Das ist die EINZIGE Stelle, an der die Komponenten aufeinandertreffen:
# Hier wird entschieden, welche konkrete Klasse welches Interface aus core erfüllt.
# Soll z. B. eine andere Konten-Implementierung verwendet werden, ändert sich nur
# diese Datei, nicht der Code von trading.
from dependency_injector import containers, providers

from banking.services import AccountService, TransferService
from trading.services import PurchaseService, StockService


class Container(containers.DeclarativeContainer):
    # Komponente banking: bietet Accounts und FundsTransfer an
    account_service = providers.Singleton(AccountService)
    transfer_service = providers.Singleton(TransferService)

    # Komponente trading: bietet StockCatalog und StockTrading an,
    # benötigt Accounts -> bekommt den AccountService über den Konstruktor
    stock_service = providers.Singleton(StockService)
    purchase_service = providers.Singleton(PurchaseService, accounts=account_service)
