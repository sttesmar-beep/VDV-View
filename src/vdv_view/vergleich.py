"""Vergleich zweier Prüfungen (z. B. vor und nach einer Korrektur beim Hersteller).

Je Regel: Anzahl vorher/nachher. Je Befundmuster: Befundtext ohne Uhrzeiten, Datumsangaben und
Sekundenwerte – so findet derselbe Mangel aus zwei Mitschnitten zusammen; Kennungen bleiben.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

from vdv_view.analyse import Analyse
from vdv_view.pruefung import SCHWEREN

_ZEITEN = re.compile(
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})?"  # ISO-Zeitpunkt
    r"|\b\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})?"  # Uhrzeit
    r"|\b\d+(?:,\d+)?\s?(?:s|min)\b"  # Dauer
    r"|\b\d{2}\.\d{2}\.\d{4}\b"  # Datum
)


def muster(text: str) -> str:
    return _ZEITEN.sub("…", text)


def _zustand(vorher: int, nachher: int) -> str:
    if not vorher:
        return "neu"
    if not nachher:
        return "weg"
    return "gleich" if vorher == nachher else ("weniger" if nachher < vorher else "mehr")


@dataclass(frozen=True)
class RegelVergleich:
    regel: str
    schwere: str
    vorher: int
    nachher: int

    @property
    def zustand(self) -> str:
        return _zustand(self.vorher, self.nachher)


@dataclass(frozen=True)
class MusterVergleich:
    regel: str
    schwere: str
    muster: str
    vorher: int
    nachher: int

    @property
    def zustand(self) -> str:
        """weg, neu oder geblieben (Anzahl darf sich ändern)."""
        z = _zustand(self.vorher, self.nachher)
        return z if z in ("weg", "neu") else "geblieben"


@dataclass(frozen=True)
class Vergleich:
    vorher: Analyse
    nachher: Analyse
    regeln: list[RegelVergleich]
    muster: list[MusterVergleich]

    def anzahl(self, zustand: str) -> int:
        return sum(m.zustand == zustand for m in self.muster)


def vergleiche(vorher: Analyse, nachher: Analyse) -> Vergleich:
    def zaehle(analyse: Analyse) -> tuple[Counter[str], Counter[tuple[str, str, str]]]:
        regeln: Counter[str] = Counter(b.regel for b in analyse.befunde)
        je_muster: Counter[tuple[str, str, str]] = Counter(
            (b.regel, b.schwere, muster(b.text)) for b in analyse.befunde
        )
        return regeln, je_muster

    regeln_v, muster_v = zaehle(vorher)
    regeln_n, muster_n = zaehle(nachher)
    schwerste: dict[str, str] = {}
    for b in vorher.befunde + nachher.befunde:
        bisher = schwerste.get(b.regel)
        if bisher is None or SCHWEREN.index(b.schwere) < SCHWEREN.index(bisher):
            schwerste[b.regel] = b.schwere
    regeln = [
        RegelVergleich(r, schwerste[r], regeln_v[r], regeln_n[r])
        for r in sorted(regeln_v.keys() | regeln_n.keys(), key=lambda r: (r[0], int(r[1:] or 0)))
    ]
    reihenfolge = {"neu": 0, "weg": 1, "geblieben": 2}
    alle = [
        MusterVergleich(r, s, m, muster_v[(r, s, m)], muster_n[(r, s, m)])
        for r, s, m in muster_v.keys() | muster_n.keys()
    ]
    alle.sort(key=lambda m: (reihenfolge[m.zustand], SCHWEREN.index(m.schwere), m.regel, m.muster))
    return Vergleich(vorher, nachher, regeln, alle)
