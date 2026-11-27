# SWD-LB Banking

Team: Otto Detki, Michael Öschlberger  
FH Salzburg, Software Design Lab, 2026

## Setup

```
uv sync
uv run python manage.py migrate
uv run python manage.py createsuperuser
uv run python manage.py seed_banking
uv run python manage.py seed_stocks
uv run python manage.py runserver
```

Anwendung: http://localhost:8000, Admin: http://localhost:8000/admin  
Demo-Logins aus den Seed-Daten: `max` und `erika`, Passwort `test1234!`

## Tests

```
uv run python manage.py test -v 2
```

Einzelne Module:

```
uv run python manage.py test its_project.test_dependency -v 2
uv run python manage.py test its_project.test_architecture -v 2
uv run python manage.py test banking.test_services -v 2
uv run python manage.py test trading.test_services -v 2
uv run python manage.py test trading.test_purchase_branches -v 2
uv run python manage.py test banking.test_transfer_branches -v 2
```

LB-05: `trading/test_purchase_branches.py` und `banking/test_transfer_branches.py` enthalten
einen Test pro `alt`-Zweig der Use-Case-Abläufe; die Komponente `banking` (Interface
`Accounts`) bzw. die Repositories sind dort mit `Mock(spec=...)` ersetzt.

## Architektur

| Komponente (App) | Verantwortung | Bietet an (core/interfaces.py) | Benötigt |
|---|---|---|---|
| `core` | Vertrag: Interfaces, Records, fachliche Fehler | – | – |
| `users` | Login-Benutzer (`AUTH_USER_MODEL`) | – | – |
| `banking` | Kunden, Konten, Buchungen, Überweisung (UC2) | `Accounts`, `FundsTransfer` | – |
| `trading` | Aktien, Depotposten, Aktienkauf (UC1) | `StockCatalog`, `StockTrading` | `Accounts` |

- Geschäftslogik steht in `services.py`, benannte Abfragen in `managers.py`.
- Eine App importiert nur aus `core` und aus sich selbst (geprüft durch `its_project/test_architecture.py`).
- Zwischen Komponenten werden Records aus `core/domain.py` ausgetauscht, keine Modelle.
- `its_project/containers.py` verdrahtet die Services (Dependency Injection).
- Diagramme: `docs/usecases.puml`, `docs/classes.puml`, `docs/components.puml`,
  `docs/activity_purchase.puml`, `docs/sequence_purchase.puml` (gerendert in `docs/out/`).

## Services ausprobieren (Django-Shell)

```
uv run python manage.py shell
>>> from decimal import Decimal
>>> from its_project import get_container
>>> from core.domain import TransferRequest
>>> from users.models import User
>>> c = get_container()
>>> max_id = User.objects.get(username="max").id
>>> c.stock_service().get_tradable_stocks()
>>> c.purchase_service().quote(max_id, "AT611904300234573203", "AT0000937503", 10)
>>> c.purchase_service().purchase(max_id, "AT611904300234573203", "AT0000937503", 10)
>>> c.transfer_service().transfer(max_id, TransferRequest(
...     source_iban="AT611904300234573201", target_iban="AT021100000012345678",
...     amount=Decimal("150.00"), text="Rechnung 4711"))
```
