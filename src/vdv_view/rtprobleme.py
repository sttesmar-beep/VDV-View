"""RMV „Nicht gefundene Fahrten“ (HAFAS Realtime Statistik, staType=trouble) lesen und abgleichen.

Die Seite listet die Fahrten, die die RMV nicht oder nur mit Problemen ihrem Fahrplan zuordnen
konnte: Fahrt-ID, Quelle (mit Quellnummer, wie `source_idx` im RTCockpit), aktuell zugeordnet
ja/nein, Zeitpunkt und Text des letzten Problems und die Rohzeilen, die bei der RMV ankamen. Die
Zeile, an der es scheitert, ist rot markiert (Halt, Gleis `*GL`, Gattung `*G`, Attribut `*SA` …).

- R3: Fahrt des Mitschnitts steht in der Liste (Warnung, wenn aktuell nicht zugeordnet, sonst
  Hinweis).
- R4: rot markierter Halt bzw. dessen Gleis, am passenden IstHalt der Fahrt (Objekt = HaltID, damit
  er unter „Probleme je Objekt“ neben H1–H3 steht).
- Übersicht: alle Fahrten der Quellen des Mitschnitts aus der Liste und die markierten Halte.

Abruf wie die Verspätungsseite (rtstatistik.hole_seite); Adresse über VDV_VIEW_RTPROBLEME.
"""

from __future__ import annotations

import html
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from vdv_view.einlesen import Telegramm
from vdv_view.fahrten import Fahrt
from vdv_view.perlenschnur import baue_perlenschnur
from vdv_view.pruefung import HINWEIS, WARNUNG, Befund
from vdv_view.rtstatistik import (
    _STAND,
    RtFehler,
    _anzahl,
    _ortszeit,
    _uhr,
    eigene_quellen,
    finde_halt,
    gehoert_zu,
    hole_seite,
    ordne_kennungen,
    ort_fahrt,
    quelle_aus_id,
)

UMGEBUNG_PROBLEME = "VDV_VIEW_RTPROBLEME"
PROBLEME_ADRESSE = "https://www.rmv.de/auskunft/bin/jp/help.exe/dn?L=vs_rtstat&tpl=rtstatistic_main&staType=trouble"

_ZEILE = re.compile(r'<tr class="[^"]*" id="ROW_(\d+)">(.*?)</tr>', re.S)
_DETAILS = re.compile(r'<tr class="[^"]*" id="ROW_(\d+)_details">(.*?)</tr>', re.S)
_ZELLE = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
_ROH = re.compile(r'<pre style="([^"]*)">(.*?)</pre>\s*(?:<span[^>]*>(.*?)</span>)?', re.S)
_ROT = "#ff0000"
_KENNUNG = re.compile(r"^(\d{4})-(.+)$")
_HALT = re.compile(r"^(\d{9})\b(.*)$")
_GLEIS = re.compile(r"^\*GL\s+(\d{9})\s+(\S+)")
_UHR = re.compile(r"\b(\d)(\d\d)(\d\d)\b")  # 0HHMM: Tagesversatz, Stunde, Minute
_ANZAHL = re.compile(r'Matching"?-Problem:\s*(\d+)')
_TROTZDEM = re.compile(r"trotz Problem\(en\) gematcht wurden:\s*(\d+)")


def _text(teil: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", " ", teil)).strip()


@dataclass(frozen=True)
class RohZeile:
    text: str
    markiert: bool  # rot: hier scheitert die Zuordnung
    anmerkung: str = ""


@dataclass(frozen=True)
class ProblemHalt:
    """Rot markierter Halt einer Fahrt (Halt-Zeile und/oder Gleis-Zeile)."""

    halt_nr: str  # RMV-Haltnummer, z. B. 003017518
    gleis: str  # Gleis/Steig laut *GL, leer wenn nicht genannt
    zeit: datetime | None  # Soll-Zeit an diesem Halt laut Rohzeile


@dataclass(frozen=True)
class RtProblem:
    tag: str  # MMTT der Fahrt-ID
    rest: str  # Fahrt-ID ohne „MMTT-“
    quelle: str  # Quelle bei der RMV mit Quellnummer, z. B. „DB Region Mitte (rms) 9“
    gematcht: bool  # aktuell trotzdem zugeordnet
    zeit: datetime | None  # letztes Problem
    meldung: str
    referenzdatum: str
    zeilen: tuple[RohZeile, ...]
    halte: list[ProblemHalt] = field(default_factory=list, compare=False)

    @property
    def kennung(self) -> str:
        return f"{self.tag}-{self.rest}"

    @property
    def linie(self) -> str:
        """Linie aus *L, sonst *ZC."""
        for marke in ("*L ", "*ZC "):
            for zeile in self.zeilen:
                if zeile.text.startswith(marke):
                    return zeile.text[len(marke) :].strip().strip('"')
        return ""

    @property
    def markiert(self) -> list[RohZeile]:
        return [z for z in self.zeilen if z.markiert]


@dataclass
class RtProbleme:
    adresse: str
    stand: datetime | None
    anzahl: int  # laut Kopf der Seite
    trotzdem: int  # davon trotz Problem zugeordnet
    probleme: list[RtProblem]


def _problem_halte(zeilen: tuple[RohZeile, ...], referenzdatum: str) -> list[ProblemHalt]:
    """Rote Halt- und Gleis-Zeilen je Halt zusammenführen (Reihenfolge der Fahrt)."""
    halte: dict[str, ProblemHalt] = {}
    for zeile in zeilen:
        if not zeile.markiert:
            continue
        if treffer := _GLEIS.match(zeile.text):
            nummer, gleis = treffer.groups()
            gleis = "" if gleis.startswith("#") else gleis
            alt = halte.get(nummer)
            halte[nummer] = ProblemHalt(nummer, gleis, alt.zeit if alt else None)
        elif treffer := _HALT.match(zeile.text):
            nummer = treffer.group(1)
            uhr = _UHR.search(treffer.group(2))
            zeit = None
            if uhr is not None:
                tag, stunde, minute = uhr.groups()
                zeit = _ortszeit(referenzdatum, f"{stunde}:{minute}")
                zeit = zeit + timedelta(days=int(tag)) if zeit is not None else None
            alt = halte.get(nummer)
            halte[nummer] = ProblemHalt(nummer, alt.gleis if alt else "", zeit)
    return list(halte.values())


def _problem(kopf: str, details: str) -> RtProblem | None:
    zellen = [_text(z) for z in _ZELLE.findall(kopf)]
    if len(zellen) < 7 or (kennung := _KENNUNG.match(zellen[1])) is None:
        return None
    zeilen = tuple(
        RohZeile(
            html.unescape(re.sub(r"<[^>]+>", "", roh)).rstrip(),
            _ROT in stil,
            "" if (a := _text(anmerkung or "")) in ("", "\xa0") else a,
        )
        for stil, roh, anmerkung in _ROH.findall(details)
    )
    stempel = zellen[4].split()
    return RtProblem(
        tag=kennung.group(1),
        rest=kennung.group(2),
        quelle=zellen[2],
        gematcht="matchIcon1" in kopf,
        zeit=_ortszeit(stempel[1], stempel[0]) if len(stempel) == 2 else None,
        meldung=zellen[5],
        referenzdatum=zellen[6],
        zeilen=zeilen,
        halte=_problem_halte(zeilen, zellen[6]),
    )


def lies_probleme(seite: str, adresse: str) -> RtProbleme:
    """Tabelle `troubleTrain` lesen. Wirft RtFehler, wenn die Seite keine enthält."""
    if "troubleTrain" not in seite:
        raise RtFehler(
            "Die Seite enthält keine Liste der nicht gefundenen Fahrten "
            "(Tabelle troubleTrain fehlt)."
        )
    details = dict(_DETAILS.findall(seite))
    probleme = [p for n, kopf in _ZEILE.findall(seite) if (p := _problem(kopf, details.get(n, "")))]
    text = _text(seite)
    anzahl = _ANZAHL.search(text)
    trotzdem = _TROTZDEM.search(text)
    stand = _STAND.search(text)
    return RtProbleme(
        adresse=adresse,
        stand=_ortszeit(stand.group(2), stand.group(1)) if stand else None,
        anzahl=int(anzahl.group(1)) if anzahl else len(probleme),
        trotzdem=int(trotzdem.group(1)) if trotzdem else sum(p.gematcht for p in probleme),
        probleme=probleme,
    )


def probleme_adresse(umgebung: Mapping[str, str] | None = None) -> str:
    werte = dict(os.environ) if umgebung is None else umgebung
    return werte.get(UMGEBUNG_PROBLEME, "").strip() or PROBLEME_ADRESSE


def hole_probleme(adresse: str | None = None) -> RtProbleme:
    adresse = adresse or probleme_adresse()
    return lies_probleme(hole_seite(adresse, "RMV „Nicht gefundene Fahrten“"), adresse)


@dataclass(frozen=True)
class ProblemEintrag:
    """Ein Problem der Seite, mit der Fahrt im Mitschnitt (falls vorhanden)."""

    problem: RtProblem
    fahrt: Fahrt | None
    fahrt_seite: int | None  # Nummer der Fahrtseite
    zugeordnet: tuple[tuple[str, str], ...]  # (RMV-Haltnummer, HaltID im Mitschnitt)
    eigen: bool = False  # Quelle des Mitschnitts
    quelle_id: str = ""  # Quelle laut Ende der RMV-ID, z. B. RMS_IVU_DBRM_cloud_Server


@dataclass(frozen=True)
class ProblemHaltZeile:
    """Ein markierter Halt über alle Fahrten der Quellen des Mitschnitts."""

    halt_nr: str
    gleise: tuple[str, ...]
    fahrten: int
    halt_id: str  # HaltID im Mitschnitt, falls zugeordnet
    name: str
    meldungen: tuple[str, ...]
    quellen: tuple[str, ...] = ()  # Quellen laut Ende der RMV-ID
    eigen: bool = False  # mindestens eine Fahrt einer Quelle des Mitschnitts


@dataclass
class ProblemAbgleich:
    seite: RtProbleme
    quellen: list[str] = field(default_factory=list)
    eintraege: list[ProblemEintrag] = field(default_factory=list)  # alle Probleme der Seite
    halte: list[ProblemHaltZeile] = field(default_factory=list)  # alle markierten Halte
    befunde: list[Befund] = field(default_factory=list)
    info: str = ""

    @property
    def eigene_eintraege(self) -> list[ProblemEintrag]:
        return [e for e in self.eintraege if e.eigen]

    @property
    def quellen_auswahl(self) -> list[tuple[str, str]]:
        """(Quelle laut ID, Name bei der RMV) für die Auswahlliste, nach Name."""
        namen: dict[str, str] = {}
        for eintrag in self.eintraege:
            namen.setdefault(eintrag.quelle_id, eintrag.problem.quelle)
        return sorted(namen.items(), key=lambda e: (e[1].casefold(), e[0]))


def gleiche_probleme_ab(
    seite: RtProbleme,
    fahrten: list[Fahrt],
    telegramme: list[Telegramm],
    namen: Mapping[str, str] | None = None,
    quellen: set[str] | None = None,
) -> ProblemAbgleich:
    """Probleme den Fahrten zuordnen; `quellen`: Quellen des Mitschnitts (Verspätungsseite)."""
    abgleich = ProblemAbgleich(seite)
    kandidaten = ordne_kennungen([(p.tag, p.rest, p) for p in seite.probleme], fahrten)
    eigene = eigene_quellen(kandidaten, quellen)
    abgleich.quellen = sorted(q for q in eigene if q)
    seiten = {id(f): i for i, f in enumerate(fahrten, start=1)}
    je_problem: dict[int, tuple[Fahrt, tuple[tuple[str, str], ...]]] = {}
    for fahrt in fahrten:
        passend = [(p, q) for p, q in kandidaten.get(fahrt.schluessel, []) if q in eigene]
        if not passend:
            continue
        problem = passend[0][0]
        if problem.gematcht:
            schwere, kopf = HINWEIS, "RMV-Zuordnungsproblem, Fahrt inzwischen zugeordnet"
        else:
            schwere, kopf = WARNUNG, "RMV ordnet die Fahrt nicht zu"
        abgleich.befunde.append(
            Befund(
                "R3",
                schwere,
                f"{kopf}: {fahrt.fahrt} – „{problem.meldung}“ "
                f"(letztes Problem {_uhr(problem.zeit)})",
                *ort_fahrt(fahrt, telegramme, problem.zeit),
            )
        )
        perlenschnur = baue_perlenschnur(fahrt, telegramme, namen)
        halt_ids: list[tuple[str, str]] = []
        for markiert in problem.halte:
            halt = finde_halt(perlenschnur, markiert.halt_nr, markiert.zeit)
            if halt is None:
                continue
            halt_ids.append((markiert.halt_nr, halt.halt_id))
            meldung = halt.letzte
            gleis = f" (Gleis {markiert.gleis})" if markiert.gleis else ""
            name = f" ({halt.name})" if halt.name else ""
            abgleich.befunde.append(
                Befund(
                    "R4",
                    WARNUNG,
                    f"RMV kann Halt {markiert.halt_nr}{gleis} nicht umschlüsseln: "
                    f"{halt.halt_id}{name}",
                    meldung.telegramm,
                    meldung.zeile,
                    objekt_typ="Halt",
                    objekt=halt.halt_id,
                )
            )
        je_problem[id(problem)] = (fahrt, tuple(halt_ids))
    for problem in seite.probleme:
        eigen = gehoert_zu(problem.rest, eigene)
        quelle = quelle_aus_id(problem.rest, eigene)
        gefunden = je_problem.get(id(problem))
        abgleich.eintraege.append(
            ProblemEintrag(problem, None, None, (), eigen, quelle)
            if gefunden is None
            else ProblemEintrag(
                problem, gefunden[0], seiten.get(id(gefunden[0])), gefunden[1], eigen, quelle
            )
        )
    abgleich.eintraege.sort(
        key=lambda e: (not e.eigen, e.problem.gematcht, e.problem.linie, e.problem.rest)
    )
    abgleich.halte = _halte(abgleich.eintraege, namen or {})
    abgleich.info = _info(abgleich)
    return abgleich


def _halte(eintraege: list[ProblemEintrag], namen: Mapping[str, str]) -> list[ProblemHaltZeile]:
    gesammelt: dict[str, list[tuple[ProblemHalt, ProblemEintrag, str]]] = {}
    for eintrag in eintraege:
        zugeordnet = dict(eintrag.zugeordnet)
        for halt in eintrag.problem.halte:
            gesammelt.setdefault(halt.halt_nr, []).append(
                (halt, eintrag, zugeordnet.get(halt.halt_nr, ""))
            )
    zeilen = []
    for nummer, liste in gesammelt.items():
        halt_id = next((h for _, _, h in liste if h), "")
        zeilen.append(
            ProblemHaltZeile(
                halt_nr=nummer,
                gleise=tuple(sorted({h.gleis for h, _, _ in liste if h.gleis})),
                fahrten=len({id(e) for _, e, _ in liste}),
                halt_id=halt_id,
                name=namen.get(halt_id, ""),
                meldungen=tuple(sorted({e.problem.meldung for _, e, _ in liste})),
                quellen=tuple(sorted({e.quelle_id for _, e, _ in liste})),
                eigen=any(e.eigen for _, e, _ in liste),
            )
        )
    zeilen.sort(key=lambda z: (not z.eigen, -z.fahrten, z.halt_nr))
    return zeilen


def _info(abgleich: ProblemAbgleich) -> str:
    seite = abgleich.seite
    stand = seite.stand.strftime("%d.%m.%Y %H:%M") if seite.stand else "unbekannt"
    text = f"Stand {stand}: {_anzahl(seite.anzahl, 'Fahrt', 'Fahrten')} mit Zuordnungsproblem"
    eigene = abgleich.eigene_eintraege
    if not eigene:
        return text + " – keine davon betrifft den Mitschnitt"
    nicht = sum(not e.problem.gematcht for e in eigene)
    im_mitschnitt = sum(e.fahrt is not None for e in eigene)
    quellen = ", ".join(abgleich.quellen)
    return (
        f"{text}, davon {len(eigene)} "
        f"der Quelle{'n' if len(abgleich.quellen) > 1 else ''} "
        f"{quellen} ({nicht} nicht zugeordnet), {im_mitschnitt} im Mitschnitt"
    )
