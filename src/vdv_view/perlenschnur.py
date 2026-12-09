"""Perlenschnur einer Fahrt: Halte in Fahrtreihenfolge mit allen Meldungen und Befunden.

Reihenfolge der Halte: nach Sollzeit (Ankunft, sonst Abfahrt). Halte ohne Sollzeit bleiben hinter
dem Halt, nach dem sie zuerst gemeldet wurden (jede IstFahrt nennt ihre Halte in
Fahrtreihenfolge). Teilmeldungen nennen oft nur einzelne Halte mit Lücken; eine reine
Einsortierung nach Meldungsreihenfolge wäre dann falsch. Kommt eine Haltestelle mehrfach in einer
Fahrt vor (Ringlinie), unterscheidet die Sollzeit die Halte. Ob die Sollzeiten selbst aufsteigen,
prüft später Regel C1 an den Komplettfahrten – nicht an dieser Darstellung.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from lxml import etree

from vdv_view.einlesen import Telegramm, lies_zeit
from vdv_view.fahrten import Fahrt, zeilenbereich
from vdv_view.pruefung import FEHLER, HINWEIS, SCHWEREN, WARNUNG, Befund, abfahrt_als_planzeit
from vdv_view.sollfahrten import SollFahrt, steig

# Perlenfarben in Anzeigereihenfolge (Legende, Spalten der Fahrtenliste)
ZUSTAENDE = ("real", "prognose", "soll", "hinweis", "warnung", "fehler")
# Echtzeit eines Halts unabhängig von Befunden (Grundlage der Echtzeit-Quote)
ECHTZEIT = ("real", "prognose", "soll")

# Größte Abweichung der Sollzeit, bei der ein mehrfach vorkommender Halt noch derselbe ist
GLEICHER_HALT = timedelta(minutes=30)


def _text(element: etree._Element, name: str) -> str:
    treffer = element.find("{*}" + name)
    return (treffer.text or "").strip() if treffer is not None else ""


def _zeit(element: etree._Element, name: str) -> datetime | None:
    """Zeit aus einem Unterelement; ohne Zeitzone gilt UTC (siehe Regel B4)."""
    wert = lies_zeit(_text(element, name))
    if wert is not None and wert.tzinfo is None:
        wert = wert.replace(tzinfo=UTC)
    return wert


@dataclass
class HaltMeldung:
    """Was eine einzelne Meldung (IstFahrt) über einen Halt sagt."""

    telegramm: int
    empfangen: datetime | None
    komplettfahrt: bool
    soll_an: datetime | None
    soll_ab: datetime | None
    prognose_an: datetime | None
    prognose_ab: datetime | None
    status_an: str
    status_ab: str
    merkmale: tuple[str, ...]  # z. B. Durchfahrt, Einsteigeverbot
    zeile: int
    steig: str = ""  # AbfahrtssteigText, sonst AnkunftssteigText

    @property
    def abfahrt_ist_plan(self) -> bool:
        """Die Abfahrt ist nur die eingesetzte Planzeit, der Bus war früher da (siehe pruefung)."""
        return abfahrt_als_planzeit(
            self.status_ab, self.prognose_ab, self.soll_ab, self.prognose_an, self.empfangen
        )


@dataclass
class Halt:
    """Ein Halt der Fahrt mit allen Meldungen (älteste zuerst) und Befunden."""

    halt_id: str
    name: str = ""
    meldungen: list[HaltMeldung] = field(default_factory=list)
    befunde: list[Befund] = field(default_factory=list)
    soll_steig: str = ""  # Steig laut REF-AUS, sofern vorhanden

    @property
    def letzte(self) -> HaltMeldung:
        return self.meldungen[-1]

    @property
    def steige(self) -> list[str]:
        """Geltender Steig nach jeder Meldung: Teilmeldungen (Komplettfahrt=false) ohne Steig lassen
        den zuvor gemeldeten gelten; nur eine Komplettfahrt ohne Steig nimmt ihn weg."""
        geltend, ergebnis = "", []
        for m in self.meldungen:
            if m.steig or m.komplettfahrt:
                geltend = m.steig
            ergebnis.append(geltend)
        return ergebnis

    @property
    def steig(self) -> str:
        """Zuletzt geltender Steig (leer, wenn keiner gemeldet ist)."""
        return self.steige[-1]

    @property
    def steig_alt(self) -> str:
        """Zuvor geltender, anderer Steig (Wechsel, C13), sonst leer."""
        steige = self.steige
        return next((s for s in reversed(steige[:-1]) if s and s != steige[-1]), "")

    def _letzter_wert(self, attribut: str) -> datetime | None:
        for meldung in reversed(self.meldungen):
            wert: datetime | None = getattr(meldung, attribut)
            if wert is not None:
                return wert
        return None

    @property
    def soll_an(self) -> datetime | None:
        return self._letzter_wert("soll_an")

    @property
    def soll_ab(self) -> datetime | None:
        return self._letzter_wert("soll_ab")

    @property
    def sollzeit(self) -> datetime | None:
        return self.soll_ab or self.soll_an

    @property
    def abweichung_minuten(self) -> int | None:
        """Abweichung der letzten Prognose von der Sollzeit (Abfahrt, sonst Ankunft). Ist die
        Abfahrt nur die eingesetzte Planzeit, zählt die Ankunft (sonst stünde dort +0 min)."""
        letzte = self.letzte
        paare = [(letzte.prognose_ab, self.soll_ab), (letzte.prognose_an, self.soll_an)]
        if letzte.abfahrt_ist_plan:
            paare.reverse()
        for prognose, soll in paare:
            if prognose is not None and soll is not None:
                return round((prognose - soll).total_seconds() / 60)
        return None

    @property
    def schwere(self) -> str:
        """Schwerster Befund am Halt ('' wenn keiner)."""
        for schwere in SCHWEREN:
            if any(b.schwere == schwere for b in self.befunde):
                return schwere
        return ""

    @property
    def echtzeit(self) -> str:
        """Was die letzte Meldung zum Halt liefert: real, prognose oder soll (ohne Befunde)."""
        letzte = self.letzte
        if "Real" in (letzte.status_an, letzte.status_ab):
            return "real"
        if letzte.prognose_an or letzte.prognose_ab:
            return "prognose"
        return "soll"

    @property
    def zustand(self) -> str:
        """Farbe der Perle: fehler, warnung, hinweis, sonst die Echtzeit (real, prognose, soll)."""
        schwere = self.schwere
        if schwere:
            return {FEHLER: "fehler", WARNUNG: "warnung", HINWEIS: "hinweis"}[schwere]
        return self.echtzeit


@dataclass
class Perlenschnur:
    """Alle Halte einer Fahrt in Fahrtreihenfolge."""

    fahrt: Fahrt
    halte: list[Halt]
    richtungstext: str
    fahrt_befunde: list[Befund]  # Befunde in der IstFahrt, aber außerhalb eines Halts


def _halt_meldung(
    nummer: int, empfangen: datetime | None, komplett: bool, halt: etree._Element
) -> HaltMeldung:
    merkmale = tuple(
        name
        for name in ("Durchfahrt", "Einsteigeverbot", "Aussteigeverbot", "FaelltAus")
        if _text(halt, name) == "true"
    )
    return HaltMeldung(
        telegramm=nummer,
        empfangen=empfangen,
        komplettfahrt=komplett,
        soll_an=_zeit(halt, "Ankunftszeit"),
        soll_ab=_zeit(halt, "Abfahrtszeit"),
        prognose_an=_zeit(halt, "IstAnkunftPrognose"),
        prognose_ab=_zeit(halt, "IstAbfahrtPrognose"),
        status_an=_text(halt, "IstAnkunftPrognoseStatus"),
        status_ab=_text(halt, "IstAbfahrtPrognoseStatus"),
        merkmale=merkmale,
        zeile=zeilenbereich(halt)[0],
        steig=steig(halt),
    )


def _passender_halt(
    halte: list[Halt], halt_id: str, meldung: HaltMeldung, belegt: set[int]
) -> Halt | None:
    """Bekannten Halt zur Meldung suchen (gleiche HaltID, nächstgelegene Sollzeit)."""
    sollzeit = meldung.soll_ab or meldung.soll_an
    kandidaten = [h for h in halte if h.halt_id == halt_id and id(h) not in belegt]
    if sollzeit is not None:
        mit_zeit = [h for h in kandidaten if h.sollzeit is not None]
        if mit_zeit:
            bester = min(mit_zeit, key=lambda h: abs(h.sollzeit - sollzeit))  # type: ignore[operator]
            if abs(bester.sollzeit - sollzeit) <= GLEICHER_HALT:  # type: ignore[operator]
                return bester
            kandidaten = [h for h in kandidaten if h.sollzeit is None]
    return kandidaten[0] if kandidaten else None


def _nach_sollzeit(halte: list[Halt]) -> list[Halt]:
    """Stabil nach Sollzeit sortieren; Halte ohne Sollzeit erben die ihres Vorgängers."""
    bekannte = [h.soll_an or h.soll_ab for h in halte]
    vorherige = next((z for z in bekannte if z is not None), None)
    schluessel: list[datetime | None] = []
    for zeit in bekannte:
        vorherige = zeit or vorherige
        schluessel.append(vorherige)
    if vorherige is None:  # keine einzige Sollzeit: Meldungsreihenfolge
        return halte
    reihenfolge = sorted(range(len(halte)), key=lambda i: (schluessel[i], i))
    return [halte[i] for i in reihenfolge]


def baue_perlenschnur(
    fahrt: Fahrt,
    telegramme: list[Telegramm],
    namen: Mapping[str, str] | None = None,
    soll: SollFahrt | None = None,
) -> Perlenschnur:
    """Halte und Meldungen der Fahrt zusammenführen; Befunde den Halten zuordnen.

    Halte ohne gesendeten Namen bekommen ihn aus `namen` (Mitschnitt, Haltestellenliste); mit der
    Soll-Fahrt aus REF-AUS (`soll`) auch den Soll-Steig.
    """
    halte: list[Halt] = []
    zeit_je_nummer = {t.nummer: t.zeit for t in telegramme}
    bereiche: dict[int, list[tuple[int, int, Halt]]] = {}
    richtungstext = ""
    for nummer, ist_fahrt in fahrt.ist_fahrten:
        richtungstext = _text(ist_fahrt, "RichtungsText") or richtungstext
        komplett = _text(ist_fahrt, "Komplettfahrt") == "true"
        belegt: set[int] = set()
        reihe: list[Halt] = []  # Halte dieser Meldung in ihrer Reihenfolge
        neue: list[tuple[int, Halt]] = []  # (Position in reihe, Halt) noch einzusortieren
        for element in ist_fahrt.iter("{*}IstHalt"):
            halt_id = _text(element, "HaltID")
            meldung = _halt_meldung(nummer, zeit_je_nummer.get(nummer), komplett, element)
            halt = _passender_halt(halte, halt_id, meldung, belegt)
            if halt is None:
                halt = Halt(halt_id)
                neue.append((len(reihe), halt))
            belegt.add(id(halt))
            halt.meldungen.append(meldung)
            halt.name = _text(element, "HaltestellenName") or halt.name
            reihe.append(halt)
            bereiche.setdefault(nummer, []).append((*zeilenbereich(element), halt))
        for position, halt in neue:
            if position > 0:
                halte.insert(halte.index(reihe[position - 1]) + 1, halt)
                continue
            nachfolger = next((h for h in reihe[1:] if h in halte), None)
            halte.insert(halte.index(nachfolger) if nachfolger else len(halte), halt)
    halte = _nach_sollzeit(halte)
    for halt in halte:
        halt.name = halt.name or (namen or {}).get(halt.halt_id, "")
        soll_halt = soll.halt(halt.halt_id, halt.sollzeit) if soll else None
        halt.soll_steig = soll_halt.steig if soll_halt else ""
    fahrt_befunde = []
    for befund in fahrt.befunde:
        treffer = next(
            (h for a, e, h in bereiche.get(befund.telegramm, []) if a <= befund.zeile <= e), None
        )
        if treffer is None:
            fahrt_befunde.append(befund)
        else:
            treffer.befunde.append(befund)
    return Perlenschnur(fahrt, halte, richtungstext, fahrt_befunde)


def zaehle_zustaende(fahrten: list[Fahrt], telegramme: list[Telegramm]) -> None:
    """Je Fahrt die Halte je Perlenfarbe und je Echtzeit zählen (wie die Perlenschnur)."""
    for fahrt in fahrten:
        halte = baue_perlenschnur(fahrt, telegramme).halte
        fahrt.zustaende = {z: sum(h.zustand == z for h in halte) for z in ZUSTAENDE}
        fahrt.echtzeit = {e: sum(h.echtzeit == e for h in halte) for e in ECHTZEIT}


def beschreibe(perlenschnur: Perlenschnur) -> str:
    """Deterministischer Text der Perlenschnur (für Snapshots und Gegenrechnung)."""

    def uhr(wert: datetime | None) -> str:
        return wert.astimezone(UTC).strftime("%H:%M") if wert else "--:--"

    f = perlenschnur.fahrt
    zeilen = [
        f"Fahrt {f.linie} {f.richtung} {f.fahrt} {f.betriebstag} → {perlenschnur.richtungstext}"
    ]
    for nr, halt in enumerate(perlenschnur.halte, 1):
        letzte = halt.letzte
        abweichung = halt.abweichung_minuten
        zeilen.append(
            f"{nr:>2} {halt.halt_id} {halt.name or '–'}"
            f" | Soll {uhr(halt.soll_an)}/{uhr(halt.soll_ab)}"
            f" | Prognose {uhr(letzte.prognose_an)}/{uhr(letzte.prognose_ab)}"
            f" {letzte.status_an or '–'}/{letzte.status_ab or '–'}"
            f" | {'–' if abweichung is None else f'{abweichung:+d}'} min"
            f" | {len(halt.meldungen)} Meldungen | {halt.zustand}"
            + "".join(f" | {b.schwere} {b.regel}" for b in halt.befunde)
        )
    zeilen += [f"Fahrt-Befund: {b.schwere} {b.regel} {b.text}" for b in perlenschnur.fahrt_befunde]
    return "\n".join(zeilen) + "\n"
