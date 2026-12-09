"""Prüfregeln mit Kurzbeschreibung und Kapitel – gelesen aus docs/pruefregeln.md (einzige Quelle).

Fehlt die Datei (z. B. Werkzeug ohne Repository), bleibt der Katalog leer; Berichte nennen dann nur
die Regelnummer.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

KATALOG = Path(__file__).resolve().parents[2] / "docs" / "pruefregeln.md"
# Standard-Schrift je Abschnitt, wenn das Kapitel keine eigene Angabe (453/454) trägt
_SCHRIFT = (("(DFI)", "VDV 453"), ("Kommunikation", "VDV 453"), ("Stufe", "VDV 454"))
_ZEILE = re.compile(r"^\|\s*([A-Z][0-9]+)\s*\|")


@dataclass(frozen=True)
class Regel:
    nummer: str
    text: str
    kapitel: str  # z. B. „VDV 453, Kap. 6.3.8.3.1“ oder leer
    schwere: str
    abschnitt: str
    name: str = ""  # sprechender Kurzname, z. B. „Ist-Zeit in der Zukunft“


def _kapitel(wert: str, schrift: str) -> str:
    wert = wert.strip()
    if not wert:
        return ""
    if wert.startswith(("453", "454")):
        return f"VDV {wert.replace(' ', ', Kap. ', 1)}"
    if not wert[0].isdigit():  # „Werkzeug“, „ZHV“: keine VDV-Kapitel
        return wert
    return f"{schrift}, Kap. {wert}"


def lies_katalog(text: str) -> dict[str, Regel]:
    """Alle Tabellenzeilen `| Nr | Regel | … |` unter den Überschriften `## …`."""
    regeln: dict[str, Regel] = {}
    abschnitt = ""
    spalten: list[str] = []
    for zeile in text.splitlines():
        if zeile.startswith("#"):
            abschnitt = zeile.lstrip("#").strip()
            spalten = []
        elif zeile.startswith("| Nr"):
            spalten = [s.strip() for s in zeile.strip().strip("|").split("|")]
        elif spalten and _ZEILE.match(zeile):
            werte = dict(
                zip(spalten, (w.strip() for w in zeile.strip().strip("|").split("|")), strict=False)
            )
            schrift = next((s for marke, s in _SCHRIFT if marke in abschnitt), "")
            nummer = werte.get("Nr", "")
            regeln[nummer] = Regel(
                nummer=nummer,
                text=werte.get("Regel", "").replace("`", ""),
                kapitel=_kapitel(werte.get("Kapitel", ""), schrift),
                schwere=werte.get("Schwere", ""),
                abschnitt=abschnitt,
                name=werte.get("Name", ""),
            )
    return regeln


@cache
def katalog() -> dict[str, Regel]:
    try:
        return lies_katalog(KATALOG.read_text(encoding="utf-8"))
    except OSError:
        return {}


def regel_mit_name(nummer: str) -> str:
    """Kürzel und sprechender Name, z. B. „C12 · Ist-Zeit in der Zukunft“; unbekannt: nur Kürzel."""
    regel = katalog().get(nummer)
    return f"{nummer} · {regel.name}" if regel and regel.name else nummer


def regel_name(nummer: str) -> str:
    """Nur der sprechende Name, leer wenn unbekannt."""
    regel = katalog().get(nummer)
    return regel.name if regel else ""
