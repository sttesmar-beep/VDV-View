"""Eine Analyse: Eingaben einlesen, Version bestimmen, prüfen, Fahrten sammeln.

Ergebnisse liegen nur im Arbeitsspeicher (Ablage mit begrenzter Größe), nichts wird gespeichert.
"""

from __future__ import annotations

import logging
import secrets
import threading
import time
from collections import Counter, OrderedDict
from dataclasses import dataclass, field
from datetime import datetime

from vdv_view.einlesen import Eingabe, EinleseFehler, Telegramm, lies_eingabe, nummeriere
from vdv_view.fahrten import Fahrt, ordne_befunde, sammle_fahrten
from vdv_view.perlenschnur import ZUSTAENDE, zaehle_zustaende
from vdv_view.pruefung import (
    SCHWEREN,
    Befund,
    BefundGruppe,
    gruppiere,
    pruefe_fachregeln,
    pruefe_lesbarkeit,
    pruefe_plausibilitaet,
    pruefe_schema,
    pruefe_vermerke,
)
from vdv_view.schemas import SchemaVerzeichnis, VersionsErgebnis, erkenne_version

log = logging.getLogger(__name__)


@dataclass
class Analyse:
    """Ergebnis einer Prüfung."""

    kennung: str
    rohdaten: list[tuple[str, bytes]] = field(repr=False)
    eingaben: list[Eingabe]
    telegramme: list[Telegramm]
    version: VersionsErgebnis
    befunde: list[Befund]
    fahrten: list[Fahrt]
    dauer_sekunden: float
    hinweise: list[str] = field(default_factory=list)

    @property
    def gruppen(self) -> list[BefundGruppe]:
        return gruppiere(self.befunde)

    @property
    def zaehler_schwere(self) -> dict[str, int]:
        zaehler = Counter(b.schwere for b in self.befunde)
        return {s: zaehler.get(s, 0) for s in SCHWEREN}

    @property
    def arten(self) -> list[tuple[str, str, int]]:
        """(Dienst, Art, Anzahl), sortiert."""
        zaehler = Counter((t.dienst or "–", t.art) for t in self.telegramme)
        return sorted(((d, a, n) for (d, a), n in zaehler.items()), key=lambda x: (x[0], x[1]))

    @property
    def zeitraum(self) -> tuple[datetime, datetime] | None:
        zeiten = [t.zeit for t in self.telegramme if t.zeit is not None]
        return (min(zeiten), max(zeiten)) if zeiten else None

    @property
    def gueltige_telegramme(self) -> int:
        mit_fehler = {b.telegramm for b in self.befunde if b.regel in ("A1", "A2")}
        return len(self.telegramme) - len(mit_fehler)

    def fahrt(self, index: int) -> Fahrt | None:
        """Fahrt nach Position in der (sortierten) Fahrtenliste, ab 1."""
        if 1 <= index <= len(self.fahrten):
            return self.fahrten[index - 1]
        return None

    def telegramm(self, nummer: int) -> Telegramm | None:
        if 1 <= nummer <= len(self.telegramme):
            return self.telegramme[nummer - 1]
        return None


def analysiere(
    rohdaten: list[tuple[str, bytes]], verzeichnis: SchemaVerzeichnis, version: str = ""
) -> Analyse:
    """Führt alle Schritte aus. Wirft EinleseFehler, wenn nichts lesbar ist."""
    beginn = time.perf_counter()
    eingaben: list[Eingabe] = []
    hinweise: list[str] = []
    for name, daten in rohdaten:
        try:
            eingaben.append(lies_eingabe(name, daten))
        except EinleseFehler as fehler:
            hinweise.append(str(fehler))
    if not eingaben:
        raise EinleseFehler("; ".join(hinweise) or "Keine Eingabe.")
    telegramme = nummeriere(eingaben)
    for eingabe in eingaben:
        hinweise += [f"{eingabe.name}: {h}" for h in eingabe.hinweise]
    ergebnis = erkenne_version(telegramme, verzeichnis, version)
    if not verzeichnis.vorhanden:
        hinweise.append(
            "Keine XSD-Schemas geladen – Schemaprüfung übersprungen. "
            "Einmalig ausführen: uv run python -m vdv_view.quellen"
        )
    elif ergebnis.version and verzeichnis.schema(ergebnis.version) is None:
        hinweise.append(
            f"Schema {ergebnis.version} ist nicht geladen oder mit lxml nicht ladbar – "
            "Schemaprüfung übersprungen."
        )
    a1 = pruefe_lesbarkeit(telegramme)
    a2 = pruefe_schema(telegramme, verzeichnis, ergebnis.version)
    befunde = a1 + a2 + pruefe_vermerke(telegramme, a2) + pruefe_fachregeln(telegramme)
    befunde += pruefe_plausibilitaet(telegramme)
    fahrten = sammle_fahrten(telegramme)
    ordne_befunde(fahrten, befunde)
    zaehle_zustaende(fahrten, telegramme)
    dauer = time.perf_counter() - beginn
    analyse = Analyse(
        kennung=secrets.token_urlsafe(8),
        rohdaten=rohdaten,
        eingaben=eingaben,
        telegramme=telegramme,
        version=ergebnis,
        befunde=befunde,
        fahrten=fahrten,
        dauer_sekunden=dauer,
        hinweise=hinweise,
    )
    log.info(
        "Analyse %s: %d Telegramme, Version %s, %d Befunde, %d Fahrten in %.1f s",
        analyse.kennung,
        len(telegramme),
        ergebnis.version or "–",
        len(befunde),
        len(analyse.fahrten),
        dauer,
    )
    return analyse


def zusammenfassung(analyse: Analyse) -> str:
    """Kurzer, deterministischer Text (für Snapshots und Gegenrechnung)."""
    eingaben = ", ".join(f"{e.name} ({e.format}, {e.zeichensatz})" for e in analyse.eingaben)
    zeilen = [
        f"Eingaben: {eingaben}",
        f"Telegramme: {len(analyse.telegramme)}, gültig: {analyse.gueltige_telegramme}",
        f"Version: {analyse.version.version or '–'} ({analyse.version.grund})",
        f"Passend: {', '.join(analyse.version.passend) or '–'}",
    ]
    if analyse.version.besser:
        zeilen.append(f"Versionswarnung: besser passt {analyse.version.besser}")
    zeilen += [f"Art: {d} {a} {n}" for d, a, n in analyse.arten]
    zeilen += [f"Befunde {s}: {n}" for s, n in analyse.zaehler_schwere.items()]
    zeilen += [f"Gruppe: {g.schwere} {g.regel} {g.anzahl}× {g.text}" for g in analyse.gruppen]
    zeilen += [
        f"Fahrt: {f.linie} | {f.richtung} | {f.fahrt} | {f.betriebstag} | "
        f"{len(f.meldungen)} Meldungen | {len(f.halte)} Halte | "
        f"Befunde {'/'.join(str(n) for n in f.zaehler_schwere.values())} | "
        f"Perlen {' '.join(f'{z}={f.zustaende[z]}' for z in ZUSTAENDE if f.zustaende[z])}"
        for f in analyse.fahrten
    ]
    zeilen += [f"Hinweis: {h}" for h in analyse.hinweise]
    return "\n".join(zeilen) + "\n"


class Ablage:
    """Hält die letzten Analysen im Arbeitsspeicher (älteste fliegt raus)."""

    def __init__(self, groesse: int = 5) -> None:
        self._groesse = groesse
        self._daten: OrderedDict[str, Analyse] = OrderedDict()
        self._sperre = threading.Lock()

    def lege_ab(self, analyse: Analyse) -> None:
        with self._sperre:
            self._daten[analyse.kennung] = analyse
            while len(self._daten) > self._groesse:
                self._daten.popitem(last=False)

    def hole(self, kennung: str) -> Analyse | None:
        with self._sperre:
            return self._daten.get(kennung)
