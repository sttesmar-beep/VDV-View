"""Halte gegen die ZHV (zentrales Haltestellenverzeichnis) prüfen: H1–H3.

Die ZHV ist eine CSV-Datei (Trenner `;`, Kopfzeile mit `DHID`, `Type`, `Name`, `LastOperationDate`;
S = Haltestelle, A = Bereich, Q = Steig). Sie liegt außerhalb des Repositorys: `VDV_VIEW_ZHV` oder
`%LOCALAPPDATA%\\VDV-View\\zhv.csv`. Die Datei ist groß (≈ 1 Mio. Zeilen); gelesen werden nur die
Zeilen der Haltestellen, die im Mitschnitt vorkommen. Kapitel siehe docs/pruefregeln.md.
"""

from __future__ import annotations

import csv
import logging
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from vdv_view.fahrten import Fahrt, zeilenbereich
from vdv_view.pruefung import HINWEIS, WARNUNG, Befund

log = logging.getLogger(__name__)

UMGEBUNG_ZHV = "VDV_VIEW_ZHV"
_DHID = re.compile(r"^[a-z]{2}:\d+:[^:]+")  # de:06533:17518[:2:2]
_STAND = re.compile(r"(\d{4}-\d\d-\d\d)")
OHNE_DATUM = date(1999, 12, 31)  # Platzhalter der ZHV für „kein Betriebsende bekannt“
ERSATZ = "(Ersatz)"
STEIGE_MAX = 5


@dataclass(frozen=True)
class ZhvEintrag:
    dhid: str
    typ: str  # S, A, Q
    name: str
    betrieb_bis: date | None


@dataclass
class Zhv:
    quelle: Path
    eintraege: dict[str, ZhvEintrag] = field(default_factory=dict)
    stand: str = ""  # Datum aus dem Dateinamen
    fehler: str = ""  # Grund, wenn nicht geprüft werden kann


def zhv_datei(umgebung: Mapping[str, str] | None = None) -> Path:
    werte = dict(os.environ) if umgebung is None else umgebung
    if werte.get(UMGEBUNG_ZHV):
        return Path(werte[UMGEBUNG_ZHV])
    basis = werte.get("LOCALAPPDATA") or str(Path.home() / ".config")
    return Path(basis) / "VDV-View" / "zhv.csv"


def ist_dhid(halt_id: str) -> bool:
    return bool(_DHID.match(halt_id))


def haltestelle(dhid: str) -> str:
    """de:06533:17518:2:2 → de:06533:17518"""
    return ":".join(dhid.split(":")[:3])


def _bereich(dhid: str) -> str:
    return ":".join(dhid.split(":")[:4])


def _datum(text: str) -> date | None:
    try:
        return date.fromisoformat(text.strip()[:10])
    except ValueError:
        return None


def lies_zhv(pfad: Path, halte: set[str]) -> Zhv:
    """Zeilen der ZHV zu den Haltestellen dieser Halte (alle Ebenen S/A/Q)."""
    stand = _STAND.search(pfad.name)
    zhv = Zhv(pfad, stand=stand.group(1) if stand else "")
    gesucht = {haltestelle(h) for h in halte if ist_dhid(h)}
    for zeichensatz in ("utf-8-sig", "cp1252"):
        try:
            treffer = _treffer(pfad, zeichensatz, gesucht)
            break
        except UnicodeDecodeError:
            continue  # zweiter Versuch als Windows-1252
        except OSError as fehler:
            zhv.fehler = f"ZHV nicht lesbar: {fehler.strerror or fehler}"
            return zhv
    else:  # pragma: no cover – cp1252 mit errors="replace" scheitert nicht
        treffer = None
    if treffer is None:
        zhv.fehler = f"ZHV {pfad.name}: Spalten DHID, Type, Name fehlen – nicht geprüft"
        return zhv
    spalte, zeilen = treffer
    i_dhid, i_typ, i_name = spalte["DHID"], spalte["Type"], spalte["Name"]
    i_bis = spalte.get("LastOperationDate")
    for werte in csv.reader(zeilen, delimiter=";"):
        if len(werte) <= max(i_dhid, i_typ, i_name):
            continue
        bis = _datum(werte[i_bis]) if i_bis is not None and len(werte) > i_bis else None
        eintrag = ZhvEintrag(werte[i_dhid], werte[i_typ], werte[i_name], bis)
        zhv.eintraege[eintrag.dhid] = eintrag
    log.info("ZHV %s: %d Zeilen für %d Haltestellen", pfad, len(zhv.eintraege), len(gesucht))
    return zhv


def _treffer(
    pfad: Path, zeichensatz: str, gesucht: set[str]
) -> tuple[dict[str, int], list[str]] | None:
    """(Spalten, Zeilen der gesuchten Haltestellen) – zeilenweise, ohne die Datei ganz zu laden.

    None, wenn die Kopfzeile DHID, Type und Name nicht enthält.
    """
    fehler = "strict" if zeichensatz != "cp1252" else "replace"
    with pfad.open(encoding=zeichensatz, errors=fehler, newline="") as datei:
        kopf = next(csv.reader([datei.readline()], delimiter=";"), [])
        spalte = {name.strip(): i for i, name in enumerate(kopf)}
        if not {"DHID", "Type", "Name"} <= spalte.keys():
            return None
        i_dhid = spalte["DHID"]
        # schneller Vorfilter: DHID ohne csv-Modul aus der Zeile holen, nur Treffer genau lesen
        zeilen = [
            zeile
            for zeile in datei
            if len(teile := zeile.split(";", i_dhid + 1)) > i_dhid
            and haltestelle(teile[i_dhid].strip('"')) in gesucht
        ]
    return spalte, zeilen


_zwischenspeicher: dict[tuple[str, int, int, frozenset[str]], Zhv] = {}


def lade_zhv(pfad: Path, halte: set[str]) -> Zhv:
    """Wie lies_zhv, für dieselbe Datei und dieselben Haltestellen zwischengespeichert."""
    try:
        stand = pfad.stat()
    except OSError:
        return lies_zhv(pfad, halte)
    schluessel = (
        str(pfad),
        stand.st_mtime_ns,
        stand.st_size,
        frozenset(haltestelle(h) for h in halte if ist_dhid(h)),
    )
    if schluessel not in _zwischenspeicher:
        _zwischenspeicher.clear()
        _zwischenspeicher[schluessel] = lies_zhv(pfad, halte)
    return _zwischenspeicher[schluessel]


@dataclass(frozen=True)
class Bewertung:
    """Ergebnis je DHID: höchstens ein Befund je Regel."""

    regel: str
    schwere: str
    text: str


def _name(zhv: Zhv, dhid: str) -> str:
    eintrag = zhv.eintraege.get(haltestelle(dhid))
    return eintrag.name if eintrag else ""


def _mit_name(dhid: str, name: str) -> str:
    return f"{dhid} ({name})" if name else dhid


def bewerte(zhv: Zhv, dhid: str, betriebstag: str, namen: Mapping[str, str]) -> list[Bewertung]:
    """H1 nicht in der ZHV, H2 außer Betrieb, H3 Ersatzhalt – für eine DHID an einem Tag."""
    ergebnis: list[Bewertung] = []
    station = haltestelle(dhid)
    if dhid not in zhv.eintraege:
        wer = _mit_name(dhid, namen.get(dhid, ""))
        if station in zhv.eintraege:
            steige = sorted(
                k for k, e in zhv.eintraege.items() if e.typ == "Q" and haltestelle(k) == station
            )
            liste = ", ".join(steige[:STEIGE_MAX]) + (" …" if len(steige) > STEIGE_MAX else "")
            text = (
                f"Halt {wer} nicht in der ZHV – Haltestelle "
                f"{_mit_name(station, _name(zhv, dhid))} bekannt, Steige dort: {liste or 'keine'}"
            )
        else:
            text = f"Halt {wer} nicht in der ZHV – auch die Haltestelle {station} fehlt"
        ergebnis.append(Bewertung("H1", WARNUNG, text))
        if station not in zhv.eintraege:
            return ergebnis
    kette = [e for k in (dhid, _bereich(dhid), station) if (e := zhv.eintraege.get(k))]
    bis = next((e.betrieb_bis for e in kette if e.betrieb_bis), None)
    tag = _datum(betriebstag)
    if bis and bis != OHNE_DATUM and tag and bis < tag:
        text = (
            f"Halt {_mit_name(dhid, _name(zhv, dhid))} laut ZHV nur bis {bis:%d.%m.%Y} in Betrieb"
        )
        ergebnis.append(Bewertung("H2", HINWEIS, text))
    if any(ERSATZ in e.name for e in kette):
        text = (
            f"Ersatzhalt {_mit_name(dhid, _name(zhv, dhid))} – Umleitung oder Baustelle; "
            "nachgelagerte Systeme (z. B. Fahrplanauskunft) kennen diese Fahrtführung oft nicht"
        )
        ergebnis.append(Bewertung("H3", HINWEIS, text))
    return ergebnis


def pruefe_zhv(fahrten: list[Fahrt], zhv: Zhv | None, namen: Mapping[str, str]) -> list[Befund]:
    """H1–H3 je Fahrt und Halt einmal, am ersten IstHalt mit dieser DHID."""
    if zhv is None or zhv.fehler:
        return []
    befunde: list[Befund] = []
    for fahrt in fahrten:
        erledigt: set[str] = set()
        for nummer, ist_fahrt in fahrt.ist_fahrten:
            for halt in ist_fahrt.iterfind("{*}IstHalt"):
                dhid = (halt.findtext("{*}HaltID") or "").strip()
                if not ist_dhid(dhid) or dhid in erledigt:
                    continue
                erledigt.add(dhid)
                for b in bewerte(zhv, dhid, fahrt.betriebstag, namen):
                    befunde.append(
                        Befund(
                            b.regel,
                            b.schwere,
                            b.text,
                            nummer,
                            zeilenbereich(halt)[0],
                            objekt_typ="Halt",
                            objekt=dhid,
                        )
                    )
    return befunde


def zhv_info(zhv: Zhv | None, halte: set[str], befunde: list[Befund]) -> str:
    """„ZHV (Stand …): 6 DHIDs geprüft – 2 nicht in der ZHV, 1 außer Betrieb, 1 Ersatzhalt“."""
    if zhv is None:
        return ""
    if zhv.fehler:
        return zhv.fehler
    dhids = {h for h in halte if ist_dhid(h)}
    kopf = f"ZHV (Stand {zhv.stand})" if zhv.stand else f"ZHV {zhv.quelle.name}"
    if not dhids:
        return f"{kopf}: keine DHIDs im Mitschnitt (HaltIDs in anderem Format) – nicht geprüft"
    je_regel = {r: {b.objekt for b in befunde if b.regel == r} for r in ("H1", "H2", "H3")}
    teile = [
        f"{len(je_regel['H1'])} nicht in der ZHV",
        f"{len(je_regel['H2'])} außer Betrieb",
        f"{len(je_regel['H3'])} Ersatzhalt{'e' if len(je_regel['H3']) != 1 else ''}",
    ]
    return f"{kopf}: {len(dhids)} DHIDs geprüft – {', '.join(teile)}"
