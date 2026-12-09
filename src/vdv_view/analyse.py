"""Eine Analyse: Eingaben einlesen, Version bestimmen, prüfen, Fahrten sammeln.

Ergebnisse liegen nur im Arbeitsspeicher (Ablage mit begrenzter Größe), nichts wird gespeichert.
"""

from __future__ import annotations

import logging
import re
import secrets
import threading
import time
from collections import Counter, OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import cached_property
from pathlib import Path

from vdv_view.dfi import (
    Anzeiger,
    DfiAbfahrt,
    anzeiger_uebersicht,
    pruefe_dfi,
    pruefe_ursache_doppelt,
    sammle_abfahrten,
)
from vdv_view.einlesen import (
    Eingabe,
    EinleseFehler,
    Telegramm,
    Werkzeugereignis,
    lies_eingabe,
    markiere_doppel,
    nummeriere,
)
from vdv_view.fahrten import Fahrt, ordne_befunde, sammle_fahrten
from vdv_view.fahrtregeln import pruefe_fahrtregeln
from vdv_view.haltestellen import halt_ids, namen_aus_mitschnitt, namen_info
from vdv_view.kommunikation import (
    Kommunikation,
    kommunikation,
    neustarts,
    ortszeit,
    pruefe_kommunikation,
)
from vdv_view.perlenschnur import ZUSTAENDE, zaehle_zustaende
from vdv_view.pruefung import (
    SCHWEREN,
    Befund,
    BefundGruppe,
    gruppiere,
    kennzeichne_versionsbefunde,
    pruefe_doppel,
    pruefe_fachregeln,
    pruefe_lesbarkeit,
    pruefe_plausibilitaet,
    pruefe_schema,
    pruefe_vermerke,
    vermutete_version,
)
from vdv_view.regelkatalog import katalog
from vdv_view.rtaenderungen import (
    AUSFALL,
    UMLEITUNG,
    AenderungsAbgleich,
    RtAenderungen,
    gleiche_aenderungen_ab,
)
from vdv_view.rtprobleme import ProblemAbgleich, ProblemEintrag, RtProbleme, gleiche_probleme_ab
from vdv_view.rtstatistik import RtAbgleich, RtStatistik, RtTreffer, gleiche_ab
from vdv_view.schemas import SchemaVerzeichnis, VersionsErgebnis, erkenne_version
from vdv_view.sollfahrten import SollFahrt, pruefe_soll_ist, sammle_sollfahrten
from vdv_view.werkzeug import (
    WerkzeugGruppe,
    bewerte_stoerungen,
    fasse_zusammen,
    pruefe_werkzeug,
    sortiere,
)
from vdv_view.zeitleiste import Ereignis, Zeitleiste, baue_zeitleiste
from vdv_view.zhv import haltestelle, lade_zhv, pruefe_zhv, zhv_info

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class RegelBlock:
    """Alle Befundgruppen einer Regel – eine aufklappbare Zeile der Befundliste."""

    regel: str
    schwere: str  # schwerste Schwere der Regel
    titel: str  # Kurzbeschreibung aus dem Regelkatalog, sonst leer
    name: str  # sprechender Name aus dem Regelkatalog, sonst leer
    gruppen: tuple[tuple[int, BefundGruppe], ...]  # (Nummer in Analyse.gruppen, Gruppe)

    @property
    def anzahl(self) -> int:
        return sum(g.anzahl for _, g in self.gruppen)


@dataclass(frozen=True)
class LinienQuote:
    """Echtzeit je Linie: wie viele Halte haben eine Ist-Zeit oder Prognose."""

    linie: str
    fahrten: int
    ohne_echtzeit: int  # Fahrten, bei denen kein Halt eine Prognose oder Ist-Zeit hat
    real: int
    prognose: int
    soll: int

    @property
    def halte(self) -> int:
        return self.real + self.prognose + self.soll

    @property
    def quote(self) -> float:
        """Anteil der Halte mit Echtzeit (Real oder Prognose), 0 bis 1."""
        return (self.real + self.prognose) / self.halte if self.halte else 0.0


def _natuerlich(text: str) -> tuple[tuple[int, int | str], ...]:
    """Sortierschlüssel, bei dem Zahlen als Zahlen zählen (Linie 2 vor Linie 10)."""
    teile = re.split(r"(\d+)", text.casefold())
    return tuple((0, int(t)) if t.isdigit() else (1, t) for t in teile if t)


def linien_quoten(fahrten: list[Fahrt]) -> list[LinienQuote]:
    """Echtzeit-Quote je Linie, nach Linie sortiert (Zahlen als Zahlen)."""
    je_linie: dict[str, list[Fahrt]] = {}
    for fahrt in fahrten:
        je_linie.setdefault(fahrt.linie or "–", []).append(fahrt)
    return [
        LinienQuote(
            linie=linie,
            fahrten=len(liste),
            ohne_echtzeit=sum(not f.hat_echtzeit for f in liste),
            real=sum(f.echtzeit.get("real", 0) for f in liste),
            prognose=sum(f.echtzeit.get("prognose", 0) for f in liste),
            soll=sum(f.echtzeit.get("soll", 0) for f in liste),
        )
        for linie, liste in sorted(je_linie.items(), key=lambda e: (_natuerlich(e[0]), e[0]))
    ]


@dataclass
class ObjektProblem:
    """Ein Halt bzw. eine Linie mit allen Befunden einer Regel (Zeile von „Probleme je Objekt“)."""

    quelle: str  # Lieferant laut Mitschnitt
    regel: str
    schwere: str
    typ: str  # Halt, Linie
    objekt: str
    name: str
    befunde: list[Befund]
    fahrt_seiten: list[tuple[Fahrt, int]]  # (Fahrt, Fahrtseite), nach Seite sortiert
    erste: datetime | None
    letzte: datetime | None

    @property
    def anzahl(self) -> int:
        return len(self.befunde)

    @property
    def fahrten(self) -> int:
        return len(self.fahrt_seiten)

    @property
    def texte(self) -> list[str]:
        """Verschiedene Befundtexte, höchstens 5 (meist ist es einer)."""
        return list(dict.fromkeys(b.text for b in self.befunde))[:5]

    @property
    def linien(self) -> tuple[str, ...]:
        return tuple(sorted({f.linie for f, _ in self.fahrt_seiten if f.linie}, key=_natuerlich))


RMV_REGELN = ("R1", "R2", "R3", "R4", "R5", "R6")


@dataclass(frozen=True)
class RmvFahrt:
    """Was die RMV-Seiten über eine Fahrt des Mitschnitts sagen (Zeile von „RMV je Fahrt“)."""

    fahrt: Fahrt
    seite: int  # Nummer der Fahrtseite
    treffer: RtTreffer | None  # Verspätungsseite
    problem: ProblemEintrag | None  # „Nicht gefundene Fahrten“
    arten: tuple[str, ...]  # „Ausfälle/Zusatzfahrten“: Ausfall, Umleitung, …
    befunde: tuple[Befund, ...]  # R1–R6

    @property
    def marken(self) -> tuple[str, ...]:
        """Filterwerte: auffaellig (R1–R6), nicht-zugeordnet, ausfall-umleitung."""
        marken = []
        if self.befunde:
            marken.append("auffaellig")
        if (self.problem and not self.problem.problem.gematcht) or any(
            b.regel == "R2" for b in self.befunde
        ):
            marken.append("nicht-zugeordnet")
        if {AUSFALL, UMLEITUNG} & set(self.arten):
            marken.append("ausfall-umleitung")
        return tuple(marken)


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
    abfahrten: list[DfiAbfahrt] = field(default_factory=list, repr=False)  # DFI
    # Haltestellennamen (HaltID → Name) aus Mitschnitt und Haltestellenliste, dazu die Herkunft
    namen: dict[str, str] = field(default_factory=dict, repr=False)
    namen_info: str = ""
    # REF-AUS: Soll-Fahrten nach Schlüssel (Fahrt|Betriebstag), wie Fahrt.schluessel
    sollfahrten: dict[str, SollFahrt] = field(default_factory=dict, repr=False)
    # ZHV: Ergebnis in einem Satz und Haltestellennamen der ZHV (DHID → Name) für die Objekttabelle
    zhv_info: str = ""
    zhv_namen: dict[str, str] = field(default_factory=dict, repr=False)
    # RMV-Echtzeitstatistik: Abgleich (R1, R2), Fehler beim letzten Abruf, gewählte Version
    rt: RtAbgleich | None = field(default=None, repr=False)
    rt_probleme: ProblemAbgleich | None = field(default=None, repr=False)  # R3, R4
    rt_aenderungen: AenderungsAbgleich | None = field(default=None, repr=False)  # R5, R6
    rt_fehler: str = ""
    vorgabe: str = ""

    @cached_property
    def werkzeug(self) -> list[Werkzeugereignis]:
        """Ereignisse des Überwachungswerkzeugs ohne XML, zeitlich sortiert (ohne Zeit zuletzt)."""
        return sortiere([w for e in self.eingaben for w in e.werkzeug])

    @cached_property
    def werkzeug_gruppen(self) -> list[WerkzeugGruppe]:
        """Abo-Störungen, Zuordnungsfehler je Linie, Inhaltsfehler – zusammengefasst."""
        return fasse_zusammen(self.werkzeug, self.fahrten, self.namen, self.telegramme)

    @cached_property
    def fahrt_je_befund(self) -> dict[int, Fahrt]:
        """Fahrt je Befund (über `id`), soweit der Befund in einer IstFahrt liegt."""
        return {id(b): f for f in self.fahrten for b in f.befunde}

    @cached_property
    def fahrt_seite(self) -> dict[int, tuple[Fahrt, int]]:
        """(Fahrt, Nummer der Fahrtseite) je Befund (über `id`)."""
        nummer = {id(f): i for i, f in enumerate(self.fahrten, start=1)}
        return {schluessel: (f, nummer[id(f)]) for schluessel, f in self.fahrt_je_befund.items()}

    @cached_property
    def regel_bloecke(self) -> list[RegelBlock]:
        """Befundgruppen je Regel; schwerste Regeln zuerst, dann nach Regelnummer."""
        je_regel: dict[str, list[tuple[int, BefundGruppe]]] = {}
        for nummer, gruppe in enumerate(self.gruppen):
            je_regel.setdefault(gruppe.regel, []).append((nummer, gruppe))
        regeln = katalog()
        bloecke = [
            RegelBlock(
                regel,
                min((g.schwere for _, g in liste), key=SCHWEREN.index),
                regeln[regel].text if regel in regeln else "",
                regeln[regel].name if regel in regeln else "",
                tuple(liste),
            )
            for regel, liste in je_regel.items()
        ]
        bloecke.sort(key=lambda b: (SCHWEREN.index(b.schwere), _natuerlich(b.regel)))
        return bloecke

    @cached_property
    def gruppen(self) -> list[BefundGruppe]:
        linien = {schluessel: f.linie for schluessel, f in self.fahrt_je_befund.items()}
        return gruppiere(self.befunde, linien)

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

    @cached_property
    def geprueft(self) -> list[Telegramm]:
        """Telegramme ohne doppelt protokollierte (A4) – Grundlage aller Prüfungen und Zählungen."""
        return [t for t in self.telegramme if not t.doppel_von]

    @property
    def gueltige_telegramme(self) -> int:
        """Schemagültige unter den geprüften Telegrammen."""
        mit_fehler = {b.telegramm for b in self.befunde if b.regel in ("A1", "A2")}
        return len(self.geprueft) - len(mit_fehler)

    @property
    def linien(self) -> list[LinienQuote]:
        return linien_quoten(self.fahrten)

    @property
    def gesamt_quote(self) -> LinienQuote:
        """Echtzeit über alle Fahrten (dieselbe Berechnung wie je Linie)."""
        quoten = self.linien
        return LinienQuote(
            "alle",
            sum(q.fahrten for q in quoten),
            sum(q.ohne_echtzeit for q in quoten),
            sum(q.real for q in quoten),
            sum(q.prognose for q in quoten),
            sum(q.soll for q in quoten),
        )

    @cached_property
    def kommunikation(self) -> Kommunikation:
        """Abo-Ablauf je Dienst und Art (dieselbe Paarung wie D1)."""
        return kommunikation(self.geprueft)

    @cached_property
    def zeitleiste(self) -> Zeitleiste | None:
        """Telegramme je Dienst, Befunde und Neustarts über die Zeit (nur mit Empfangszeiten)."""
        zeit = {t.nummer: t.zeit for t in self.telegramme}
        ereignisse = [Ereignis(t.zeit, t.dienst or "–", t.nummer) for t in self.geprueft if t.zeit]
        befunde = [(z, b) for b in self.befunde if (z := zeit.get(b.telegramm)) is not None]
        starts = [
            (n.zeit, f"Neustart {n.dienst} um {ortszeit(n.zeit)}") for n in neustarts(self.geprueft)
        ]
        starts += [
            (z, s.text)
            for s in bewerte_stoerungen(self.werkzeug, self.telegramme)
            if s.fehler and (z := s.ereignisse[0].zeit)
        ]
        werkzeug = [(w.zeit, w.art, w.fehler) for w in self.werkzeug if w.zeit]
        return baue_zeitleiste(ereignisse, befunde, starts, werkzeug=werkzeug)

    @cached_property
    def regeln(self) -> list[tuple[str, str, int]]:
        """(Regel, schwerste Schwere, Anzahl) je Regel mit Befunden – für die Berichtsauswahl."""
        je_regel: dict[str, list[Befund]] = {}
        for befund in self.befunde:
            je_regel.setdefault(befund.regel, []).append(befund)
        return [
            (regel, min((b.schwere for b in liste), key=SCHWEREN.index), len(liste))
            for regel, liste in sorted(je_regel.items(), key=lambda e: _natuerlich(e[0]))
        ]

    @cached_property
    def anzeiger(self) -> list[Anzeiger]:
        """DFI-Übersicht je Anzeiger (auch abonnierte ohne Abfahrten)."""
        return anzeiger_uebersicht(self.abfahrten, self.geprueft, self.befunde, self.namen)

    def fahrt(self, index: int) -> Fahrt | None:
        """Fahrt nach Position in der (sortierten) Fahrtenliste, ab 1."""
        if 1 <= index <= len(self.fahrten):
            return self.fahrten[index - 1]
        return None

    @cached_property
    def objekt_probleme(self) -> list[ObjektProblem]:
        """Befunde zu Halten und Linien je Quelle, Regel und Objekt (wie ein Problemregister)."""
        je_objekt: dict[tuple[str, str, str, str, str], list[Befund]] = {}
        for befund in self.befunde:
            if not befund.objekt:
                continue
            telegramm = self.telegramm(befund.telegramm)
            quelle = telegramm.system if telegramm else ""
            schluessel = (quelle, befund.regel, befund.schwere, befund.objekt_typ, befund.objekt)
            je_objekt.setdefault(schluessel, []).append(befund)
        ergebnis = []
        for (quelle, regel, schwere, typ, objekt), befunde in je_objekt.items():
            seiten: dict[int, tuple[Fahrt, int]] = {}
            for befund in befunde:
                if (eintrag := self.fahrt_seite.get(id(befund))) is not None:
                    seiten.setdefault(eintrag[1], eintrag)
            zeiten = [t.zeit for b in befunde if (t := self.telegramm(b.telegramm)) and t.zeit]
            ergebnis.append(
                ObjektProblem(
                    quelle=quelle,
                    regel=regel,
                    schwere=schwere,
                    typ=typ,
                    objekt=objekt,
                    name=self.namen.get(objekt) or self.zhv_namen.get(objekt, ""),
                    befunde=befunde,
                    fahrt_seiten=[seiten[n] for n in sorted(seiten)],
                    erste=min(zeiten, default=None),
                    letzte=max(zeiten, default=None),
                )
            )
        ergebnis.sort(
            key=lambda z: (SCHWEREN.index(z.schwere), -z.fahrten, -z.anzahl, z.regel, z.objekt)
        )
        return ergebnis

    @cached_property
    def rmv_fahrten(self) -> list[RmvFahrt]:
        """Fahrten, zu denen eine RMV-Seite etwas sagt, in der Reihenfolge der Fahrtenliste."""
        if not (self.rt or self.rt_probleme or self.rt_aenderungen):
            return []
        probleme = {
            e.fahrt.schluessel: e
            for e in (self.rt_probleme.eintraege if self.rt_probleme else [])
            if e.fahrt is not None
        }
        zeilen = []
        for seite, fahrt in enumerate(self.fahrten, start=1):
            treffer = self.rt.je_fahrt.get(fahrt.schluessel) if self.rt else None
            arten = (
                self.rt_aenderungen.je_fahrt.get(fahrt.schluessel, ())
                if self.rt_aenderungen
                else ()
            )
            befunde = tuple(b for b in fahrt.befunde if b.regel in RMV_REGELN)
            problem = probleme.get(fahrt.schluessel)
            if treffer or problem or arten or befunde:
                zeilen.append(RmvFahrt(fahrt, seite, treffer, problem, arten, befunde))
        return zeilen

    @cached_property
    def rmv_marken(self) -> dict[str, str]:
        """Filterwerte der Fahrtenliste je Fahrt.schluessel (mit Leerzeichen getrennt)."""
        return {z.fahrt.schluessel: " ".join(z.marken) for z in self.rmv_fahrten}

    def telegramm(self, nummer: int) -> Telegramm | None:
        if 1 <= nummer <= len(self.telegramme):
            return self.telegramme[nummer - 1]
        return None


def analysiere(
    rohdaten: list[tuple[str, bytes]],
    verzeichnis: SchemaVerzeichnis,
    version: str = "",
    liste: Mapping[str, str] | None = None,
    zhv: Path | None = None,
    rt: RtStatistik | None = None,
    rt_probleme: RtProbleme | None = None,
    rt_aenderungen: RtAenderungen | None = None,
) -> Analyse:
    """Führt alle Schritte aus. Wirft EinleseFehler, wenn nichts lesbar ist.

    `liste`: Haltestellennamen (HaltID → Name) für Halte, die im Mitschnitt keinen Namen haben.
    `zhv`: Datei des zentralen Haltestellenverzeichnisses für H1–H3 (ohne: nicht geprüft).
    `rt`: RMV-Echtzeitstatistik für R1 und R2 (ohne: nicht geprüft).
    `rt_probleme`: RMV „Nicht gefundene Fahrten“ für R3 und R4 (ohne: nicht geprüft).
    `rt_aenderungen`: RMV „Ausfälle/Zusatzfahrten“ für R5 und R6 (ohne: nicht geprüft).
    """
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
    markiere_doppel(telegramme)
    alle, telegramme = telegramme, [t for t in telegramme if not t.doppel_von]  # A4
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
    a2 = kennzeichne_versionsbefunde(a2, verzeichnis, ergebnis.version)
    ergebnis.verdacht = vermutete_version(a2)
    befunde = pruefe_doppel(alle) + a1 + a2 + pruefe_vermerke(telegramme, a2)
    befunde += pruefe_fachregeln(telegramme)
    befunde += pruefe_plausibilitaet(telegramme)
    befunde += pruefe_kommunikation(telegramme)
    aus_mitschnitt = namen_aus_mitschnitt(telegramme)
    namen = {**(liste or {}), **aus_mitschnitt}
    fahrten = sammle_fahrten(telegramme)
    zeiten = [t.zeit for t in telegramme if t.zeit is not None]
    sollfahrten = sammle_sollfahrten(telegramme)
    befunde += pruefe_fahrtregeln(
        fahrten, telegramme, max(zeiten) if zeiten else None, namen, sollfahrten
    )
    befunde += pruefe_soll_ist(
        fahrten, sollfahrten, min(zeiten) if zeiten else None, max(zeiten) if zeiten else None
    )
    halte = halt_ids(telegramme)
    zhv_daten = lade_zhv(zhv, halte) if zhv is not None else None
    h_befunde = pruefe_zhv(fahrten, zhv_daten, namen)
    befunde += h_befunde
    abfahrten = sammle_abfahrten(telegramme)
    befunde += pruefe_dfi(abfahrten, max(zeiten) if zeiten else None)
    befunde += pruefe_werkzeug(
        sortiere([w for e in eingaben for w in e.werkzeug]), telegramme, fahrten, namen, a2
    )
    befunde += pruefe_ursache_doppelt(befunde, telegramme, neustarts(telegramme))
    rt_abgleich = gleiche_ab(rt, fahrten, telegramme, namen) if rt is not None else None
    if rt_abgleich is not None:
        befunde += rt_abgleich.befunde
    p_abgleich = None
    if rt_probleme is not None:
        quellen = rt_abgleich.eigene if rt_abgleich else None
        p_abgleich = gleiche_probleme_ab(rt_probleme, fahrten, telegramme, namen, quellen)
        befunde += p_abgleich.befunde
    a_abgleich = None
    if rt_aenderungen is not None:
        quellen = rt_abgleich.eigene if rt_abgleich else None
        a_abgleich = gleiche_aenderungen_ab(rt_aenderungen, fahrten, telegramme, quellen)
        befunde += a_abgleich.befunde
    ordne_befunde(fahrten, befunde)
    zaehle_zustaende(fahrten, telegramme)
    dauer = time.perf_counter() - beginn
    analyse = Analyse(
        kennung=secrets.token_urlsafe(8),
        rohdaten=rohdaten,
        eingaben=eingaben,
        telegramme=alle,
        version=ergebnis,
        befunde=befunde,
        fahrten=fahrten,
        dauer_sekunden=dauer,
        hinweise=hinweise,
        abfahrten=abfahrten,
        namen=namen,
        namen_info=namen_info(halte, aus_mitschnitt, liste or {}),
        sollfahrten=sollfahrten,
        zhv_info=zhv_info(zhv_daten, halte, h_befunde),
        rt=rt_abgleich,
        rt_probleme=p_abgleich,
        rt_aenderungen=a_abgleich,
        vorgabe=version,
        zhv_namen={
            b.objekt: zhv_daten.eintraege[station].name
            for b in h_befunde
            if zhv_daten and (station := haltestelle(b.objekt)) in zhv_daten.eintraege
        },
    )
    log.info(
        "Analyse %s: %d Telegramme, Version %s, %d Befunde, %d Fahrten in %.1f s",
        analyse.kennung,
        len(alle),
        ergebnis.version or "–",
        len(befunde),
        len(analyse.fahrten),
        dauer,
    )
    return analyse


def _dauer(wert: timedelta | None) -> str:
    return f"{wert.total_seconds():.3f} s" if wert is not None else "–"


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
    zeilen += [
        f"Linie: {q.linie} | {q.fahrten} Fahrten, {q.ohne_echtzeit} ohne Echtzeit | "
        f"Halte real={q.real} prognose={q.prognose} soll={q.soll} | Echtzeit {q.quote:.0%}"
        for q in analyse.linien
    ]
    zeilen += [
        f"Anzeiger: {a.azb_id} | Abo {'ja' if a.abo else 'nein'} | {a.abfahrten} Abfahrten | "
        f"{a.meldungen} Meldungen | Ist={a.ist} Soll={a.soll} | "
        f"Befunde {'/'.join(str(n) for n in a.befunde.values())}"
        for a in analyse.anzeiger
    ]
    zeilen += [
        f"Kommunikation: {z.dienst} {z.art} | {z.anfragen} Anfragen, {z.antworten} Antworten, "
        f"{z.ohne_antwort} ohne Antwort | Median {_dauer(z.median)}, max {_dauer(z.maximum)}"
        for z in analyse.kommunikation.zeilen
    ]
    zeilen += [
        f"Status: {s.dienst} | {s.anfragen} Anfragen | Takt {_dauer(s.takt)} | "
        f"{s.luecken} Lücken | {len(s.neustarts)} Neustarts"
        for s in analyse.kommunikation.status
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

    def alle(self) -> list[Analyse]:
        """Alle abgelegten Analysen, neueste zuerst (für den Vergleich)."""
        with self._sperre:
            return list(reversed(self._daten.values()))
