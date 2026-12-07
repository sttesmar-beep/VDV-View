"""Fahrten aus den AUS-Telegrammen sammeln (IstFahrt)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from lxml import etree

from vdv_view.einlesen import Telegramm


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
            for halt in ist_fahrt.iter("{*}IstHalt"):
                fahrt.halte.add(_text(halt, "HaltID"))
            if telegramm.zeit is not None:
                fahrt.erste = fahrt.erste or telegramm.zeit
                fahrt.letzte = telegramm.zeit
            fahrt.komplettfahrten += _text(ist_fahrt, "Komplettfahrt") == "true"
            fahrt.faellt_aus |= _text(ist_fahrt, "FaelltAus") == "true"
            fahrt.zusatzfahrt |= _text(ist_fahrt, "Zusatzfahrt") == "true"
    return sorted(fahrten.values(), key=lambda f: (f.linie, f.betriebstag, f.fahrt, f.schluessel))
