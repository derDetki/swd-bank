# core/errors.py
# Fachliche Fehler, die Services werfen und Views (ab LB-06) in Meldungen übersetzen.
# Projektteam: Otto Detki, Michael Öschlberger
#
# Jeder Fehler entspricht einem alternativen Ablauf aus den Use-Case-Beschreibungen
# (Abschnitt 2.2.1 und 2.3.1 im Bericht).


class BankingError(Exception):
    """Basisklasse aller fachlichen Fehler. Die Meldung ist für den Kunden lesbar."""


class InvalidInput(BankingError):
    """Ungültige Eingabe: Betrag <= 0, mehr als zwei Nachkommastellen, Stückzahl <= 0,
    Quellkonto = Zielkonto, leerer Buchungstext (UC1 3a, UC2 4a)."""


class AccountNotFound(BankingError):
    """Konto bzw. Depot existiert nicht im Verbund (UC2 4b)."""


class AccessDenied(BankingError):
    """Das Konto gehört nicht dem angemeldeten Kunden."""


class TransferNotAllowed(BankingError):
    """Kontoarten passen nicht: Sparkonto-Regel oder Depot beteiligt (UC2 7b, 7c)."""


class InsufficientFunds(BankingError):
    """Keine ausreichende Deckung inkl. Überziehungsrahmen (UC1 6a, UC2 7a)."""


class StockNotFound(BankingError):
    """Zur ISIN gibt es keine handelbare Aktie."""


class InsufficientStock(BankingError):
    """Gewünschte Stückzahl übersteigt die verfügbare Menge (UC1 6b)."""

    def __init__(self, isin: str, requested: int, available: int) -> None:
        self.isin = isin
        self.requested = requested
        self.available = available
        super().__init__(
            f"Von {isin} sind nur noch {available} Stück verfügbar "
            f"(angefragt: {requested})."
        )


class DailyPurchaseLimitReached(BankingError):
    """Dieselbe ISIN wurde heute bereits für dieses Depot gekauft (UC1 6c, FA-23)."""
