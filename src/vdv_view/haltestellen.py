"""Haltestellennamen: aus dem Mitschnitt und optional aus einer eigenen Haltestellenliste.

Im Mitschnitt stehen Namen im IstHalt (`HaltestellenName`), in REF-AUS (SollHalt) und bei DFI in
der FahrtInfo (`StartHst`/`StartHstLang`, `ZielHst`/`ZielHstLang`). Die Liste ist eine CSV-Datei
mit HaltID und Name (Trenner `;`, `,` oder Tab; mit oder ohne Kopfzeile; UTF-8 oder Windows-1252).
Sie liegt außerhalb des Repositorys: `VDV_VIEW_HALTESTELLEN` oder
`%LOCALAPPDATA%\\VDV-View\\haltestellen.csv`. Ein im Mitschnitt gesendeter Name geht vor.
"""

from __future__ import annotations

import csv
import io
import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from lxml import etree

from vdv_view.einlesen import Telegramm

log = logging.getLogger(__name__)

UMGEBUNG_LISTE = "VDV_VIEW_HALTESTELLEN"
_TRENNER = (";", "\t", ",")
_ID_SPALTEN = ("haltid", "dhid", "id", "haltestellenid", "nr")
_NAME_SPALTEN = ("name", "haltestellenname", "haltestelle")
# DFI: Kennung → langer Name in der FahrtInfo
_PAARE = (("StartHst", "StartHstLang"), ("ZielHst", "ZielHstLang"))


@dataclass(frozen=True)
class Haltestellenliste:
    namen: dict[str, str]
    quelle: Path
    hinweis: str = ""  # Grund, wenn die Datei nichts liefert


def listendatei(umgebung: Mapping[str, str] | None = None) -> Path:
    werte = dict(os.environ) if umgebung is None else umgebung
    if werte.get(UMGEBUNG_LISTE):
        return Path(werte[UMGEBUNG_LISTE])
    basis = werte.get("LOCALAPPDATA") or str(Path.home() / ".config")
    return Path(basis) / "VDV-View" / "haltestellen.csv"


def _dekodiere(daten: bytes) -> str:
    try:
        return daten.decode("utf-8-sig")
    except UnicodeDecodeError:
        return daten.decode("cp1252", errors="replace")


def _trenner(kopf: str) -> str:
    """Trenner der ersten Zeile: der häufigste von ; Tab , außerhalb von Anführungszeichen."""
    ausserhalb = "".join(teil for i, teil in enumerate(kopf.split('"')) if i % 2 == 0)
    return max(_TRENNER, key=ausserhalb.count)


def lies_liste(pfad: Path) -> Haltestellenliste:
    """Liest die Liste; Fehler stehen im Hinweis (die Prüfung läuft auch ohne Namen)."""
    try:
        text = _dekodiere(pfad.read_bytes())
    except OSError as fehler:
        return Haltestellenliste({}, pfad, f"Haltestellenliste nicht lesbar: {fehler.strerror}")
    trenner = _trenner(text.split("\n", 1)[0])
    zeilen = list(csv.reader(io.StringIO(text), delimiter=trenner))
    zeilen = [[zelle.strip() for zelle in z] for z in zeilen if any(zelle.strip() for zelle in z)]
    id_spalte, name_spalte = 0, 1
    if zeilen:
        kopf = [zelle.lower() for zelle in zeilen[0]]
        ids = [kopf.index(s) for s in _ID_SPALTEN if s in kopf]
        namen_spalten = [kopf.index(s) for s in _NAME_SPALTEN if s in kopf]
        if ids and namen_spalten:
            id_spalte, name_spalte = ids[0], namen_spalten[0]
            zeilen = zeilen[1:]
    namen: dict[str, str] = {}
    for zeile in zeilen:
        if len(zeile) > max(id_spalte, name_spalte) and zeile[id_spalte] and zeile[name_spalte]:
            namen.setdefault(zeile[id_spalte], zeile[name_spalte])
    hinweis = "" if namen else f"Haltestellenliste {pfad.name}: keine Zeile mit HaltID und Name"
    log.info("Haltestellenliste %s: %d Namen", pfad, len(namen))
    return Haltestellenliste(namen, pfad, hinweis)


_zwischenspeicher: dict[tuple[str, int, int], Haltestellenliste] = {}


def lade_liste(umgebung: Mapping[str, str] | None = None) -> Haltestellenliste | None:
    """Liste aus der eingestellten Datei (neu gelesen, wenn sie sich ändert); None ohne Datei."""
    pfad = listendatei(umgebung)
    try:
        stand = pfad.stat()
    except OSError:
        return None
    schluessel = (str(pfad), stand.st_mtime_ns, stand.st_size)
    if schluessel not in _zwischenspeicher:
        _zwischenspeicher.clear()
        _zwischenspeicher[schluessel] = lies_liste(pfad)
    return _zwischenspeicher[schluessel]


def _text(element: etree._Element | None) -> str:
    return (element.text or "").strip() if element is not None else ""


def namen_aus_mitschnitt(telegramme: list[Telegramm]) -> dict[str, str]:
    """HaltID → Name, wie im Mitschnitt gesendet (erster nicht leerer Name gewinnt)."""
    namen: dict[str, str] = {}
    for telegramm in telegramme:
        if telegramm.wurzel is None:
            continue
        for halt_id in telegramm.wurzel.iter("{*}HaltID"):
            eltern = halt_id.getparent()
            name = _text(eltern.find("{*}HaltestellenName")) if eltern is not None else ""
            if _text(halt_id) and name:
                namen.setdefault(_text(halt_id), name)
        for kennung_name, lang_name in _PAARE:
            for kennung in telegramm.wurzel.iter("{*}" + kennung_name):
                eltern = kennung.getparent()
                lang = _text(eltern.find("{*}" + lang_name)) if eltern is not None else ""
                if _text(kennung) and lang:
                    namen.setdefault(_text(kennung), lang)
    return namen


def halt_ids(telegramme: list[Telegramm]) -> set[str]:
    """Alle Halte (HaltID), die im Mitschnitt vorkommen."""
    return {
        _text(h)
        for t in telegramme
        if t.wurzel is not None
        for h in t.wurzel.iter("{*}HaltID")
        if _text(h)
    }


def namen_info(halte: set[str], mitschnitt: Mapping[str, str], liste: Mapping[str, str]) -> str:
    """z. B. „45 Halte: 10 Namen aus dem Mitschnitt, 30 aus der Haltestellenliste“."""
    aus_mitschnitt = sum(h in mitschnitt for h in halte)
    aus_liste = sum(h not in mitschnitt and h in liste for h in halte)
    teile = [
        (n, wo)
        for n, wo in (
            (aus_mitschnitt, "aus dem Mitschnitt"),
            (aus_liste, "aus der Haltestellenliste"),
        )
        if n
    ]
    texte = [
        f"{n} {'Name' if n == 1 else 'Namen'} {wo}" if i == 0 else f"{n} {wo}"
        for i, (n, wo) in enumerate(teile)
    ]
    kopf = f"{len(halte)} {'Halt' if len(halte) == 1 else 'Halte'}"
    return f"{kopf}: {', '.join(texte) if texte else 'keine Namen'}"
