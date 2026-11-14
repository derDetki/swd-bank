# core/apps.py
# Projektteam: Otto Detki, Michael Öschlberger
from django.apps import AppConfig


class CoreConfig(AppConfig):
    """Gemeinsamer Vertrag der Komponenten: Interfaces, Records, fachliche Fehler.

    Enthält keine Geschäftslogik und keine Modelle.
    """

    name = "core"
    verbose_name = "Core (Schnittstellen)"
