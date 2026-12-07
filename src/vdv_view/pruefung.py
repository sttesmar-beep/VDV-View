"""Prüfungen und Befunde. Stufe a: Lesbarkeit (A1), Schema (A2), Prüfvermerke (A3)."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from vdv_view.einlesen import Telegramm
from vdv_view.schemas import SchemaVerzeichnis

FEHLER = "Fehler"
WARNUNG = "Warnung"
HINWEIS = "Hinweis"
SCHWEREN = (FEHLER, WARNUNG, HINWEIS)


@dataclass(frozen=True)
class Befund:
    """Ein einzelnes Prüfergebnis."""

    regel: str
    schwere: str
    text: str
    telegramm: int  # Nummer des Telegramms
    zeile: int = 0  # Zeile im Telegramm (bei Schemafehlern)


@dataclass(frozen=True)
class BefundGruppe:
    """Gleiche Befunde zusammengefasst."""

    regel: str
    schwere: str
    text: str
    befunde: tuple[Befund, ...]

    @property
    def anzahl(self) -> int:
        return len(self.befunde)


def pruefe_lesbarkeit(telegramme: list[Telegramm]) -> list[Befund]:
    """A1: Jedes Telegramm ist wohlgeformtes XML."""
    return [
        Befund("A1", FEHLER, f"XML nicht lesbar: {t.lesefehler}", t.nummer)
        for t in telegramme
        if t.lesefehler
    ]


def pruefe_schema(
    telegramme: list[Telegramm], verzeichnis: SchemaVerzeichnis, version: str
) -> list[Befund]:
    """A2: Jedes lesbare Telegramm ist gültig gegen das XSD der Version."""
    schema = verzeichnis.schema(version) if version else None
    if schema is None:
        return []
    befunde = []
    for telegramm in telegramme:
        if telegramm.wurzel is None or schema.validate(telegramm.wurzel):
            continue
        for fehler in schema.error_log:  # type: ignore[attr-defined]  # lxml-stubs unvollständig
            befunde.append(Befund("A2", FEHLER, fehler.message, telegramm.nummer, fehler.line))
    return befunde


def pruefe_vermerke(telegramme: list[Telegramm], schema_befunde: list[Befund]) -> list[Befund]:
    """A3: Prüfvermerke des Überwachungswerkzeugs übernehmen und mit A2 abgleichen."""
    mit_a2 = {b.telegramm for b in schema_befunde}
    befunde = []
    for t in telegramme:
        if not t.vermerk:
            continue
        abgleich = "von A2 bestätigt" if t.nummer in mit_a2 else "von A2 nicht bestätigt"
        befunde.append(Befund("A3", HINWEIS, f"Prüfvermerk ({abgleich}): {t.vermerk}", t.nummer))
    return befunde


def gruppiere(befunde: list[Befund]) -> list[BefundGruppe]:
    """Gruppen nach Schwere, Regel und Text; häufigste zuerst."""
    gruppen: dict[tuple[str, str, str], list[Befund]] = defaultdict(list)
    for befund in befunde:
        gruppen[(befund.schwere, befund.regel, befund.text)].append(befund)
    ergebnis = [
        BefundGruppe(regel, schwere, text, tuple(liste))
        for (schwere, regel, text), liste in gruppen.items()
    ]
    ergebnis.sort(key=lambda g: (SCHWEREN.index(g.schwere), -g.anzahl, g.regel, g.text))
    return ergebnis
