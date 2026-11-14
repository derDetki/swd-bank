# its_project/__init__.py
# Projektteam: Otto Detki, Michael Öschlberger
#
# Zugriff auf den Dependency-Container. Der Container wird erst beim ersten Aufruf
# importiert und erzeugt: Dieses Paket wird schon beim Laden der Settings importiert,
# zu diesem Zeitpunkt dürfen noch keine Modelle (und damit keine Services) geladen werden.
_container = None


def get_container():
    """Liefert den (einzigen) Container der Anwendung."""
    global _container
    if _container is None:
        from its_project.containers import Container

        _container = Container()
    return _container
