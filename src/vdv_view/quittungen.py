"""Quittungen: bekannte Befunde als „gemeldet am …“ markieren.

Eine Quittung gilt für eine Regel und ein Befundmuster (Befundtext ohne Uhrzeiten, siehe
`vergleich.muster`), damit sie auch in späteren Mitschnitten greift; mit `GANZE_REGEL` gilt sie für
alle Befunde der Regel. Ablage außerhalb des Repositorys: `VDV_VIEW_QUITTUNGEN` oder
`%LOCALAPPDATA%\\VDV-View\\quittungen.json`. Eine unlesbare Datei gilt als leer und wird vor dem
nächsten Schreiben als `quittungen.json.kaputt-<Zeit>` beiseitegelegt, nie stillschweigend
überschrieben.
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

from vdv_view.pruefung import Befund, BefundGruppe
from vdv_view.vergleich import muster

log = logging.getLogger(__name__)

UMGEBUNG_QUITTUNGEN = "VDV_VIEW_QUITTUNGEN"
GANZE_REGEL = "*"
VERMERK_MAX = 500


def quittungsdatei(umgebung: Mapping[str, str] | None = None) -> Path:
    werte = dict(os.environ) if umgebung is None else umgebung
    if werte.get(UMGEBUNG_QUITTUNGEN):
        return Path(werte[UMGEBUNG_QUITTUNGEN])
    basis = werte.get("LOCALAPPDATA") or str(Path.home() / ".config")
    return Path(basis) / "VDV-View" / "quittungen.json"


@dataclass(frozen=True)
class Quittung:
    regel: str
    muster: str  # GANZE_REGEL oder Befundtext ohne Zeiten
    vermerk: str
    datum: str  # JJJJ-MM-TT, Tag der Quittung

    @property
    def ganze_regel(self) -> bool:
        return self.muster == GANZE_REGEL

    @property
    def datum_lesbar(self) -> str:
        jahr, monat, tag = (self.datum.split("-") + ["", ""])[:3]
        return f"{tag}.{monat}.{jahr}" if tag else self.datum


def _schluessel(text: str) -> str:
    return GANZE_REGEL if text == GANZE_REGEL else muster(text)


class Quittungen:
    """Die Quittungen einer Datei; liest beim Anlegen, schreibt bei jeder Änderung."""

    def __init__(self, pfad: Path) -> None:
        self.pfad = pfad
        self.hinweis = ""
        self._kaputt = False
        self._liste: list[Quittung] = self._lies()

    def _lies(self) -> list[Quittung]:
        if not self.pfad.exists():
            return []
        try:
            daten = json.loads(self.pfad.read_text(encoding="utf-8"))
            return [
                Quittung(str(d["regel"]), str(d["muster"]), str(d["vermerk"]), str(d["datum"]))
                for d in daten
            ]
        except (OSError, ValueError, TypeError, KeyError) as fehler:
            log.warning("Quittungsdatei %s nicht lesbar: %s", self.pfad, fehler)
            self.hinweis = (
                f"Quittungsdatei {self.pfad} nicht lesbar – wird beim Speichern gesichert."
            )
            self._kaputt = True
            return []

    def alle(self) -> list[Quittung]:
        return sorted(self._liste, key=lambda q: (q.regel, q.muster))

    def zu(self, befund: Befund, gruppe: str = "") -> Quittung | None:
        """Passende Quittung: für genau diesen Befundtext, sonst für den Text seiner Gruppe (z. B.
        „Linie 363: …“, siehe pruefung.gruppentext), sonst für die ganze Regel."""
        passend = [q for q in self._liste if q.regel == befund.regel]
        for text in (befund.text, gruppe):
            schluessel = muster(text) if text else None
            for q in passend:
                if q.muster == schluessel:
                    return q
        return next((q for q in passend if q.ganze_regel), None)

    def zu_gruppe(self, gruppe: BefundGruppe) -> Quittung | None:
        """Quittung einer Befundgruppe: für ihren Text, für die ganze Regel oder – bei Gruppen je
        Linie – wenn jeder einzelne Befund quittiert ist (dann die erste dieser Quittungen)."""
        passend = [q for q in self._liste if q.regel == gruppe.regel]
        schluessel = muster(gruppe.text)
        for q in passend:
            if q.muster == schluessel:
                return q
        einzeln = [self.zu(b) for b in gruppe.befunde]
        if all(einzeln):
            return einzeln[0]
        return next((q for q in passend if q.ganze_regel), None)

    def quittiere(self, regel: str, text: str, vermerk: str) -> Quittung:
        schluessel = _schluessel(text)
        heute = datetime.now(UTC).astimezone().date().isoformat()
        neu = Quittung(regel, schluessel, vermerk.strip(), heute)
        self._liste = [q for q in self._liste if (q.regel, q.muster) != (regel, schluessel)]
        self._liste.append(neu)
        self._schreibe()
        return neu

    def hebe_auf(self, regel: str, text: str) -> None:
        schluessel = _schluessel(text)
        self._liste = [q for q in self._liste if (q.regel, q.muster) != (regel, schluessel)]
        self._schreibe()

    def _schreibe(self) -> None:
        self.pfad.parent.mkdir(parents=True, exist_ok=True)
        if self._kaputt and self.pfad.exists():
            stempel = datetime.now(UTC).astimezone().strftime("%Y%m%d-%H%M%S")
            self.pfad.replace(self.pfad.with_name(f"{self.pfad.name}.kaputt-{stempel}"))
            self._kaputt = False
        zwischen = self.pfad.with_name(self.pfad.name + ".neu")
        inhalt = json.dumps([asdict(q) for q in self.alle()], ensure_ascii=False, indent=1)
        zwischen.write_text(inhalt + "\n", encoding="utf-8")
        zwischen.replace(self.pfad)
