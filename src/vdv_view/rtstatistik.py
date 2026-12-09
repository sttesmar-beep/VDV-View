"""RMV-Echtzeitstatistik (HAFAS „Realtime Statistik“) lesen und mit dem Mitschnitt abgleichen.

Die Seite listet je Fahrt die aktuelle und die größte Verspätung in Minuten, den nächsten Halt
(RMV-Haltnummer, Soll-Zeit) und die RMV-Fahrt-ID `MMTT-<FahrtBezeichner>#<Quelle>`. Über
FahrtBezeichner und Betriebstag wird jede Zeile der Fahrt im Mitschnitt zugeordnet:

- R1: Verspätung bei der RMV weicht um mindestens SCHWELLE Minuten von der Prognose im Mitschnitt
  zum selben Zeitpunkt (Stand der Statistik) am selben Halt ab.
- R2: Fahrt ist laut Mitschnitt zum Stand unterwegs, fehlt aber in der Statistik (nur in der
  Ansicht „alle Fahrten“).
- Dazu die RMV-Fahrten der Quellen des Mitschnitts, die im Mitschnitt fehlen (ohne Befund).

Die Seite ist öffentlich und braucht keinen Schlüssel. Abruf nur über https, nur Standardbibliothek;
die Adresse ist über VDV_VIEW_RTSTATISTIK einstellbar. Kapitel siehe docs/pruefregeln.md (Stufe r).
"""

from __future__ import annotations

import logging
import os
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from vdv_view.einlesen import Telegramm
from vdv_view.fahrten import Fahrt, zeilenbereich
from vdv_view.perlenschnur import Halt, HaltMeldung, Perlenschnur, baue_perlenschnur
from vdv_view.pruefung import HINWEIS, WARNUNG, Befund
from vdv_view.zhv import ist_dhid

log = logging.getLogger(__name__)

UMGEBUNG = "VDV_VIEW_RTSTATISTIK"
ADRESSE = (
    "https://www.rmv.de/auskunft/bin/jp/help.exe/dn?L=vs_rtstat&tpl=rtstatistic_main"
    "&staType=trains&showAllJourneys=1"
)
ZEITLIMIT_SEKUNDEN = 60
GROESSE_MAX = 100 * 1024 * 1024
SCHWELLE = 3  # Minuten Abweichung RMV ↔ Mitschnitt, ab der R1 meldet
NACHLAUF = timedelta(minutes=10)  # Spielraum um Stand, Fahrtende und Mitschnittende
HALTNUMMER_BASIS = 3_000_000  # RMV-Haltnummer = Basis + Ortsnummer der DHID (de:06412:10 → 3000010)

_ZEILE = re.compile(r"rtData\[\d+\]\s*=\s*new Array\((.*?)\);", re.S)
_TEXT = re.compile(r"'((?:[^'\\]|\\.)*)'|\"((?:[^\"\\]|\\.)*)\"")
_STAND = re.compile(r"Zeitpunkt der Aufbereitung:\s*(\d\d:\d\d)\s+(\d\d\.\d\d\.\d{4})")
_KENNUNG = re.compile(r"^(\d{4})-(.+)$")


class RtFehler(Exception):
    """Verständliche Fehlermeldung für die Oberfläche."""


@dataclass(frozen=True)
class RtFahrt:
    """Eine Zeile der Echtzeitstatistik."""

    aktuell: int  # Verspätung in Minuten
    maximal: int
    halt_nr: str  # RMV-Haltnummer des nächsten Halts, z. B. 003017518
    halt_name: str
    art: str  # an, ab
    zeit: datetime | None  # Soll-Zeit am nächsten Halt (Ortszeit)
    linie: str
    provider: str
    tag: str  # MMTT aus der Fahrt-ID
    rest: str  # Fahrt-ID ohne „MMTT-“: <FahrtBezeichner>#<Quelle>

    @property
    def kennung(self) -> str:
        return f"{self.tag}-{self.rest}"


@dataclass
class RtStatistik:
    adresse: str
    stand: datetime | None
    fahrten: list[RtFahrt]
    alle: bool  # Ansicht „alle Fahrten“ (sonst nur verspätete)


def _ortszeit(datum: str, uhrzeit: str) -> datetime | None:
    """dd.mm.yyyy + HH:MM in der Ortszeit des Rechners (die RMV-Seite nennt keine Zone)."""
    try:
        return datetime.strptime(
            f"{datum.strip()} {uhrzeit.strip()}", "%d.%m.%Y %H:%M"
        ).astimezone()
    except ValueError:
        return None


def _name(text: str) -> str:
    """Haltestellenname ist URL-kodiert, meist in ISO-8859-1 (S%F6rgenloch)."""
    try:
        return urllib.parse.unquote(text, encoding="utf-8", errors="strict").strip()
    except UnicodeDecodeError:
        return urllib.parse.unquote(text, encoding="latin-1").strip()


def _zahl(text: str) -> int | None:
    try:
        return int(text.strip())
    except ValueError:
        return None


def _rt_fahrt(felder: list[str]) -> RtFahrt | None:
    if len(felder) < 11:
        return None
    aktuell, maximal = _zahl(felder[0]), _zahl(felder[1])
    kennung = _KENNUNG.match(felder[10].strip())
    if aktuell is None or maximal is None or kennung is None:
        return None
    halt = felder[2].split("|")
    halt_nr, art, uhrzeit, datum = (halt + ["", "", "", ""])[:4]
    return RtFahrt(
        aktuell=aktuell,
        maximal=maximal,
        halt_nr=halt_nr.strip(),
        halt_name=_name(felder[3]),
        art="an" if art.strip() == "arr" else "ab",
        zeit=_ortszeit(datum, uhrzeit),
        linie=felder[7].strip(),
        provider=felder[9].strip(),
        tag=kennung.group(1),
        rest=kennung.group(2),
    )


def lies_statistik(html: str, adresse: str) -> RtStatistik:
    """Datentabelle `rtData` der Seite lesen. Wirft RtFehler, wenn die Seite keine enthält."""
    if "rtData" not in html:
        raise RtFehler("Die Seite enthält keine Echtzeitstatistik (Datentabelle rtData fehlt).")
    fahrten = []
    unlesbar = 0
    for zeile in _ZEILE.finditer(html):
        felder = [re.sub(r"\\(.)", r"\1", a or b) for a, b in _TEXT.findall(zeile.group(1))]
        fahrt = _rt_fahrt(felder)
        if fahrt is None:
            unlesbar += 1
        else:
            fahrten.append(fahrt)
    if unlesbar:
        log.warning("Echtzeitstatistik: %d Zeilen nicht lesbar", unlesbar)
    ohne_tags = re.sub(r"<[^>]+>", " ", html)
    stand = _STAND.search(ohne_tags)
    return RtStatistik(
        adresse=adresse,
        stand=_ortszeit(stand.group(2), stand.group(1)) if stand else None,
        fahrten=fahrten,
        alle="showAllJourneys=1" in adresse,
    )


def adresse_aus_umgebung(umgebung: Mapping[str, str] | None = None) -> str:
    werte = dict(os.environ) if umgebung is None else umgebung
    return werte.get(UMGEBUNG, "").strip() or ADRESSE


def hole_seite(adresse: str, name: str) -> str:
    """Seite über https holen (Zeichensatz laut Antwort, sonst UTF-8)."""
    if not adresse.startswith("https://"):
        raise RtFehler("Nur https-Adressen sind erlaubt.")
    log.info("%s abrufen", name)
    try:
        with urllib.request.urlopen(  # noqa: S310 – Schema oben auf https geprüft
            adresse, timeout=ZEITLIMIT_SEKUNDEN, context=ssl.create_default_context()
        ) as antwort:
            daten: bytes = antwort.read(GROESSE_MAX + 1)
            zeichensatz: str = antwort.headers.get_content_charset() or "utf-8"
    except urllib.error.HTTPError as fehler:
        raise RtFehler(f"{name}: die RMV-Seite antwortet mit HTTP {fehler.code}.") from None
    except (urllib.error.URLError, TimeoutError, OSError) as fehler:
        grund = getattr(fehler, "reason", fehler)
        raise RtFehler(f"{name} nicht erreichbar: {grund}") from None
    if len(daten) > GROESSE_MAX:
        raise RtFehler(f"{name}: die RMV-Seite ist größer als erwartet – abgebrochen.")
    try:
        return daten.decode(zeichensatz, errors="replace")
    except LookupError:
        return daten.decode("utf-8", errors="replace")


def hole_statistik(adresse: str | None = None) -> RtStatistik:
    """Verspätungsseite holen und lesen."""
    adresse = adresse or adresse_aus_umgebung()
    return lies_statistik(hole_seite(adresse, "RMV-Echtzeitstatistik"), adresse)


@dataclass(frozen=True)
class RtTreffer:
    """RMV-Zeile einer Fahrt des Mitschnitts und die Verspätung im Mitschnitt am selben Halt."""

    rmv: RtFahrt
    quelle: str
    halt_id: str = ""  # Halt im Mitschnitt zum nächsten Halt der RMV, sonst leer
    halt_name: str = ""
    mitschnitt_min: int | None = None  # Verspätung dort laut Mitschnitt zum Stand
    gemeldet: bool = False  # Mitschnitt hatte zum Stand eine Meldung zu diesem Halt

    @property
    def abweichung(self) -> int | None:
        """RMV minus Mitschnitt in Minuten (ohne Prognose im Mitschnitt: None)."""
        if self.mitschnitt_min is None:
            return None
        return self.rmv.aktuell - self.mitschnitt_min

    @property
    def auffaellig(self) -> bool:
        if not self.gemeldet:
            return False
        if self.mitschnitt_min is None:
            return self.rmv.aktuell >= SCHWELLE
        return abs(self.rmv.aktuell - self.mitschnitt_min) >= SCHWELLE


@dataclass
class RtAbgleich:
    statistik: RtStatistik
    je_fahrt: dict[str, RtTreffer] = field(default_factory=dict)  # nach Fahrt.schluessel
    quellen: list[tuple[str, int]] = field(default_factory=list)  # Quellen des Mitschnitts
    eigene: set[str] = field(
        default_factory=set
    )  # Quellen (Ende der ID), die zum Mitschnitt gehören
    fehlt_im_mitschnitt: list[RtFahrt] = field(default_factory=list)
    befunde: list[Befund] = field(default_factory=list)
    info: str = ""


def _uhr(wert: datetime | None) -> str:
    return wert.astimezone().strftime("%H:%M") if wert is not None else "–"


def _anzahl(n: int, einzahl: str, mehrzahl: str) -> str:
    return f"{n} {einzahl if n == 1 else mehrzahl}"


def tag_mmtt(fahrt: Fahrt) -> str:
    """MMTT des Betriebstags (2026-12-09 → 1209), leer ohne FahrtID."""
    tag = fahrt.betriebstag
    if "|" not in fahrt.schluessel or len(tag) < 10:
        return ""
    return tag[5:7] + tag[8:10]


def ortsnummer(halt_nr: str) -> str:
    """003017518 → 17518 (RMV-Haltnummer = 3000000 + Ortsnummer der DHID), sonst leer."""
    nummer = _zahl(halt_nr) if halt_nr.strip().isdigit() else None
    if nummer is None or not HALTNUMMER_BASIS < nummer < 2 * HALTNUMMER_BASIS:
        return ""
    return str(nummer - HALTNUMMER_BASIS)


def finde_halt(perlenschnur: Perlenschnur, halt_nr: str, zeit: datetime | None) -> Halt | None:
    """Halt im Mitschnitt zu einer RMV-Haltnummer: Ortsnummer der DHID, sonst Soll-Zeit.

    Mehrere Halte am selben Ort (Ringlinie) unterscheidet die Soll-Zeit (an oder ab, ±1 min).
    """

    def zeit_passt(halt: Halt) -> bool:
        if zeit is None:
            return False
        return any(
            soll is not None and abs(soll - zeit) < timedelta(minutes=1)
            for soll in (halt.soll_an, halt.soll_ab)
        )

    ort = ortsnummer(halt_nr)
    am_ort = [
        h
        for h in perlenschnur.halte
        if ort and ist_dhid(h.halt_id) and h.halt_id.split(":")[2] == ort
    ]
    if treffer := [h for h in am_ort if zeit_passt(h)]:
        return treffer[0]
    if len(am_ort) == 1:
        return am_ort[0]
    zur_zeit = [h for h in perlenschnur.halte if zeit_passt(h)]
    return zur_zeit[0] if len(zur_zeit) == 1 else None


def _verspaetung(
    halt: Halt, art: str, bis: datetime | None
) -> tuple[HaltMeldung | None, int | None]:
    """Letzte Meldung zum Halt bis zum Stand und ihre Verspätung (ohne Prognose: None)."""
    meldungen = [
        m for m in halt.meldungen if bis is None or m.empfangen is None or m.empfangen <= bis
    ]
    if not meldungen:
        return None, None
    meldung = meldungen[-1]
    an = (meldung.prognose_an, meldung.soll_an or halt.soll_an)
    ab = (meldung.prognose_ab, meldung.soll_ab or halt.soll_ab)
    for prognose, soll in (an, ab) if art == "an" else (ab, an):
        if prognose is not None and soll is not None:
            return meldung, round((prognose - soll).total_seconds() / 60)
    return meldung, None


def _unterwegs(
    fahrt: Fahrt, perlenschnur: Perlenschnur, telegramme: list[Telegramm], stand: datetime
) -> tuple[int, int] | None:
    """(Telegramm, Zeile) der letzten Meldung bis zum Stand, wenn die Fahrt dann unterwegs ist."""
    if fahrt.faellt_aus:
        return None
    zeit = {t.nummer: t.zeit for t in telegramme}
    bis_stand = [(n, e) for n, e in fahrt.ist_fahrten if (z := zeit.get(n)) and z <= stand]
    spaeter = [z for n, _ in fahrt.ist_fahrten if (z := zeit.get(n)) and z > stand]
    if not bis_stand:
        return None
    letzte = zeit[bis_stand[-1][0]]
    if letzte is None or (letzte < stand - NACHLAUF and not spaeter):
        return None
    sollzeiten = [s for h in perlenschnur.halte if (s := h.sollzeit) is not None]
    if not sollzeiten or not min(sollzeiten) <= stand <= max(sollzeiten) + NACHLAUF:
        return None
    nummer, element = bis_stand[-1]
    return nummer, zeilenbereich(element)[0]


def ordne_kennungen[T](
    eintraege: list[tuple[str, str, T]], fahrten: list[Fahrt]
) -> dict[str, list[tuple[T, str]]]:
    """Fahrten des Mitschnitts zu RMV-Fahrt-IDs (MMTT, Rest): je Fahrt.schluessel (Eintrag, Quelle).

    Jeder Anfang des Rests bis zu einem # kann der FahrtBezeichner sein (er enthält selbst oft #);
    der Teil danach ist die Quelle.
    """
    index: dict[tuple[str, str], list[tuple[T, str]]] = {}
    for tag, rest, eintrag in eintraege:
        teile = rest.split("#")
        for i in range(1, len(teile) + 1):
            index.setdefault((tag, "#".join(teile[:i])), []).append((eintrag, "#".join(teile[i:])))
    return {
        fahrt.schluessel: liste
        for fahrt in fahrten
        if (tag := tag_mmtt(fahrt)) and (liste := index.get((tag, fahrt.fahrt)))
    }


def eigene_quellen[T](
    kandidaten: Mapping[str, list[tuple[T, str]]], vorgabe: set[str] | None = None
) -> set[str]:
    """Quellen (Ende der RMV-ID), die zum Mitschnitt gehören.

    Mit `vorgabe` (Quellen laut Verspätungsseite) genau diese. Sonst die Quellen, denen mehr als
    halb so viele Fahrten zugeordnet sind wie der häufigsten: FahrtBezeichner sind über Lieferanten
    hinweg nicht eindeutig (RMS: `TTMMJJ_Linie_Nr` bei mehreren Lieferanten).
    """
    if vorgabe:
        return set(vorgabe)
    zaehler = Counter(q for liste in kandidaten.values() for q in {q for _, q in liste})
    oben = max(zaehler.values(), default=0)
    return {q for q, n in zaehler.items() if 2 * n > oben}


def quelle_aus_id(rest: str, eigene: set[str] | None = None) -> str:
    """Quelle laut Ende der RMV-ID: eine bekannte Quelle, sonst der Teil nach dem letzten #.

    FahrtBezeichner können selbst # enthalten (ALVOH: `44#1042#ALVOH_#8006#ALV` → ALV).
    """
    for quelle in sorted(eigene or set(), key=len, reverse=True):
        if quelle and rest.endswith("#" + quelle):
            return quelle
    return rest.rsplit("#", 1)[1] if "#" in rest else ""


def gehoert_zu(rest: str, quellen: set[str]) -> bool:
    """RMV-Fahrt-ID (ohne MMTT-) endet mit einer der Quellen."""
    return any(rest.endswith("#" + q) for q in quellen if q)


def ort_fahrt(fahrt: Fahrt, telegramme: list[Telegramm], bis: datetime | None) -> tuple[int, int]:
    """(Telegramm, Zeile) der letzten IstFahrt bis zum Problem, sonst der ersten."""
    zeit = {t.nummer: t.zeit for t in telegramme}
    davor = [
        (n, e) for n, e in fahrt.ist_fahrten if bis is None or ((z := zeit.get(n)) and z <= bis)
    ]
    nummer, element = (davor or fahrt.ist_fahrten[:1])[-1]
    return nummer, zeilenbereich(element)[0]


def stand_im_mitschnitt(stand: datetime | None, telegramme: list[Telegramm]) -> bool:
    """Stand einer RMV-Seite liegt im Mitschnitt (bis NACHLAUF nach dem Ende)."""
    zeiten = [t.zeit for t in telegramme if t.zeit is not None]
    return bool(stand is not None and zeiten and min(zeiten) <= stand <= max(zeiten) + NACHLAUF)


def gleiche_ab(
    statistik: RtStatistik,
    fahrten: list[Fahrt],
    telegramme: list[Telegramm],
    namen: Mapping[str, str] | None = None,
) -> RtAbgleich:
    """Fahrten des Mitschnitts in der Statistik suchen; R1, R2 und fehlende RMV-Fahrten."""
    abgleich = RtAbgleich(statistik)
    stand = statistik.stand
    kandidaten = ordne_kennungen([(r.tag, r.rest, r) for r in statistik.fahrten], fahrten)
    eigene = eigene_quellen(kandidaten)
    abgleich.eigene = eigene
    bewertbar = stand_im_mitschnitt(stand, telegramme)
    getroffen: set[int] = set()
    anzahl_quelle: Counter[str] = Counter()
    for fahrt in fahrten:
        passend = [(r, q) for r, q in kandidaten.get(fahrt.schluessel, []) if q in eigene]
        if not passend:
            continue
        rmv, quelle = passend[0]
        getroffen.add(id(rmv))
        anzahl_quelle[quelle] += 1
        perlenschnur = baue_perlenschnur(fahrt, telegramme, namen)
        halt = finde_halt(perlenschnur, rmv.halt_nr, rmv.zeit)
        treffer = RtTreffer(rmv, quelle)
        if halt is not None:
            meldung, minuten = _verspaetung(halt, rmv.art, stand)
            treffer = RtTreffer(
                rmv, quelle, halt.halt_id, halt.name, minuten, gemeldet=meldung is not None
            )
            if bewertbar and meldung is not None and treffer.auffaellig:
                im_mitschnitt = "ohne Prognose" if minuten is None else f"{minuten} min"
                abgleich.befunde.append(
                    Befund(
                        "R1",
                        HINWEIS,
                        "Verspätung weicht von der RMV-Echtzeitstatistik ab: Fahrt "
                        f"{fahrt.fahrt} – RMV {rmv.aktuell} min, Mitschnitt {im_mitschnitt} am "
                        f"Halt {halt.name or halt.halt_id} ({rmv.art} {_uhr(rmv.zeit)}), "
                        f"Stand {_uhr(stand)}",
                        meldung.telegramm,
                        meldung.zeile,
                    )
                )
        abgleich.je_fahrt[fahrt.schluessel] = treffer
    abgleich.quellen = sorted(anzahl_quelle.items(), key=lambda e: (-e[1], e[0]))
    fehlen_bei_rmv = 0
    tage = {r.tag for r in statistik.fahrten}
    if bewertbar and statistik.alle and eigene and stand is not None:
        for fahrt in fahrten:
            if fahrt.schluessel in abgleich.je_fahrt or tag_mmtt(fahrt) not in tage:
                continue
            perlenschnur = baue_perlenschnur(fahrt, telegramme, namen)
            ort = _unterwegs(fahrt, perlenschnur, telegramme, stand)
            if ort is None:
                continue
            fehlen_bei_rmv += 1
            abgleich.befunde.append(
                Befund(
                    "R2",
                    WARNUNG,
                    f"Fahrt fehlt in der RMV-Echtzeitstatistik: {fahrt.fahrt} ist laut Mitschnitt "
                    f"um {_uhr(stand)} unterwegs – Zuordnung bei der RMV prüfen",
                    *ort,
                )
            )
        tage_mitschnitt = {tag_mmtt(f) for f in fahrten}
        abgleich.fehlt_im_mitschnitt = sorted(
            (
                r
                for r in statistik.fahrten
                if id(r) not in getroffen
                and r.tag in tage_mitschnitt
                and gehoert_zu(r.rest, eigene)
            ),
            key=lambda r: (r.linie, r.rest),
        )
    abgleich.info = _info(abgleich, bewertbar, fehlen_bei_rmv)
    return abgleich


def _info(abgleich: RtAbgleich, bewertbar: bool, fehlen_bei_rmv: int) -> str:
    statistik = abgleich.statistik
    stand = statistik.stand.strftime("%d.%m.%Y %H:%M") if statistik.stand else "unbekannt"
    ansicht = "alle Fahrten" if statistik.alle else "nur verspätete Fahrten"
    text = f"Stand {stand}, {ansicht}: {_anzahl(len(statistik.fahrten), 'Fahrt', 'Fahrten')}"
    gefunden = len(abgleich.je_fahrt)
    if not gefunden:
        return text + " – keine Fahrt des Mitschnitts gefunden (FahrtBezeichner und Betriebstag)"
    quellen = ", ".join(f"{q or '–'}: {n}" for q, n in abgleich.quellen)
    text += f", davon {gefunden} im Mitschnitt gefunden (Quelle {quellen})"
    if not bewertbar:
        return (
            text
            + " – Stand liegt außerhalb des Mitschnitts – Abweichungen und Fehlen nicht bewertet"
        )
    r1 = sum(b.regel == "R1" for b in abgleich.befunde)
    text += f" – {_anzahl(r1, 'Abweichung', 'Abweichungen')} ab {SCHWELLE} min"
    if not statistik.alle:
        return text + "; nur verspätete Fahrten – Fehlen nicht bewertet"
    fehlen = len(abgleich.fehlt_im_mitschnitt)
    return (
        text
        + f", {_anzahl(fehlen_bei_rmv, 'Fahrt fehlt', 'Fahrten fehlen')} bei der RMV, "
        + f"{_anzahl(fehlen, 'RMV-Fahrt fehlt', 'RMV-Fahrten fehlen')} im Mitschnitt"
    )
