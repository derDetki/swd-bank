# its_project/test_architecture.py
# Prüft automatisch die Abhängigkeitsregel aus LB-04 (Abschnitt 4.1):
# Eine Komponente importiert nur aus core und aus sich selbst, nie aus einer anderen App.
# Testdateien und Migrationen sind ausgenommen (Tests dürfen Komponenten zusammensetzen).
# Projektteam: Otto Detki, Michael Öschlberger
import ast
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

COMPONENTS = {"users", "banking", "trading"}


def imported_modules(path: Path) -> list[str]:
    """Alle absolut importierten Module einer Python-Datei."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            modules.append(node.module)
    return modules


class TestDependencyRule(SimpleTestCase):
    def test_components_import_only_core_and_themselves(self) -> None:
        violations = []
        for app in sorted(COMPONENTS):
            for path in sorted((Path(settings.BASE_DIR) / app).rglob("*.py")):
                if path.name.startswith("test") or "migrations" in path.parts:
                    continue
                for module in imported_modules(path):
                    top = module.split(".")[0]
                    if top in COMPONENTS and top != app:
                        violations.append(f"{path.relative_to(settings.BASE_DIR)} importiert {module}")
        self.assertEqual(violations, [], "Verstöße gegen die Abhängigkeitsregel")

    def test_core_imports_no_component(self) -> None:
        core_dir = Path(settings.BASE_DIR) / "core"
        for path in core_dir.rglob("*.py"):
            for module in imported_modules(path):
                self.assertNotIn(module.split(".")[0], COMPONENTS, f"{path.name} importiert {module}")
