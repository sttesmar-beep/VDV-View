"""DFI: Abfahrten je Anzeiger (AZBFahrplanlage) sammeln, Übersicht je Anzeiger, Regeln E1–E4.

Eine Abfahrt ist eine Fahrt an einem Anzeiger (AZBID + Fahrt + Betriebstag + HstSeqZaehler).
Die Regeln vergleichen je Meldung (E1, E3) bzw. aufeinanderfolgende Meldungen derselben
Abfahrt (E2, E4).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta

from lxml import etree

from vdv_view.einlesen import Telegramm, lies_zeit
from vdv_view.fahrten import zeilenbereich
from vdv_view.kommunikation import Neustart, ortszeit
from vdv_view.pruefung import FEHLER, HINWEIS, SCHWEREN, WARNUNG, Befund

# E4: Prognose springt zwischen zwei Meldungen zurück – ab hier Hinweis bzw. Warnung.
E4_HINWEIS = timedelta(minutes=5)
E4_WARNUNG = timedelta(minutes=15)

DFI_REGELN = ("E1", "E2", "E3", "E4", "E5", "E6", "E7", "E8")

# Test-Anzeiger: bis zu dieser Restzeit Countdown („3 min“), danach Uhrzeit.
TAFEL_FARBEN = 10  # Farben, die Tafelzeile und Meldung verbinden (stil.css: .farbe-0 … .farbe-9)
COUNTDOWN = timedelta(minutes=15)

# Meldungsarten einer Abfahrt (2.x: AZBFahrtLoeschen; 3.x: AZBMeldungsart)
FAHRPLANLAGE = "Fahrplanlage"
LOESCHEN = "Loeschen"
BEREICH_VERLASSEN = "BereichVerlassen"
AUSFALL = "Ausfall"


def _text(element: etree._Element, pfad: str) -> str:
    treffer = element.find("/".join("{*}" + teil for teil in pfad.split("/")))
    return (treffer.text or "").strip() if treffer is not None else ""


def _zeit(element: etree._Element, name: str) -> datetime | None:
    return lies_zeit(_text(element, name))


def _vergleichbar(a: datetime, b: datetime) -> bool:
    """Beide mit bzw. beide ohne Zeitzone (sonst ist kein Vergleich möglich)."""
    return (a.tzinfo is None) == (b.tzinfo is None)


def _zeile(element: etree._Element) -> int:
    zeile = element.sourceline
    return zeile if isinstance(zeile, int) else 0


def _uhrzeit(wert: datetime | None) -> str:
    """Uhrzeit wie gesendet, z. B. 14:31:00+01:00 (wie in C1–C3)."""
    if wert is None:
        return "–"
    return wert.isoformat(timespec="seconds").split("T", 1)[1].replace("+00:00", "Z")


@dataclass
class DfiMeldung:
    """Eine AZBFahrplanlage (oder AZBFahrtLoeschen) zu einer Abfahrt."""

    telegramm: int
    empfang: datetime | None
    status: str
    plan_an: datetime | None
    plan_ab: datetime | None
    prognose_an: datetime | None
    prognose_ab: datetime | None
    zeile: int
    zst: datetime | None = None
    zeile_ende: int = 0  # letzte Zeile des Elements im Telegramm
    verfall: datetime | None = None
    art: str = FAHRPLANLAGE
    faellt_aus: bool = False
    steig: str = ""  # HaltepositionsText dieser Meldung

    @property
    def gueltig_ab(self) -> datetime | None:
        """Ab wann die Meldung bekannt ist: Empfangszeit, sonst Zeitstempel Zst."""
        return self.empfang or self.zst

    @property
    def prognose(self) -> datetime | None:
        """Maßgebliche Prognose: Abfahrt, sonst Ankunft (am Ende einer Fahrt)."""
        return self.prognose_ab or self.prognose_an


@dataclass
class DfiAbfahrt:
    """Eine Fahrt an einem Anzeiger mit allen Meldungen in Telegramm-Reihenfolge."""

    azb_id: str
    fahrt: str
    betriebstag: str
    hst_seq: str
    linie: str
    ziel: str
    halt_id: str
    steig: str  # Steig der ersten Meldung
    meldungen: list[DfiMeldung] = field(default_factory=list)

    @property
    def steig_zuletzt(self) -> str:
        """Steig der letzten Meldung, die keine Löschung ist."""
        gemeldet = [m for m in self.meldungen if m.art != LOESCHEN]
        return gemeldet[-1].steig if gemeldet else self.steig


@dataclass
class Anzeiger:
    """Übersicht eines Anzeigers (AZBID)."""

    azb_id: str
    abfahrten: int
    meldungen: int
    ist: int
    soll: int
    erste: datetime | None
    letzte: datetime | None
    abo: bool
    befunde: dict[str, int]
    name: str = ""  # Haltestelle(n) des Anzeigers, sofern bekannt

    @property
    def ist_anteil(self) -> float:
        """Anteil der Meldungen mit FahrtStatus Ist, 0 bis 1."""
        return self.ist / self.meldungen if self.meldungen else 0.0


def _meldung(telegramm: Telegramm, lage: etree._Element) -> DfiMeldung:
    if etree.QName(lage).localname == "AZBFahrtLoeschen":
        art = LOESCHEN
    else:
        art = _text(lage, "AZBMeldungsart") or FAHRPLANLAGE
    return DfiMeldung(
        telegramm=telegramm.nummer,
        empfang=telegramm.zeit,
        status=_text(lage, "FahrtStatus"),
        plan_an=_zeit(lage, "AnkunftszeitAZBPlan"),
        plan_ab=_zeit(lage, "AbfahrtszeitAZBPlan"),
        prognose_an=_zeit(lage, "AnkunftszeitAZBPrognose"),
        prognose_ab=_zeit(lage, "AbfahrtszeitAZBPrognose"),
        zeile=_zeile(lage),
        zeile_ende=zeilenbereich(lage)[1],
        zst=lies_zeit(lage.get("Zst", "")),
        verfall=lies_zeit(lage.get("VerfallZst", "")),
        art=art,
        faellt_aus=art == AUSFALL
        or _text(lage, "AbfahrtFaelltAus") == "true"
        or (_text(lage, "AnkunftFaelltAus") == "true" and not _text(lage, "AbfahrtszeitAZBPlan")),
        steig=_text(lage, "HaltepositionsText"),
    )


def sammle_abfahrten(telegramme: list[Telegramm]) -> list[DfiAbfahrt]:
    """Alle AZBFahrplanlage/AZBFahrtLoeschen je Abfahrt; sortiert nach Anzeiger, Plan, Fahrt."""
    abfahrten: dict[tuple[str, str, str, str], DfiAbfahrt] = {}
    for telegramm in telegramme:
        if telegramm.wurzel is None:
            continue
        for lage in telegramm.wurzel.iter("{*}AZBFahrplanlage", "{*}AZBFahrtLoeschen"):
            schluessel = (
                _text(lage, "AZBID"),
                _text(lage, "FahrtID/FahrtBezeichner"),
                _text(lage, "FahrtID/Betriebstag"),
                _text(lage, "HstSeqZaehler"),
            )
            abfahrt = abfahrten.get(schluessel)
            if abfahrt is None:
                abfahrt = DfiAbfahrt(
                    *schluessel,
                    linie=_text(lage, "LinienText") or _text(lage, "LinienID"),
                    ziel=_text(lage, "RichtungsText") or _text(lage, "ZielHst"),
                    halt_id=_text(lage, "HaltID"),
                    steig=_text(lage, "HaltepositionsText"),
                )
                abfahrten[schluessel] = abfahrt
            abfahrt.meldungen.append(_meldung(telegramm, lage))

    def sortierung(a: DfiAbfahrt) -> tuple[str, str, str, str, str]:
        mit_zeit = [m for m in a.meldungen if m.plan_ab or m.plan_an]
        plan = (mit_zeit[0].plan_ab or mit_zeit[0].plan_an) if mit_zeit else None
        return (a.azb_id, plan.isoformat() if plan else "", a.fahrt, a.betriebstag, a.hst_seq)

    return sorted(abfahrten.values(), key=sortierung)


def _abo_anzeiger(telegramme: list[Telegramm]) -> set[str]:
    """AZBIDs, für die im Mitschnitt ein Abo (AboAZB) angefragt wurde."""
    return {
        _text(abo, "AZBID")
        for t in telegramme
        if t.wurzel is not None
        for abo in t.wurzel.iter("{*}AboAZB")
        if _text(abo, "AZBID")
    }


def anzeiger_uebersicht(
    abfahrten: list[DfiAbfahrt],
    telegramme: list[Telegramm],
    befunde: list[Befund],
    namen: Mapping[str, str] | None = None,
) -> list[Anzeiger]:
    """Je Anzeiger: Abfahrten, Meldungen, Ist/Soll, Zeitraum, Abo, Befunde E1–E4.

    Auch abonnierte Anzeiger ohne Abfahrten (stumm) stehen in der Liste.
    """
    abos = _abo_anzeiger(telegramme)
    # Befund → Anzeiger über (Telegramm, Zeile) der Meldung
    ort: dict[tuple[int, int], str] = {
        (m.telegramm, m.zeile): a.azb_id for a in abfahrten for m in a.meldungen
    }
    je_anzeiger: dict[str, dict[str, int]] = {}
    for befund in befunde:
        azb_id = ort.get((befund.telegramm, befund.zeile))
        if befund.regel in DFI_REGELN and azb_id is not None:
            zaehler = je_anzeiger.setdefault(azb_id, dict.fromkeys(SCHWEREN, 0))
            zaehler[befund.schwere] += 1
    gruppen: dict[str, list[DfiAbfahrt]] = {}
    for abfahrt in abfahrten:
        gruppen.setdefault(abfahrt.azb_id, []).append(abfahrt)
    ergebnis = []
    for azb_id in sorted(gruppen.keys() | abos):
        liste = gruppen.get(azb_id, [])
        meldungen = [m for a in liste for m in a.meldungen]
        empfang = [m.empfang for m in meldungen if m.empfang is not None]
        ergebnis.append(
            Anzeiger(
                azb_id=azb_id,
                abfahrten=len(liste),
                meldungen=len(meldungen),
                ist=sum(m.status == "Ist" for m in meldungen),
                soll=sum(m.status == "Soll" for m in meldungen),
                erste=min(empfang) if empfang else None,
                letzte=max(empfang) if empfang else None,
                abo=azb_id in abos,
                befunde=je_anzeiger.get(azb_id, dict.fromkeys(SCHWEREN, 0)),
                name=" / ".join(
                    sorted({(namen or {})[a.halt_id] for a in liste if a.halt_id in (namen or {})})
                ),
            )
        )
    return ergebnis


def befunde_je_meldung(befunde: list[Befund]) -> dict[tuple[int, int], list[Befund]]:
    """DFI-Befunde (E1–E7) je Meldung, über Telegramm und Zeile der AZBFahrplanlage."""
    ergebnis: dict[tuple[int, int], list[Befund]] = {}
    for b in befunde:
        if b.regel in DFI_REGELN:
            ergebnis.setdefault((b.telegramm, b.zeile), []).append(b)
    return ergebnis


def _name(abfahrt: DfiAbfahrt) -> str:
    return f"Linie {abfahrt.linie} → {abfahrt.ziel} am Anzeiger {abfahrt.azb_id}"


def _pruefe_meldung(abfahrt: DfiAbfahrt, m: DfiMeldung) -> list[Befund]:
    """E1 Abfahrt vor Ankunft (Plan, Prognose); E3 Status Ist ohne Prognose."""
    befunde = []
    for was, an, ab in (("Plan", m.plan_an, m.plan_ab), ("Prognose", m.prognose_an, m.prognose_ab)):
        if an is not None and ab is not None and _vergleichbar(an, ab) and ab < an:
            befunde.append(
                Befund(
                    "E1",
                    FEHLER,
                    f"{was}: Abfahrt vor Ankunft – {_name(abfahrt)}: "
                    f"an {_uhrzeit(an)}, ab {_uhrzeit(ab)}",
                    m.telegramm,
                    m.zeile,
                )
            )
    if m.status == "Ist" and m.prognose_an is None and m.prognose_ab is None:
        befunde.append(
            Befund(
                "E3",
                WARNUNG,
                f"FahrtStatus Ist, aber keine Prognosezeit – {_name(abfahrt)}",
                m.telegramm,
                m.zeile,
            )
        )
    return befunde


def _pruefe_folge(abfahrt: DfiAbfahrt, vorher: DfiMeldung, m: DfiMeldung) -> list[Befund]:
    """E2 Planzeit geändert; E4 Prognose springt zurück."""
    befunde = []
    for was, alt, neu in (
        ("Ankunft", vorher.plan_an, m.plan_an),
        ("Abfahrt", vorher.plan_ab, m.plan_ab),
    ):
        if alt is not None and neu is not None and _vergleichbar(alt, neu) and alt != neu:
            befunde.append(
                Befund(
                    "E2",
                    WARNUNG,
                    f"Planzeit geändert: {was} {_uhrzeit(alt)} → {_uhrzeit(neu)} – "
                    f"{_name(abfahrt)}",
                    m.telegramm,
                    m.zeile,
                )
            )
    alt, neu = vorher.prognose, m.prognose
    if alt is None or neu is None or not _vergleichbar(alt, neu):
        return befunde
    if alt - neu >= E4_HINWEIS:
        minuten = round((alt - neu).total_seconds() / 60)
        befunde.append(
            Befund(
                "E4",
                WARNUNG if alt - neu >= E4_WARNUNG else HINWEIS,
                f"Prognose springt zurück: {_uhrzeit(alt)} → {_uhrzeit(neu)} (−{minuten} min) – "
                f"{_name(abfahrt)}",
                m.telegramm,
                m.zeile,
            )
        )
    return befunde


def _pruefe_steig(abfahrt: DfiAbfahrt, vorher: DfiMeldung, m: DfiMeldung) -> list[Befund]:
    """E8: Steigwechsel (Hinweis); Steig fehlt nach einer Meldung mit Steig (Warnung).

    Ohne Soll-Steig (AZBFahrplan) nur zwischen zwei Meldungen; ein nachgereichter Steig zählt nicht.
    """
    if not vorher.steig or vorher.steig == m.steig:
        return []
    gemeldet = f"gemeldet {ortszeit(m.gueltig_ab)}" if m.gueltig_ab else "ohne Zeit"
    plan = m.plan_ab or m.plan_an or vorher.plan_ab or vorher.plan_an
    wo = f"{_name(abfahrt)}, Plan {_uhrzeit(plan)}"
    if m.steig:
        return [
            Befund(
                "E8",
                HINWEIS,
                f"Steigwechsel {vorher.steig} → {m.steig} ({gemeldet}) – {wo}",
                m.telegramm,
                m.zeile,
            )
        ]
    return [
        Befund(
            "E8",
            WARNUNG,
            f"Steig fehlt plötzlich, zuvor {vorher.steig} ({gemeldet}) – {wo}",
            m.telegramm,
            m.zeile,
        )
    ]


def _anzeigezeit(
    m: DfiMeldung,
) -> tuple[bool, datetime | None, datetime | None, datetime | None]:
    """(nur Ankunft, Plan, Prognose, maßgebliche Zeit) – bis zu dieser Zeit steht die Abfahrt an
    (Prognose, sonst Plan; Ausfälle bis zur Planzeit). Grundlage von Tafel und E5."""
    ankunft = m.plan_ab is None and m.prognose_ab is None
    plan, prognose = (m.plan_an, m.prognose_an) if ankunft else (m.plan_ab, m.prognose_ab)
    return ankunft, plan, prognose, plan if m.faellt_aus else (prognose or plan)


def _pruefe_verfall(abfahrt: DfiAbfahrt, ende: datetime | None) -> list[Befund]:
    """E5: Liegt die VerfallZst einer Meldung vor ihrer Abfahrt und kommt bis dahin keine neuere
    Meldung, nimmt der Anzeiger die Abfahrt vorzeitig heraus (Hysterese allein ist kein Befund)."""
    befunde = []
    for i, m in enumerate(abfahrt.meldungen):
        if m.art in (LOESCHEN, BEREICH_VERLASSEN) or m.verfall is None:
            continue
        ankunft, _plan, _prognose, zeit = _anzeigezeit(m)
        if zeit is None or not _vergleichbar(m.verfall, zeit) or m.verfall >= zeit:
            continue
        danach = abfahrt.meldungen[i + 1].gueltig_ab if i + 1 < len(abfahrt.meldungen) else None
        if danach is not None:
            if not _vergleichbar(danach, m.verfall) or danach <= m.verfall:
                continue
        elif ende is None or not _vergleichbar(ende, m.verfall) or ende < m.verfall:
            continue
        minuten = round((zeit - m.verfall).total_seconds() / 60)
        text = (
            f"Abfahrt verschwindet {minuten} min vor ihrer Zeit: VerfallZst {_uhrzeit(m.verfall)} "
            f"liegt vor der {'Ankunft' if ankunft else 'Abfahrt'} {_uhrzeit(zeit)} "
            f"({abfahrt.linie} → {abfahrt.ziel}), bis dahin keine neuere Meldung"
        )
        befunde.append(Befund("E5", HINWEIS, text, m.telegramm, m.zeile))
    return befunde


def _erste_meldung(abfahrt: DfiAbfahrt) -> DfiMeldung | None:
    """Erste Meldung mit Zeitpunkt, die die Abfahrt auf den Anzeiger bringt (keine Löschung)."""
    return next(
        (m for m in abfahrt.meldungen if m.art != LOESCHEN and m.gueltig_ab is not None), None
    )


def _pruefe_doppelte(abfahrten: list[DfiAbfahrt]) -> list[Befund]:
    """E6: Beim Eintreffen einer Abfahrt steht dieselbe Abfahrt (Linie, Ziel, Planzeit) mit
    anderer Fahrtkennung noch auf dem Anzeiger – Befund an der später eingetroffenen."""
    je_anzeiger: dict[str, list[tuple[datetime, int, DfiAbfahrt, DfiMeldung]]] = {}
    for nummer, abfahrt in enumerate(abfahrten):
        erste = _erste_meldung(abfahrt)
        if erste is not None and erste.gueltig_ab is not None:
            eintrag = (erste.gueltig_ab, nummer, abfahrt, erste)
            je_anzeiger.setdefault(abfahrt.azb_id, []).append(eintrag)
    befunde = []
    for liste in je_anzeiger.values():
        for start, nummer, neu, erste in liste:
            zeile_neu = _sichtbare_zeile(neu, start)
            if zeile_neu is None:
                continue
            for start_alt, nummer_alt, alt, _ in liste:
                if alt.fahrt == neu.fahrt or not _vergleichbar(start_alt, start):
                    continue
                if (start_alt, nummer_alt) >= (start, nummer):
                    continue
                zeile_alt = _sichtbare_zeile(alt, start)
                if zeile_alt is None or _doppel_schluessel(zeile_alt) != _doppel_schluessel(
                    zeile_neu
                ):
                    continue
                befunde.append(
                    Befund(
                        "E6",
                        WARNUNG,
                        f"Abfahrt doppelt am Anzeiger {neu.azb_id}: Linie {neu.linie} → "
                        f"{neu.ziel} Plan {_uhrzeit(zeile_neu.plan)} als {neu.fahrt}, zugleich "
                        f"noch {alt.fahrt} – alte Kennung nicht gelöscht?",
                        erste.telegramm,
                        erste.zeile,
                    )
                )
                break
    return befunde


E7_MINDESTENS = 3  # so viele E6-Warnungen nach einem Neustart, damit E7 ihn als Ursache nennt
E7_ANTEIL = 0.8  # … und dieser Anteil aller E6-Warnungen des Dienstes
_E6_ANZEIGER = re.compile(r"^Abfahrt doppelt am Anzeiger (.*?): Linie ")


def pruefe_ursache_doppelt(
    befunde: list[Befund], telegramme: list[Telegramm], neustarts: list[Neustart]
) -> list[Befund]:
    """E7: Häufen sich E6-Warnungen nach einem Neustart des Partners (D4), wird der Neustart als
    vermutliche Ursache genannt – ein Sammelhinweis statt Suche in vielen Einzelwarnungen."""
    doppelte: dict[str, list[tuple[datetime, Befund]]] = {}
    for b in befunde:
        if b.regel == "E6" and 1 <= b.telegramm <= len(telegramme):
            t = telegramme[b.telegramm - 1]
            if t.zeit is not None:
                doppelte.setdefault(t.dienst or "–", []).append((t.zeit, b))
    ergebnis = []
    for dienst, liste in sorted(doppelte.items()):
        starts = sorted(
            (n for n in neustarts if n.dienst == dienst and _vergleichbar(n.zeit, liste[0][0])),
            key=lambda n: n.zeit,
        )
        for i, neustart in enumerate(starts):
            ende = starts[i + 1].zeit if i + 1 < len(starts) else None
            danach = [
                (zeit, b)
                for zeit, b in liste
                if zeit >= neustart.zeit and (ende is None or zeit < ende)
            ]
            danach.sort(key=lambda eintrag: eintrag[0])
            if len(danach) < E7_MINDESTENS or len(danach) < E7_ANTEIL * len(liste):
                continue
            erste = danach[0][0]
            anzeiger = {m.group(1) for _, b in danach if (m := _E6_ANZEIGER.match(b.text))}
            text = (
                f"{len(danach)} von {len(liste)} E6-Warnungen ({len(anzeiger)} Anzeiger) treten "
                f"nach dem Neustart des Partners ({dienst}) um {ortszeit(neustart.zeit)} auf, "
                f"die erste nach {int((erste - neustart.zeit).total_seconds() // 60)} min "
                f"({ortszeit(erste)}) – vermutlich vergibt das System nach dem Neustart neue "
                "Fahrtkennungen, ohne die alten zu löschen"
            )
            zeile = (
                neustart.telegramm.wurzel.sourceline if neustart.telegramm.wurzel is not None else 0
            )
            ergebnis.append(
                Befund(
                    "E7",
                    HINWEIS,
                    text,
                    neustart.telegramm.nummer,
                    zeile if isinstance(zeile, int) else 0,
                )
            )
    return ergebnis


def pruefe_dfi(abfahrten: list[DfiAbfahrt], ende: datetime | None = None) -> list[Befund]:
    """E1–E6 für alle Abfahrten (E5 braucht das Ende des Mitschnitts); nach Telegramm und Zeile."""
    befunde: list[Befund] = []
    for abfahrt in abfahrten:
        befunde += _pruefe_verfall(abfahrt, ende)
        vorher: DfiMeldung | None = None
        for meldung in abfahrt.meldungen:
            if meldung.art == LOESCHEN:
                continue
            befunde += _pruefe_meldung(abfahrt, meldung)
            if vorher is not None:
                befunde += _pruefe_folge(abfahrt, vorher, meldung)
                befunde += _pruefe_steig(abfahrt, vorher, meldung)
            vorher = meldung
    befunde += _pruefe_doppelte(abfahrten)
    return sorted(befunde, key=lambda b: (b.telegramm, b.zeile, b.regel))


@dataclass(frozen=True)
class TafelZeile:
    """Eine Zeile des Test-Anzeigers."""

    linie: str
    ziel: str
    steig: str
    zeit: datetime  # maßgebliche Zeit (Prognose, sonst Plan)
    anzeige: str  # „sofort“, „3 min“, „10:30“ oder „fällt aus“
    verspaetung: str  # „+3“, „-1“ oder leer
    prognose: bool  # Zeit ist eine Prognose (sonst Plan)
    faellt_aus: bool
    ankunft: bool  # endende Fahrt: nur Ankunftszeit
    plan: datetime | None = None
    fahrt: str = ""
    doppelt: bool = False  # dieselbe Abfahrt steht mit anderer Fahrtkennung nochmals da
    nummer: int = 0  # Position der Abfahrt in der Abfahrtenliste (verbindet Zeile und Meldung)
    meldung: DfiMeldung | None = None  # Meldung, aus der die Zeile stammt
    verlauf: tuple[DfiMeldung, ...] = ()  # frühere bis T bekannte Meldungen, neueste zuerst
    position: int = 0  # Platz auf der Tafel (1 = oberste Zeile); Nummer an Zeile und Meldung
    steig_alt: str = ""  # zuletzt anders gemeldeter Steig (Wechsel), sonst leer

    @property
    def farbe(self) -> int:
        """Farbe der Zeile (0 … TAFEL_FARBEN-1): Nachbarn nie gleich, danach wiederholt."""
        return (self.position - 1) % TAFEL_FARBEN


def _doppel_schluessel(zeile: TafelZeile) -> tuple[str, str, datetime | None]:
    """Gleiche Abfahrt für Fahrgäste: gleiche Linie, gleiches Ziel, gleiche Planzeit (E6, Tafel)."""
    return (zeile.linie, zeile.ziel, zeile.plan)


@dataclass(frozen=True)
class Tafel:
    """Stand eines Anzeigers zu einem Zeitpunkt."""

    azb_id: str
    zeitpunkt: datetime
    zeilen: list[TafelZeile]
    weitere: int  # Abfahrten, die nicht mehr auf die Tafel passen

    @property
    def uhrzeit(self) -> str:
        return self.zeitpunkt.astimezone().strftime("%H:%M")


def _tafelzeile(abfahrt: DfiAbfahrt, m: DfiMeldung, zeitpunkt: datetime) -> TafelZeile | None:
    """Zeile einer Abfahrt zur Zeit T aus ihrer letzten bekannten Meldung, sonst None."""
    if m.art in (LOESCHEN, BEREICH_VERLASSEN):
        return None
    if m.verfall is not None and _vergleichbar(m.verfall, zeitpunkt) and m.verfall <= zeitpunkt:
        return None
    ankunft, plan, prognose, zeit = _anzeigezeit(m)
    if zeit is None or not _vergleichbar(zeit, zeitpunkt) or zeit < zeitpunkt:
        return None
    rest = int((zeit - zeitpunkt).total_seconds() // 60)
    if m.faellt_aus:
        anzeige = "fällt aus"
    elif rest == 0:
        anzeige = "sofort"
    elif zeit - zeitpunkt < COUNTDOWN + timedelta(minutes=1):
        anzeige = f"{rest} min"
    else:
        anzeige = zeit.astimezone().strftime("%H:%M")
    verspaetung = ""
    if (
        not m.faellt_aus
        and plan is not None
        and prognose is not None
        and _vergleichbar(plan, prognose)
    ):
        minuten = round((prognose - plan).total_seconds() / 60)
        verspaetung = f"{minuten:+d}" if minuten else ""
    return TafelZeile(
        linie=abfahrt.linie,
        ziel=abfahrt.ziel,
        steig=m.steig,
        zeit=zeit,
        anzeige=anzeige,
        verspaetung=verspaetung,
        prognose=prognose is not None and not m.faellt_aus,
        faellt_aus=m.faellt_aus,
        ankunft=ankunft,
        plan=plan,
        fahrt=abfahrt.fahrt,
    )


def _sichtbare_zeile(
    abfahrt: DfiAbfahrt, zeitpunkt: datetime, nummer: int = 0
) -> TafelZeile | None:
    """Zeile der Abfahrt zur Zeit T aus der letzten bis T bekannten Meldung, sonst None."""
    bekannt = [
        m
        for m in abfahrt.meldungen
        if m.gueltig_ab is not None
        and _vergleichbar(m.gueltig_ab, zeitpunkt)
        and m.gueltig_ab <= zeitpunkt
    ]
    if not bekannt:
        return None
    zeile = _tafelzeile(abfahrt, bekannt[-1], zeitpunkt)
    if zeile is None:
        return None
    frueher = [m.steig for m in bekannt[:-1] if m.art != LOESCHEN and m.steig]
    alt = next((s for s in reversed(frueher) if s != zeile.steig), "")
    return replace(
        zeile,
        nummer=nummer,
        meldung=bekannt[-1],
        verlauf=tuple(reversed(bekannt[:-1])),
        steig_alt=alt,
    )


def tafel(abfahrten: list[DfiAbfahrt], azb_id: str, zeitpunkt: datetime, zeilen: int = 8) -> Tafel:
    """Was der Anzeiger zur Zeit T zeigt (Regeln: docs/pruefregeln.md, „Test-Anzeiger“).

    Je Abfahrt gilt die letzte bis T bekannte Meldung. Weg sind gelöschte Abfahrten
    (AZBFahrtLoeschen, BereichVerlassen), verfallene (VerfallZst erreicht) und vorbeie
    (maßgebliche Zeit vor T). Ausfälle stehen bis zur Planzeit als „fällt aus“ da.
    Zeilen derselben Abfahrt mit verschiedener Fahrtkennung sind als doppelt markiert (E6).
    """
    sichtbar = [
        zeile
        for nummer, abfahrt in enumerate(abfahrten)
        if abfahrt.azb_id == azb_id
        and (zeile := _sichtbare_zeile(abfahrt, zeitpunkt, nummer)) is not None
    ]
    anzahl: dict[tuple[str, str, datetime | None], int] = {}
    for zeile in sichtbar:
        anzahl[_doppel_schluessel(zeile)] = anzahl.get(_doppel_schluessel(zeile), 0) + 1
    sichtbar = [replace(z, doppelt=anzahl[_doppel_schluessel(z)] > 1) for z in sichtbar]
    sichtbar.sort(key=lambda z: (z.zeit, z.linie, z.ziel, z.fahrt))
    oben = [replace(z, position=platz) for platz, z in enumerate(sichtbar[:zeilen], 1)]
    return Tafel(azb_id, zeitpunkt, oben, max(0, len(sichtbar) - zeilen))


def zeitraum_anzeiger(abfahrten: list[DfiAbfahrt], azb_id: str) -> tuple[datetime, datetime] | None:
    """Erste und letzte bekannte Meldung eines Anzeigers (für den Zeitregler)."""
    zeiten = [
        m.gueltig_ab
        for a in abfahrten
        if a.azb_id == azb_id
        for m in a.meldungen
        if m.gueltig_ab is not None and m.gueltig_ab.tzinfo is not None
    ]
    return (min(zeiten), max(zeiten)) if zeiten else None


# Felder, die bestimmen, was der Anzeiger zeigt – im Ausschnitt hervorgehoben
_WICHTIG = re.compile(
    r"<(?:[\w.-]+:)?(?:AnkunftszeitAZBPlan|AnkunftszeitAZBPrognose|AbfahrtszeitAZBPlan"
    r"|AbfahrtszeitAZBPrognose|FahrtStatus|AbfahrtFaelltAus|AnkunftFaelltAus|AZBMeldungsart)[\s>]"
    r"|VerfallZst="
)


@dataclass(frozen=True)
class AusschnittZeile:
    nr: int  # Zeilennummer im Telegramm
    text: str
    wichtig: bool


@dataclass(frozen=True)
class MeldungsTeil:
    """Eine Meldung (AZBFahrplanlage) als Ausschnitt aus ihrem Telegramm."""

    telegramm: int
    empfang: datetime | None
    zeilen: list[AusschnittZeile]
    befunde: list[Befund]


@dataclass(frozen=True)
class Ausschnitt:
    """Die Meldung hinter einer Tafelzeile, dazu ihre früheren Meldungen bis T."""

    zeile: TafelZeile
    meldung: MeldungsTeil
    verlauf: list[MeldungsTeil]

    @property
    def nummer(self) -> int:
        return self.zeile.nummer

    @property
    def fahrt(self) -> str:
        return self.zeile.fahrt

    @property
    def position(self) -> int:
        return self.zeile.position

    @property
    def farbe(self) -> int:
        return self.zeile.farbe

    @property
    def telegramm(self) -> int:
        return self.meldung.telegramm

    @property
    def zeilen(self) -> list[AusschnittZeile]:
        return self.meldung.zeilen

    @property
    def befunde(self) -> list[Befund]:
        return self.meldung.befunde

    @property
    def alle_befunde(self) -> list[Befund]:
        """Befunde dieser und der früheren Meldungen der Abfahrt bis T (z. B. E6 an der ersten)."""
        return self.meldung.befunde + [b for m in self.verlauf for b in m.befunde]


def _teil(m: DfiMeldung, telegramme: list[Telegramm], befunde: list[Befund]) -> MeldungsTeil:
    zeilen: list[AusschnittZeile] = []
    if 1 <= m.telegramm <= len(telegramme) and m.zeile:
        text = telegramme[m.telegramm - 1].xml.splitlines()
        ende = min(max(m.zeile, m.zeile_ende), len(text))
        # schließende Tags bis einschließlich des eigenen mitnehmen (stehen auf eigenen Zeilen)
        schluss = "AZBFahrtLoeschen>" if m.art == LOESCHEN else "AZBFahrplanlage>"
        while (
            schluss not in text[ende - 1]
            and ende < len(text)
            and text[ende].lstrip().startswith("</")
        ):
            ende += 1
        for nr in range(m.zeile, ende + 1):
            zeilen.append(AusschnittZeile(nr, text[nr - 1], bool(_WICHTIG.search(text[nr - 1]))))
    return MeldungsTeil(
        telegramm=m.telegramm,
        empfang=m.gueltig_ab,
        zeilen=zeilen,
        befunde=[
            b
            for b in befunde
            if b.telegramm == m.telegramm and b.zeile == m.zeile and b.regel in DFI_REGELN
        ],
    )


def ausschnitte(
    stand: Tafel, telegramme: list[Telegramm], befunde: list[Befund]
) -> list[Ausschnitt]:
    """Je Tafelzeile die Meldung dahinter, mit Verlauf und Befunden (gleiche Reihenfolge)."""
    return [
        Ausschnitt(
            zeile=zeile,
            meldung=_teil(zeile.meldung, telegramme, befunde),
            verlauf=[_teil(m, telegramme, befunde) for m in zeile.verlauf],
        )
        for zeile in stand.zeilen
        if zeile.meldung is not None
    ]
