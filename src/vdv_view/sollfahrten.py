"""REF-AUS (Soll-Fahrplan, VDV 454): Soll-Fahrten lesen und mit den Ist-Fahrten abgleichen (C10).

REF-AUS liefert je Linie und Richtung einen `Linienfahrplan` mit `SollFahrt`en und `SollHalt`en
(Sollzeiten, Steig). Der Abgleich läuft nur, wenn der Mitschnitt REF-AUS enthält, und nur für die
Betriebstage, für die REF-AUS vorliegt. Ist-Fahrten ohne Soll-Fahrt werden nur innerhalb des
Zeitfensters der REF-AUS (frühester bis spätester Start ihrer Soll-Fahrten) als fehlend gemeldet.
Kapitel siehe docs/pruefregeln.md.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from lxml import etree

from vdv_view.einlesen import Telegramm, lies_zeit
from vdv_view.fahrten import Fahrt
from vdv_view.pruefung import HINWEIS, WARNUNG, Befund

# Eine Soll-Fahrt gilt als „nie gemeldet“, wenn der Mitschnitt so lange nach ihrem Start läuft
C10_NACHLAUF = timedelta(minutes=10)


def _text(element: etree._Element, pfad: str) -> str:
    treffer = element.find("/".join("{*}" + teil for teil in pfad.split("/")))
    return (treffer.text or "").strip() if treffer is not None else ""


def _zeile(element: etree._Element | None) -> int:
    zeile = element.sourceline if element is not None else None
    return zeile if isinstance(zeile, int) else 0


def steig(halt: etree._Element) -> str:
    """Steig eines Soll- oder Ist-Halts: Abfahrtssteig, sonst Ankunftssteig."""
    return _text(halt, "AbfahrtssteigText") or _text(halt, "AnkunftssteigText")


@dataclass(frozen=True)
class SollHalt:
    halt_id: str
    name: str
    an: datetime | None
    ab: datetime | None
    steig: str

    @property
    def zeit(self) -> datetime | None:
        return self.ab or self.an


@dataclass
class SollFahrt:
    fahrt: str
    betriebstag: str
    linie: str
    richtung: str
    telegramm: int
    zeile: int
    halte: list[SollHalt] = field(default_factory=list)

    @property
    def schluessel(self) -> str:
        """Wie fahrten.fahrt_schluessel bei vorhandener FahrtID."""
        return f"{self.fahrt}|{self.betriebstag}"

    @property
    def start(self) -> datetime | None:
        return next((h.zeit for h in self.halte if h.zeit is not None), None)

    def halt(self, halt_id: str, zeit: datetime | None) -> SollHalt | None:
        """Soll-Halt mit dieser HaltID, bei mehreren (Ringlinie) der zeitlich nächste."""
        kandidaten = [h for h in self.halte if h.halt_id == halt_id]
        if zeit is not None and len(kandidaten) > 1:
            mit_zeit = [h for h in kandidaten if h.zeit is not None]
            if mit_zeit:
                return min(mit_zeit, key=lambda h: abs(h.zeit - zeit))  # type: ignore[operator]
        return kandidaten[0] if kandidaten else None


def sammle_sollfahrten(telegramme: list[Telegramm]) -> dict[str, SollFahrt]:
    """Alle SollFahrten nach Schlüssel (Fahrt|Betriebstag); eine spätere Lieferung ersetzt."""
    ergebnis: dict[str, SollFahrt] = {}
    for telegramm in telegramme:
        if telegramm.wurzel is None:
            continue
        for plan in telegramm.wurzel.iter("{*}Linienfahrplan"):
            linie = _text(plan, "LinienText") or _text(plan, "LinienID")
            richtung = _text(plan, "RichtungsID")
            for element in plan.iter("{*}SollFahrt"):
                soll = SollFahrt(
                    fahrt=_text(element, "FahrtID/FahrtBezeichner"),
                    betriebstag=_text(element, "FahrtID/Betriebstag"),
                    linie=linie,
                    richtung=richtung,
                    telegramm=telegramm.nummer,
                    zeile=_zeile(element),
                )
                for halt in element.iter("{*}SollHalt"):
                    soll.halte.append(
                        SollHalt(
                            halt_id=_text(halt, "HaltID"),
                            name=_text(halt, "HaltestellenName"),
                            an=lies_zeit(_text(halt, "Ankunftszeit")),
                            ab=lies_zeit(_text(halt, "Abfahrtszeit")),
                            steig=steig(halt),
                        )
                    )
                if soll.fahrt:
                    ergebnis[soll.schluessel] = soll
    return ergebnis


def _uhrzeit(wert: datetime | None) -> str:
    if wert is None:
        return "–"
    return wert.isoformat(timespec="seconds").split("T", 1)[1].replace("+00:00", "Z")


def _wer(halt_id: str, name: str) -> str:
    return f"Halt {halt_id}" + (f" ({name})" if name else "")


def _vergleichbar(a: datetime, b: datetime) -> bool:
    return (a.tzinfo is None) == (b.tzinfo is None)


def _pruefe_halte(fahrt: Fahrt, soll: SollFahrt) -> list[Befund]:
    """Halte und Sollzeiten der Ist-Meldungen gegen die Soll-Fahrt (je Abweichung einmal)."""
    befunde: list[Befund] = []
    ids = {h.halt_id for h in soll.halte}
    gemeldet: set[tuple[str, str]] = set()
    erledigt: set[tuple[str, ...]] = set()
    for nummer, ist_fahrt in fahrt.ist_fahrten:
        for halt in ist_fahrt.iter("{*}IstHalt"):
            halt_id = _text(halt, "HaltID")
            name = _text(halt, "HaltestellenName")
            if halt_id not in ids:
                if ("extra", halt_id) not in erledigt:
                    erledigt.add(("extra", halt_id))
                    text = (
                        f"{_wer(halt_id, name)} nicht in der Soll-Fahrt (REF-AUS) – "
                        f"Fahrt {fahrt.fahrt}"
                    )
                    befunde.append(
                        Befund(
                            "C10",
                            WARNUNG,
                            text,
                            nummer,
                            _zeile(halt),
                            objekt_typ="Halt",
                            objekt=halt_id,
                        )
                    )
                continue
            for art, feld in (("Abfahrt", "Abfahrtszeit"), ("Ankunft", "Ankunftszeit")):
                element = halt.find("{*}" + feld)
                zeit = lies_zeit(_text(halt, feld))
                if zeit is None:
                    continue
                soll_halt = soll.halt(halt_id, zeit)
                if soll_halt is None:
                    continue
                gemeldet.add((halt_id, _uhrzeit(soll_halt.zeit)))
                soll_zeit = soll_halt.ab if art == "Abfahrt" else soll_halt.an
                if soll_zeit is None or not _vergleichbar(zeit, soll_zeit) or zeit == soll_zeit:
                    continue
                schluessel = ("zeit", halt_id, art, _uhrzeit(zeit))
                if schluessel in erledigt:
                    continue
                erledigt.add(schluessel)
                text = (
                    f"Sollzeit weicht von REF-AUS ab: {name or halt_id} {art} {_uhrzeit(zeit)}, "
                    f"REF-AUS {_uhrzeit(soll_zeit)} – Fahrt {fahrt.fahrt}"
                )
                befunde.append(Befund("C10", WARNUNG, text, nummer, _zeile(element)))
                break  # je Halt und Meldung eine Zeitabweichung genügt
    nummer, ist_fahrt = fahrt.ist_fahrten[-1]
    for soll_halt in soll.halte:
        if (soll_halt.halt_id, _uhrzeit(soll_halt.zeit)) not in gemeldet:
            text = (
                f"{_wer(soll_halt.halt_id, soll_halt.name)} aus REF-AUS nie gemeldet – "
                f"Fahrt {fahrt.fahrt}"
            )
            befunde.append(Befund("C10", HINWEIS, text, nummer, _zeile(ist_fahrt)))
    return befunde


def _zeitfenster(sollfahrten: dict[str, SollFahrt]) -> dict[str, tuple[datetime, datetime]]:
    """Je Betriebstag frühester und spätester Start der Soll-Fahrten aus REF-AUS.

    Das Fenster folgt dem Inhalt der REF-AUS, nicht ihrem Empfangszeitpunkt: wann und für welchen
    Zeitraum ein Datenlieferant REF-AUS schickt, ist je Anbindung verschieden.
    """
    starts: dict[str, list[datetime]] = defaultdict(list)
    for soll in sollfahrten.values():
        if soll.start is not None:
            starts[soll.betriebstag].append(soll.start)
    fenster: dict[str, tuple[datetime, datetime]] = {}
    for tag, zeiten in starts.items():
        einheitlich = [z for z in zeiten if _vergleichbar(z, zeiten[0])]
        fenster[tag] = (min(einheitlich), max(einheitlich))
    return fenster


def fenstertext(fenster: tuple[datetime, datetime]) -> str:
    """„04:05–23:50“, über Mitternacht mit Datum: „09.12. 04:05–10.12. 00:10“."""
    von, bis = fenster
    if von.date() == bis.date():
        return f"{von:%H:%M}–{bis:%H:%M}"
    return f"{von:%d.%m. %H:%M}–{bis:%d.%m. %H:%M}"


def _ist_start(fahrt: Fahrt) -> datetime | None:
    """Start der Ist-Fahrt: Startzeit aus FahrtStartEnde, sonst erste Zeit eines Ist-Halts."""
    for _, ist_fahrt in fahrt.ist_fahrten:
        zeit = lies_zeit(_text(ist_fahrt, "FahrtRef/FahrtStartEnde/Startzeit"))
        if zeit is not None:
            return zeit
    for _, ist_fahrt in fahrt.ist_fahrten:
        for halt in ist_fahrt.iter("{*}IstHalt"):
            zeit = lies_zeit(_text(halt, "Abfahrtszeit")) or lies_zeit(_text(halt, "Ankunftszeit"))
            if zeit is not None:
                return zeit
    return None


def _im_fenster(start: datetime | None, fenster: tuple[datetime, datetime] | None) -> bool:
    """Unbekannter Start oder unvergleichbare Zeiten zählen als „im Fenster“ (wie bisher)."""
    if start is None or fenster is None or not _vergleichbar(start, fenster[0]):
        return True
    return fenster[0] <= start <= fenster[1]


def pruefe_soll_ist(
    fahrten: list[Fahrt],
    sollfahrten: dict[str, SollFahrt],
    anfang: datetime | None,
    ende: datetime | None,
) -> list[Befund]:
    """C10: Ist ohne Soll (außer Zusatzfahrt), Soll ohne Ist, abweichende Halte und Sollzeiten."""
    if not sollfahrten:
        return []
    tage = sorted({s.betriebstag for s in sollfahrten.values()})
    befunde: list[Befund] = []
    ohne_ref: dict[str, list[Fahrt]] = defaultdict(list)
    ausserhalb: dict[str, list[Fahrt]] = defaultdict(list)
    fenster = _zeitfenster(sollfahrten)
    gemeldet = set()
    for fahrt in fahrten:
        if not fahrt.ist_fahrten:
            continue
        soll = sollfahrten.get(fahrt.schluessel)
        if soll is not None:
            gemeldet.add(soll.schluessel)
            befunde += _pruefe_halte(fahrt, soll)
            continue
        if fahrt.zusatzfahrt:
            continue
        if fahrt.betriebstag not in tage:
            ohne_ref[fahrt.betriebstag].append(fahrt)
            continue
        if not _im_fenster(_ist_start(fahrt), fenster.get(fahrt.betriebstag)):
            ausserhalb[fahrt.betriebstag].append(fahrt)
            continue
        nummer, ist_fahrt = fahrt.ist_fahrten[0]
        text = (
            f"Ist-Fahrt {fahrt.fahrt} ({fahrt.betriebstag}) fehlt in REF-AUS – "
            "keine Soll-Fahrt dazu"
        )
        befunde.append(Befund("C10", WARNUNG, text, nummer, _zeile(ist_fahrt)))
    for tag, liste in sorted(ohne_ref.items()):
        nummer, ist_fahrt = liste[0].ist_fahrten[0]
        anzahl = f"{len(liste)} Ist-Fahrt{'en' if len(liste) != 1 else ''}"
        text = (
            f"{anzahl} vom Betriebstag {tag} ohne REF-AUS-Daten (REF-AUS liegt nur für "
            f"{', '.join(tage)} vor) – nicht abgleichbar"
        )
        befunde.append(Befund("C10", HINWEIS, text, nummer, _zeile(ist_fahrt)))
    for tag, liste in sorted(ausserhalb.items()):
        nummer, ist_fahrt = liste[0].ist_fahrten[0]
        anzahl = f"{len(liste)} Ist-Fahrt{'en' if len(liste) != 1 else ''}"
        text = (
            f"{anzahl} vom Betriebstag {tag} {'starten' if len(liste) != 1 else 'startet'} "
            f"außerhalb des Zeitfensters der REF-AUS ({fenstertext(fenster[tag])}) – "
            "nicht abgleichbar"
        )
        befunde.append(Befund("C10", HINWEIS, text, nummer, _zeile(ist_fahrt)))
    if anfang is None or ende is None:
        return befunde
    for soll in sorted(sollfahrten.values(), key=lambda s: (s.start or ende, s.fahrt)):
        start = soll.start
        if soll.schluessel in gemeldet or start is None or not _vergleichbar(start, ende):
            continue
        if start < anfang or start + C10_NACHLAUF > ende:
            continue  # Start liegt außerhalb des Mitschnitts: nicht beurteilbar
        text = (
            f"Soll-Fahrt {soll.fahrt} ({soll.betriebstag}, Linie {soll.linie}, ab "
            f"{start.strftime('%H:%M')}) wurde nie als Ist-Fahrt gemeldet"
        )
        befunde.append(Befund("C10", WARNUNG, text, soll.telegramm, soll.zeile))
    return befunde
