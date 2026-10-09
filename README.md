# SWD-LB Banking

Team: Otto Detki, Michael Öschlberger  
FH Salzburg, Software Design Lab, 2026

## Setup

```
uv sync
uv run python manage.py migrate
uv run python manage.py createsuperuser
uv run python manage.py runserver
```

Anwendung: http://localhost:8000, Admin: http://localhost:8000/admin