"""DFI: Abfahrten je Anzeiger (AZBFahrplanlage) sammeln, Übersicht je Anzeiger, Regeln E1–E4.

Eine Abfahrt ist eine Fahrt an einem Anzeiger (AZBID + Fahrt + Betriebstag + HstSeqZaehler).
Die Regeln vergleichen je Meldung (E1, E3) bzw. aufeinanderfolgende Meldungen derselben
Abfahrt (E2, E4).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from lxml import etree

from vdv_view.einlesen import Telegramm, lies_zeit
from vdv_view.pruefung import FEHLER, HINWEIS, SCHWEREN, WARNUNG, Befund

# E4: Prognose springt zwischen zwei Meldungen zurück – ab hier Hinweis bzw. Warnung.
E4_HINWEIS = timedelta(minutes=5)
E4_WARNUNG = timedelta(minutes=15)

DFI_REGELN = ("E1", "E2", "E3", "E4")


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
    """Eine AZBFahrplanlage zu einer Abfahrt."""

    telegramm: int
    empfang: datetime | None
    status: str
    plan_an: datetime | None
    plan_ab: datetime | None
    prognose_an: datetime | None
    prognose_ab: datetime | None
    zeile: int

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
    steig: str
    meldungen: list[DfiMeldung] = field(default_factory=list)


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

    @property
    def ist_anteil(self) -> float:
        """Anteil der Meldungen mit FahrtStatus Ist, 0 bis 1."""
        return self.ist / self.meldungen if self.meldungen else 0.0


def sammle_abfahrten(telegramme: list[Telegramm]) -> list[DfiAbfahrt]:
    """Alle AZBFahrplanlage je Abfahrt; sortiert nach Anzeiger, Plan-Abfahrt, Fahrt."""
    abfahrten: dict[tuple[str, str, str, str], DfiAbfahrt] = {}
    for telegramm in telegramme:
        if telegramm.wurzel is None:
            continue
        for lage in telegramm.wurzel.iter("{*}AZBFahrplanlage"):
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
            abfahrt.meldungen.append(
                DfiMeldung(
                    telegramm=telegramm.nummer,
                    empfang=telegramm.zeit,
                    status=_text(lage, "FahrtStatus"),
                    plan_an=_zeit(lage, "AnkunftszeitAZBPlan"),
                    plan_ab=_zeit(lage, "AbfahrtszeitAZBPlan"),
                    prognose_an=_zeit(lage, "AnkunftszeitAZBPrognose"),
                    prognose_ab=_zeit(lage, "AbfahrtszeitAZBPrognose"),
                    zeile=_zeile(lage),
                )
            )

    def sortierung(a: DfiAbfahrt) -> tuple[str, str, str, str, str]:
        erste = a.meldungen[0]
        plan = erste.plan_ab or erste.plan_an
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
    abfahrten: list[DfiAbfahrt], telegramme: list[Telegramm], befunde: list[Befund]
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
            )
        )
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


def pruefe_dfi(abfahrten: list[DfiAbfahrt]) -> list[Befund]:
    """E1–E4 für alle Abfahrten; Reihenfolge nach Telegramm und Zeile."""
    befunde: list[Befund] = []
    for abfahrt in abfahrten:
        vorher: DfiMeldung | None = None
        for meldung in abfahrt.meldungen:
            befunde += _pruefe_meldung(abfahrt, meldung)
            if vorher is not None:
                befunde += _pruefe_folge(abfahrt, vorher, meldung)
            vorher = meldung
    return sorted(befunde, key=lambda b: (b.telegramm, b.zeile, b.regel))
