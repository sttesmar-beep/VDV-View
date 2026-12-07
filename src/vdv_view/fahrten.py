"""Fahrten aus den AUS-Telegrammen sammeln (IstFahrt)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from lxml import etree

from vdv_view.einlesen import Telegramm
from vdv_view.pruefung import SCHWEREN, Befund


def _text(element: etree._Element, pfad: str) -> str:
    """Text eines Unterelements, unabhängig von einem Namensraum."""
    treffer = element.find("/".join("{*}" + teil for teil in pfad.split("/")))
    return (treffer.text or "").strip() if treffer is not None else ""


@dataclass
class Fahrt:
    """Eine Fahrt mit allen Meldungen (IstFahrt) aus dem Mitschnitt."""

    schluessel: str
    linie: str
    richtung: str
    fahrt: str
    betriebstag: str
    meldungen: list[int] = field(default_factory=list)  # Telegramm-Nummern
    halte: set[str] = field(default_factory=set)
    erste: datetime | None = None
    letzte: datetime | None = None
    komplettfahrten: int = 0
    faellt_aus: bool = False
    zusatzfahrt: bool = False
    # (Telegramm-Nummer, IstFahrt-Element) je Meldung – Grundlage der Perlenschnur
    ist_fahrten: list[tuple[int, etree._Element]] = field(
        default_factory=list, repr=False, compare=False
    )
    befunde: list[Befund] = field(default_factory=list, repr=False, compare=False)
    # Anzahl Halte je Perlenfarbe (siehe perlenschnur.ZUSTAENDE), gesetzt von zaehle_zustaende
    zustaende: dict[str, int] = field(default_factory=dict, repr=False, compare=False)
    # Anzahl Halte je Echtzeit (siehe perlenschnur.ECHTZEIT), unabhängig von Befunden
    echtzeit: dict[str, int] = field(default_factory=dict, repr=False, compare=False)

    @property
    def hat_echtzeit(self) -> bool:
        """Mindestens ein Halt mit Prognose oder Ist-Zeit."""
        return self.echtzeit.get("real", 0) + self.echtzeit.get("prognose", 0) > 0

    @property
    def zaehler_schwere(self) -> dict[str, int]:
        return {s: sum(b.schwere == s for b in self.befunde) for s in SCHWEREN}


def fahrt_schluessel(ist_fahrt: etree._Element) -> tuple[str, str, str]:
    """(Schlüssel, Fahrt, Betriebstag) – über FahrtID, sonst über FahrtStartEnde."""
    bezeichner = _text(ist_fahrt, "FahrtRef/FahrtID/FahrtBezeichner")
    tag = _text(ist_fahrt, "FahrtRef/FahrtID/Betriebstag")
    if bezeichner:
        return f"{bezeichner}|{tag}", bezeichner, tag
    start = _text(ist_fahrt, "FahrtRef/FahrtStartEnde/StartHaltID")
    zeit = _text(ist_fahrt, "FahrtRef/FahrtStartEnde/Startzeit")
    ende = _text(ist_fahrt, "FahrtRef/FahrtStartEnde/EndHaltID")
    return f"{start}@{zeit}>{ende}", f"{start} {zeit[11:16]} → {ende}", zeit[:10]


def sammle_fahrten(telegramme: list[Telegramm]) -> list[Fahrt]:
    """Alle IstFahrt-Meldungen je Fahrt; sortiert nach Linie, Betriebstag, Fahrt."""
    fahrten: dict[str, Fahrt] = {}
    for telegramm in telegramme:
        if telegramm.wurzel is None:
            continue
        for ist_fahrt in telegramm.wurzel.iter("{*}IstFahrt"):
            schluessel, bezeichnung, tag = fahrt_schluessel(ist_fahrt)
            fahrt = fahrten.get(schluessel)
            if fahrt is None:
                linie = _text(ist_fahrt, "LinienText") or _text(ist_fahrt, "LinienID")
                fahrt = Fahrt(schluessel, linie, _text(ist_fahrt, "RichtungsID"), bezeichnung, tag)
                fahrten[schluessel] = fahrt
            fahrt.meldungen.append(telegramm.nummer)
            fahrt.ist_fahrten.append((telegramm.nummer, ist_fahrt))
            for halt in ist_fahrt.iter("{*}IstHalt"):
                fahrt.halte.add(_text(halt, "HaltID"))
            if telegramm.zeit is not None:
                fahrt.erste = fahrt.erste or telegramm.zeit
                fahrt.letzte = telegramm.zeit
            fahrt.komplettfahrten += _text(ist_fahrt, "Komplettfahrt") == "true"
            fahrt.faellt_aus |= _text(ist_fahrt, "FaelltAus") == "true"
            fahrt.zusatzfahrt |= _text(ist_fahrt, "Zusatzfahrt") == "true"
    return sorted(fahrten.values(), key=lambda f: (f.linie, f.betriebstag, f.fahrt, f.schluessel))


def zeilenbereich(element: etree._Element) -> tuple[int, int]:
    """Erste und letzte Zeile eines Elements im (ggf. formatierten) Telegramm."""
    zeilen: list[int] = []
    for unterelement in element.iter():
        zeile = unterelement.sourceline
        if isinstance(zeile, int):
            zeilen.append(zeile)
    return (min(zeilen), max(zeilen)) if zeilen else (0, 0)


def ordne_befunde(fahrten: list[Fahrt], befunde: list[Befund]) -> None:
    """Befunde mit Zeilenangabe der Fahrt zuordnen, in deren IstFahrt die Zeile liegt."""
    bereiche: dict[int, list[tuple[int, int, Fahrt]]] = {}
    for fahrt in fahrten:
        fahrt.befunde = []
        for nummer, element in fahrt.ist_fahrten:
            bereiche.setdefault(nummer, []).append((*zeilenbereich(element), fahrt))
    for befund in befunde:
        for anfang, ende, fahrt in bereiche.get(befund.telegramm, []):
            if befund.zeile and anfang <= befund.zeile <= ende:
                fahrt.befunde.append(befund)
                break
