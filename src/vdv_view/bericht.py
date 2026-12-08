"""Mängelbericht: ausgewählte Befunde je Regel, mit Regelbeschreibung, Kapitel und XML-Belegen.

Der Bericht ist eine eigenständige HTML-Datei (zum Weitergeben, als PDF über „Drucken“).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime

from lxml import etree

from vdv_view.analyse import Analyse
from vdv_view.fahrten import zeilenbereich
from vdv_view.pruefung import SCHWEREN, Befund
from vdv_view.regelkatalog import Regel, katalog

BEISPIELE = 5  # Belege mit XML-Ausschnitt je Regel
VOR, NACH = 3, 12  # Zeilen vor und nach der Befundzeile im Ausschnitt (ohne Element)
ELEMENT_MAX = 40  # längster Ausschnitt eines Elements


@dataclass(frozen=True)
class BelegZeile:
    nr: int  # Zeilennummer im Telegramm (wie auf der Telegrammseite)
    text: str
    markiert: bool


@dataclass(frozen=True)
class Beleg:
    befund: Befund
    empfang: datetime | None
    dienst: str
    zeilen: list[BelegZeile]


@dataclass
class Abschnitt:
    nummer: str
    regel: Regel | None
    befunde: list[Befund] = field(default_factory=list)
    belege: list[Beleg] = field(default_factory=list)

    @property
    def schweren(self) -> dict[str, int]:
        return {s: n for s in SCHWEREN if (n := sum(b.schwere == s for b in self.befunde))}


@dataclass(frozen=True)
class Bericht:
    analyse: Analyse
    abschnitte: list[Abschnitt]
    anmerkung: str
    erstellt: datetime


def _element_ab(wurzel: etree._Element | None, zeile: int) -> etree._Element | None:
    """Element, das in dieser Zeile beginnt (oberstes, falls mehrere)."""
    if wurzel is None or not zeile:
        return None
    for element in wurzel.iter():
        linie: object = element.sourceline
        if isinstance(element.tag, str) and linie == zeile:
            return element
    return None


def _ende(element: etree._Element, text: list[str]) -> int:
    """Letzte Zeile des Elements einschließlich seines Schluss-Tags."""
    anfang, ende = zeilenbereich(element)
    if len(element) == 0 and text[anfang - 1].rstrip().endswith("/>"):
        return anfang  # selbstschließend
    schluss = re.compile(rf"</(?:[\w.-]+:)?{re.escape(etree.QName(element).localname)}>")
    while ende < len(text) and not schluss.search(text[ende - 1]):
        ende += 1
    return ende


def _beleg(analyse: Analyse, befund: Befund) -> Beleg:
    telegramm = analyse.telegramm(befund.telegramm)
    if telegramm is None:
        return Beleg(befund, None, "", [])
    text = telegramm.xml.splitlines()
    mitte = befund.zeile if 1 <= befund.zeile <= len(text) else 0
    von = max(1, mitte - VOR) if mitte else 1
    bis = min(len(text), (mitte or 1) + NACH)
    element = _element_ab(telegramm.wurzel, mitte)
    if element is not None:  # Befund am Anfang eines Elements: genau dieses Element zeigen
        von, bis = mitte, min(_ende(element, text), mitte + ELEMENT_MAX - 1)
    zeilen = [BelegZeile(nr, text[nr - 1], nr == mitte) for nr in range(von, bis + 1)]
    return Beleg(befund, telegramm.zeit, telegramm.dienst or "", zeilen)


def erstelle_bericht(
    analyse: Analyse, regeln: list[str], gruppen: list[int], anmerkung: str = ""
) -> Bericht:
    """Befunde der gewählten Regeln und Befundgruppen (Nummern wie in analyse.gruppen)."""
    gewaehlt: dict[int, Befund] = {}
    for befund in analyse.befunde:
        if befund.regel in regeln:
            gewaehlt[id(befund)] = befund
    for nummer in gruppen:
        if 0 <= nummer < len(analyse.gruppen):
            for befund in analyse.gruppen[nummer].befunde:
                gewaehlt[id(befund)] = befund
    abschnitte: dict[str, Abschnitt] = {}
    for befund in sorted(gewaehlt.values(), key=lambda b: (b.telegramm, b.zeile, b.text)):
        abschnitt = abschnitte.setdefault(
            befund.regel, Abschnitt(befund.regel, katalog().get(befund.regel))
        )
        abschnitt.befunde.append(befund)
    for abschnitt in abschnitte.values():
        abschnitt.belege = [_beleg(analyse, b) for b in abschnitt.befunde[:BEISPIELE]]
    reihenfolge = sorted(
        abschnitte.values(),
        key=lambda a: (min(SCHWEREN.index(b.schwere) for b in a.befunde), a.nummer),
    )
    return Bericht(analyse, reihenfolge, anmerkung.strip(), datetime.now().astimezone())


def dateiname(bericht: Bericht) -> str:
    return f"maengelbericht_{bericht.erstellt.strftime('%Y-%m-%d_%H%M')}.html"
