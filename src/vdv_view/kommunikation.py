"""Kommunikation (Abo-Ablauf, VDV 453 Kap. 5.1): Übersicht und Regeln D1–D4.

Anfragen und Antworten werden je Dienst und Art (z. B. AUS + Status) gepaart: Eine Antwort gehört
zur jüngsten noch offenen Anfrage davor (Anfrage/Antwort laufen synchron). Ohne Empfangszeiten
(reines XML) wird nur gezählt; die Regeln brauchen Zeiten.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from vdv_view.einlesen import Telegramm, lies_zeit
from vdv_view.pruefung import HINWEIS, WARNUNG, Befund

D1_LANGSAM = timedelta(seconds=5)  # Antwort ab hier: Hinweis
D1_NACHLAUF = timedelta(
    seconds=30
)  # fehlende Antwort nur, wenn der Mitschnitt so lange weiterläuft
D2_HINWEIS = timedelta(seconds=60)  # DatenBereit → DatenAbrufen ab hier: Hinweis
D2_WARNUNG = timedelta(seconds=120)  # … ab hier: Warnung (auch Frist für „kein Abruf“)
D3_FRIST = timedelta(seconds=10)  # WeitereDaten=true → nächster Abruf spätestens nach
D4_LUECKE = 2  # Lücke zwischen Status-Abfragen ab diesem Vielfachen des üblichen Takts

ANFRAGE = "Anfrage"
ANTWORT = "Antwort"


def median(werte: list[timedelta]) -> timedelta:
    """Median von Zeitspannen (bei gerader Anzahl Mittel der beiden mittleren)."""
    geordnet = sorted(werte)
    mitte = len(geordnet) // 2
    if len(geordnet) % 2:
        return geordnet[mitte]
    return (geordnet[mitte - 1] + geordnet[mitte]) / 2


def ortszeit(wert: datetime) -> str:
    """Empfangszeit in Ortszeit des Rechners (wie in der Oberfläche), z. B. 14:51:00."""
    return wert.astimezone().strftime("%H:%M:%S")


def _zeile(telegramm: Telegramm) -> int:
    zeile = telegramm.wurzel.sourceline if telegramm.wurzel is not None else 0
    return zeile if isinstance(zeile, int) else 0


def _text(telegramm: Telegramm, name: str) -> str:
    if telegramm.wurzel is None:
        return ""
    treffer = telegramm.wurzel.find(f".//{{*}}{name}")
    return (treffer.text or "").strip() if treffer is not None else ""


def _art(telegramm: Telegramm) -> tuple[str, str] | None:
    """(Grundart, Anfrage/Antwort), z. B. ('Status', 'Anfrage'); sonst None."""
    art = telegramm.art
    for teil in (ANFRAGE, ANTWORT):
        if art.endswith(teil) and len(art) > len(teil):
            return art[: -len(teil)], teil
    return None


@dataclass
class _Paar:
    anfrage: Telegramm
    antwort: Telegramm | None = None

    @property
    def dauer(self) -> timedelta | None:
        if self.antwort is None or self.anfrage.zeit is None or self.antwort.zeit is None:
            return None
        return self.antwort.zeit - self.anfrage.zeit


@dataclass
class _Gruppe:
    paare: list[_Paar] = field(default_factory=list)
    ohne_anfrage: list[Telegramm] = field(default_factory=list)


def _paare(telegramme: list[Telegramm]) -> dict[tuple[str, str], _Gruppe]:
    """Je (Dienst, Grundart) die Anfrage-Antwort-Paare – die eine Stelle für Übersicht und D1."""
    gruppen: dict[tuple[str, str], _Gruppe] = {}
    offen: dict[tuple[str, str], list[_Paar]] = {}
    for telegramm in telegramme:
        art = _art(telegramm)
        if art is None:
            continue
        schluessel = (telegramm.dienst or "–", art[0])
        gruppe = gruppen.setdefault(schluessel, _Gruppe())
        if art[1] == ANFRAGE:
            paar = _Paar(telegramm)
            gruppe.paare.append(paar)
            offen.setdefault(schluessel, []).append(paar)
        elif offen.get(schluessel):
            offen[schluessel].pop().antwort = telegramm
        else:
            gruppe.ohne_anfrage.append(telegramm)
    return gruppen


@dataclass(frozen=True)
class KommZeile:
    """Übersicht je Dienst und Art."""

    dienst: str
    art: str
    anfragen: int
    antworten: int
    ohne_antwort: int
    ohne_anfrage: int
    median: timedelta | None
    maximum: timedelta | None


@dataclass(frozen=True)
class StatusTakt:
    """Status-Abfragen je Dienst: üblicher Takt, Lücken, Neustarts des Partners."""

    dienst: str
    anfragen: int
    takt: timedelta | None
    luecken: int
    neustarts: list[tuple[Telegramm, str, str]]  # (StatusAntwort, alt, neu)


@dataclass(frozen=True)
class Kommunikation:
    zeilen: list[KommZeile]
    status: list[StatusTakt]


def _status(
    telegramme: list[Telegramm],
) -> list[tuple[StatusTakt, list[tuple[Telegramm, timedelta]]]]:
    """Je Dienst Takt (Median der Abstände), Lücken (Telegramm, Abstand) und Neustarts."""
    anfragen: dict[str, list[Telegramm]] = {}
    antworten: dict[str, list[Telegramm]] = {}
    for t in telegramme:
        if t.art == "StatusAnfrage":
            anfragen.setdefault(t.dienst or "–", []).append(t)
        elif t.art == "StatusAntwort":
            antworten.setdefault(t.dienst or "–", []).append(t)
    ergebnis = []
    for dienst in sorted(anfragen.keys() | antworten.keys()):
        liste = anfragen.get(dienst, [])
        mit_zeit = [t for t in liste if t.zeit is not None]
        abstaende = [
            (b, b.zeit - a.zeit)
            for a, b in zip(mit_zeit, mit_zeit[1:], strict=False)
            if a.zeit and b.zeit
        ]
        takt = median([d for _, d in abstaende]) if len(abstaende) >= 2 else None
        luecken = [(t, d) for t, d in abstaende if takt is not None and d > takt * D4_LUECKE]
        neustarts: list[tuple[Telegramm, str, str]] = []
        juengster: tuple[datetime | None, str] | None = None
        for t in antworten.get(dienst, []):
            wert = _text(t, "StartDienstZst")
            if not wert:
                continue
            zeit = lies_zeit(wert)
            if juengster is None:
                juengster = (zeit, wert)
            elif _neuer(zeit, wert, juengster):
                neustarts.append((t, juengster[1], wert))
                juengster = (zeit, wert)
        ergebnis.append((StatusTakt(dienst, len(liste), takt, len(luecken), neustarts), luecken))
    return ergebnis


@dataclass(frozen=True)
class Neustart:
    """Neustart des Partners (D4), z. B. als Ursache für Folgefehler (E7)."""

    dienst: str
    zeit: datetime  # neuer StartDienstZst, sonst Empfang der StatusAntwort
    telegramm: Telegramm  # die StatusAntwort mit dem neuen Wert


def neustarts(telegramme: list[Telegramm]) -> list[Neustart]:
    """Alle Neustarts des Partners mit Zeitpunkt, je Dienst in Reihenfolge."""
    ergebnis = []
    for takt, _ in _status(telegramme):
        for antwort, _alt, neu in takt.neustarts:
            zeit = lies_zeit(neu) or antwort.zeit
            if zeit is not None:
                ergebnis.append(Neustart(takt.dienst, zeit, antwort))
    return ergebnis


def _neuer(zeit: datetime | None, wert: str, bisher: tuple[datetime | None, str]) -> bool:
    """Neuer Start, wenn später als der jüngste bekannte (ein älterer Wert ist kein Neustart)."""
    alt_zeit, alt_wert = bisher
    if (
        zeit is not None
        and alt_zeit is not None
        and (zeit.tzinfo is None) == (alt_zeit.tzinfo is None)
    ):
        return zeit > alt_zeit
    return wert != alt_wert


def kommunikation(telegramme: list[Telegramm]) -> Kommunikation:
    """Übersicht: je Dienst und Art Anfragen, Antworten, Antwortzeiten; Status-Takt je Dienst."""
    zeilen = []
    for (dienst, art), gruppe in sorted(_paare(telegramme).items()):
        dauern = [d for p in gruppe.paare if (d := p.dauer) is not None]
        zeilen.append(
            KommZeile(
                dienst=dienst,
                art=art,
                anfragen=len(gruppe.paare),
                antworten=sum(p.antwort is not None for p in gruppe.paare)
                + len(gruppe.ohne_anfrage),
                ohne_antwort=sum(p.antwort is None for p in gruppe.paare),
                ohne_anfrage=len(gruppe.ohne_anfrage),
                median=median(dauern) if dauern else None,
                maximum=max(dauern) if dauern else None,
            )
        )
    return Kommunikation(zeilen, [takt for takt, _ in _status(telegramme)])


def _sekunden(dauer: timedelta) -> str:
    return f"{dauer.total_seconds():.1f}".replace(".", ",")


def _pruefe_d1(telegramme: list[Telegramm], ende: datetime) -> list[Befund]:
    befunde = []
    for (dienst, art), gruppe in sorted(_paare(telegramme).items()):
        ohne = [p for p in gruppe.paare if p.antwort is None]
        if len(gruppe.paare) >= 2 and len(ohne) == len(gruppe.paare) and not gruppe.ohne_anfrage:
            erste = gruppe.paare[0].anfrage
            text = (
                f"Zu allen {len(ohne)} {art}{ANFRAGE} ({dienst}) fehlt die Antwort – "
                "vermutlich nicht mitgeschnitten"
            )
            befunde.append(Befund("D1", HINWEIS, text, erste.nummer, _zeile(erste)))
            continue
        for paar in gruppe.paare:
            anfrage = paar.anfrage
            if paar.antwort is None:
                if anfrage.zeit is not None and ende - anfrage.zeit >= D1_NACHLAUF:
                    text = (
                        f"Keine Antwort auf {art}{ANFRAGE} ({dienst}) um {ortszeit(anfrage.zeit)}"
                    )
                    befunde.append(Befund("D1", WARNUNG, text, anfrage.nummer, _zeile(anfrage)))
            elif (dauer := paar.dauer) is not None and dauer >= D1_LANGSAM:
                text = f"Antwort auf {art}{ANFRAGE} ({dienst}) nach {_sekunden(dauer)} s"
                befunde.append(
                    Befund("D1", HINWEIS, text, paar.antwort.nummer, _zeile(paar.antwort))
                )
    return befunde


def _naechster_abruf(telegramme: list[Telegramm], ab: int, dienst: str) -> Telegramm | None:
    return next(
        (t for t in telegramme[ab:] if t.art == "DatenAbrufenAnfrage" and t.dienst == dienst), None
    )


def _pruefe_d2_d3(telegramme: list[Telegramm], ende: datetime) -> list[Befund]:
    befunde = []
    for i, t in enumerate(telegramme):
        if t.zeit is None:
            continue
        dienst = t.dienst or "–"
        if t.art == "DatenBereitAnfrage":
            abruf = _naechster_abruf(telegramme, i + 1, t.dienst)
            if abruf is None or abruf.zeit is None:
                if ende - t.zeit >= D2_WARNUNG:
                    text = (
                        f"Nach DatenBereitAnfrage ({dienst}) um {ortszeit(t.zeit)} "
                        "folgt kein DatenAbrufen"
                    )
                    befunde.append(Befund("D2", WARNUNG, text, t.nummer, _zeile(t)))
                continue
            dauer = abruf.zeit - t.zeit
            if dauer >= D2_HINWEIS:
                schwere = WARNUNG if dauer >= D2_WARNUNG else HINWEIS
                text = (
                    f"DatenAbrufen erst {round(dauer.total_seconds())} s nach DatenBereitAnfrage "
                    f"({dienst}) um {ortszeit(t.zeit)}"
                )
                befunde.append(Befund("D2", schwere, text, t.nummer, _zeile(t)))
        elif t.art == "DatenAbrufenAntwort" and _text(t, "WeitereDaten") == "true":
            abruf = _naechster_abruf(telegramme, i + 1, t.dienst)
            if abruf is not None and abruf.zeit is not None and abruf.zeit - t.zeit <= D3_FRIST:
                continue
            if abruf is None and ende - t.zeit < D3_FRIST:
                continue
            nach = (
                f"erst nach {_sekunden(abruf.zeit - t.zeit)} s"
                if abruf is not None and abruf.zeit is not None
                else "kein"
            )
            text = f"WeitereDaten=true ({dienst}) um {ortszeit(t.zeit)}, aber {nach} weiterer Abruf"
            befunde.append(Befund("D3", WARNUNG, text, t.nummer, _zeile(t)))
    return befunde


def _pruefe_d4(telegramme: list[Telegramm]) -> list[Befund]:
    befunde = []
    for takt, luecken in _status(telegramme):
        for telegramm, abstand in luecken:
            if telegramm.zeit is None or takt.takt is None:
                continue
            text = (
                f"Lücke bei StatusAnfrage ({takt.dienst}): "
                f"{round(abstand.total_seconds())} s zwischen "
                f"{ortszeit(telegramm.zeit - abstand)} und {ortszeit(telegramm.zeit)} "
                f"(üblich {round(takt.takt.total_seconds())} s)"
            )
            befunde.append(Befund("D4", HINWEIS, text, telegramm.nummer, _zeile(telegramm)))
        for antwort, alt, neu in takt.neustarts:
            text = f"Partner neu gestartet ({takt.dienst}): StartDienstZst {alt} → {neu}"
            befunde.append(Befund("D4", HINWEIS, text, antwort.nummer, _zeile(antwort)))
    return befunde


def pruefe_kommunikation(telegramme: list[Telegramm]) -> list[Befund]:
    """D1–D4; nur wenn alle Telegramme eine Empfangszeit haben (sonst keine Reihenfolge in Zeit)."""
    if not telegramme or any(t.zeit is None for t in telegramme):
        return []
    ende = max(t.zeit for t in telegramme if t.zeit is not None)
    befunde = (
        _pruefe_d1(telegramme, ende) + _pruefe_d2_d3(telegramme, ende) + _pruefe_d4(telegramme)
    )
    return sorted(befunde, key=lambda b: (b.telegramm, b.regel))
