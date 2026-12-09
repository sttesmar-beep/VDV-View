"""Stufe c, Teil 2: Plausibilität über alle Meldungen einer Fahrt (C4–C11, C13–C15).

C1–C3 prüfen jede Meldung für sich (siehe pruefung.py). Die Regeln hier vergleichen die Meldungen
einer Fahrt in zeitlicher Reihenfolge. Regeltexte sind eigene Zusammenfassungen; Kapitel siehe
docs/pruefregeln.md.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from datetime import datetime, timedelta

from lxml import etree

from vdv_view.einlesen import Telegramm
from vdv_view.fahrten import Fahrt
from vdv_view.perlenschnur import Halt, HaltMeldung, baue_perlenschnur
from vdv_view.pruefung import FEHLER, HINWEIS, WARNUNG, Befund
from vdv_view.sollfahrten import SollFahrt

# C8: Fahrt gilt als verstummt, wenn die letzte Meldung so lange vor dem geplanten Ende kam …
C8_STILLE = timedelta(minutes=10)
# … und der Mitschnitt mindestens so lange über das geplante Ende hinaus läuft.
C8_NACHLAUF = timedelta(minutes=15)

_START_ENDE = ("StartHaltID", "Startzeit", "EndHaltID", "Endzeit")


def _kind(element: etree._Element, pfad: str) -> etree._Element | None:
    return element.find("/".join("{*}" + teil for teil in pfad.split("/")))


def _text(element: etree._Element, pfad: str) -> str | None:
    """Text eines Unterelements; None, wenn es fehlt."""
    treffer = _kind(element, pfad)
    return None if treffer is None else (treffer.text or "").strip()


def _zeile(element: etree._Element | None) -> int:
    zeile = element.sourceline if element is not None else None
    return zeile if isinstance(zeile, int) else 0


def _uhrzeit(wert: datetime | None) -> str:
    """Uhrzeit mit Zeitzone, z. B. 15:51:06+01:00 (wie in den Befundtexten von C1–C3)."""
    if wert is None:
        return "–"
    text = wert.isoformat(timespec="seconds")
    return text.split("T", 1)[1].replace("+00:00", "Z")


def _ortszeit(wert: datetime | None) -> str:
    """Uhrzeit in Ortszeit des Rechners, z. B. 14:43:46 (sonst mischt C8 Zeitzonen)."""
    if wert is None:
        return "–"
    return wert.astimezone().strftime("%H:%M:%S")


def _pruefe_start_ende(fahrt: Fahrt) -> list[Befund]:
    """C4: FahrtStartEnde ändert sich nach der ersten Meldung nicht."""
    befunde = []
    erstes: dict[str, str] | None = None
    for nummer, ist_fahrt in fahrt.ist_fahrten:
        element = _kind(ist_fahrt, "FahrtRef/FahrtStartEnde")
        if element is None:
            continue
        werte = {feld: _text(element, feld) or "" for feld in _START_ENDE}
        if erstes is None:
            erstes = werte
            continue
        aenderungen = [
            f"{f} {erstes[f] or '–'} → {werte[f] or '–'}"
            for f in _START_ENDE
            if werte[f] != erstes[f]
        ]
        if aenderungen:
            text = "FahrtStartEnde geändert: " + ", ".join(aenderungen)
            befunde.append(Befund("C4", FEHLER, text, nummer, _zeile(element)))
            erstes = werte  # jede Änderung nur einmal melden
    return befunde


def _pruefe_kennzeichen(fahrt: Fahrt) -> list[Befund]:
    """C5: FaelltAus nur per Komplettfahrt zurücknehmen; C6: Zusatzfahrt bleibt gleich."""
    befunde = []
    faellt_aus: str | None = None
    zusatz: str | None = None
    for nummer, ist_fahrt in fahrt.ist_fahrten:
        komplett = _text(ist_fahrt, "Komplettfahrt") == "true"
        element = _kind(ist_fahrt, "FaelltAus")
        if element is not None:
            wert = (element.text or "").strip()
            if faellt_aus == "true" and wert == "false" and not komplett:
                text = (
                    "FaelltAus von true auf false zurückgesetzt, aber nicht in einer Komplettfahrt"
                )
                befunde.append(Befund("C5", WARNUNG, text, nummer, _zeile(element)))
            faellt_aus = wert
        element = _kind(ist_fahrt, "Zusatzfahrt")
        if element is not None:
            wert = (element.text or "").strip()
            if zusatz is not None and wert != zusatz:
                text = f"Zusatzfahrt nach der Erstmeldung geändert: {zusatz} → {wert}"
                befunde.append(Befund("C6", WARNUNG, text, nummer, _zeile(element)))
            zusatz = wert
    return befunde


def _pruefe_real(halte: list[Halt]) -> list[Befund]:
    """C7: Eine Zeit mit Status Real ändert sich später nicht (Komplettfahrt: Hinweis)."""
    befunde = []
    for halt in halte:
        name = halt.name or halt.halt_id
        for art, wort in (("an", "Ankunft"), ("ab", "Abfahrt")):
            real: datetime | None = None
            for meldung in halt.meldungen:
                zeit: datetime | None = getattr(meldung, f"prognose_{art}")
                status: str = getattr(meldung, f"status_{art}")
                if real is not None and zeit is not None and zeit != real:
                    schwere = HINWEIS if meldung.komplettfahrt else WARNUNG
                    text = (
                        f"Ist-Zeit (Real) nachträglich geändert: {wort} {name} "
                        f"{_uhrzeit(real)} → {_uhrzeit(zeit)}"
                    )
                    befunde.append(Befund("C7", schwere, text, meldung.telegramm, meldung.zeile))
                    real = None
                if status == "Real" and zeit is not None:
                    real = zeit
    return befunde


def _pruefe_bis_zum_ende(
    fahrt: Fahrt, halte: list[Halt], mitschnitt_ende: datetime | None
) -> list[Befund]:
    """C8: Eine gemeldete Fahrt wird bis zum Ende gemeldet (Hinweis)."""
    if mitschnitt_ende is None or fahrt.letzte is None or not fahrt.ist_fahrten:
        return []
    if not halte:
        return []
    ende = halte[-1].soll_an or halte[-1].soll_ab
    if ende is None or ende + C8_NACHLAUF > mitschnitt_ende:
        return []
    stille = ende - fahrt.letzte
    if stille < C8_STILLE:
        return []
    nummer, ist_fahrt = fahrt.ist_fahrten[-1]
    text = (
        f"Fahrt verstummt {round(stille.total_seconds() / 60)} min vor dem geplanten Ende "
        f"({halte[-1].name or halte[-1].halt_id} {_ortszeit(ende)}); letzte Meldung "
        f"{_ortszeit(fahrt.letzte)}, Mitschnitt läuft bis {_ortszeit(mitschnitt_ende)} (Ortszeit)"
    )
    return [Befund("C8", HINWEIS, text, nummer, _zeile(ist_fahrt))]


# C11: Status, mit denen ein vergangener Halt abgeschlossen ist (Geschaetzt: ohne Stopp vorbei)
C11_ERLEDIGT = ("Real", "Geschaetzt")
C14_ERFOLGT = C11_ERLEDIGT  # Zeiten erreichter Halte; PrognoseMoeglich betrifft sie nicht


def _pruefe_vorbei_ohne_real(halte: list[Halt]) -> list[Befund]:
    """C11: Ein Halt vor dem letzten Halt mit Real-Zeit ist selbst Real oder Geschaetzt gemeldet
    worden (Hinweis) – sonst übersprungen, Ortung verpasst oder nicht nachgemeldet."""

    def erledigt(nummer: int) -> bool:
        return any(
            status in C11_ERLEDIGT
            for m in halte[nummer].meldungen
            for status in (m.status_an, m.status_ab)
        )

    mit_real = [
        i
        for i, h in enumerate(halte)
        if any("Real" in (m.status_an, m.status_ab) for m in h.meldungen)
    ]
    if not mit_real:
        return []
    spaeter = halte[mit_real[-1]]
    befunde = []
    for i, h in enumerate(halte[: mit_real[-1]]):
        letzte = h.letzte
        if erledigt(i) or {"Durchfahrt", "FaelltAus"} & set(letzte.merkmale):
            continue
        status = letzte.status_ab or letzte.status_an or "ohne Status"
        text = (
            f"Halt {h.name or h.halt_id} ist vorbei (später Halt {spaeter.name or spaeter.halt_id} "
            f"Real), wurde aber nie als Real oder Geschaetzt gemeldet – zuletzt {status}"
        )
        befunde.append(Befund("C11", HINWEIS, text, letzte.telegramm, letzte.zeile))
    return befunde


# C15: Spielraum, um den die Ankunft am nächsten Halt vor der Abfahrt am vorigen liegen darf
C15_SPIELRAUM = timedelta(seconds=30)


def _minuten_sekunden(dauer: timedelta) -> str:
    sekunden = round(dauer.total_seconds())
    return f"{sekunden // 60}:{sekunden % 60:02d}"


def _letzte_erreicht(halt: Halt, art: str) -> tuple[datetime, HaltMeldung] | None:
    """Letzte Ist-Zeit (Real/Geschaetzt) für Ankunft ('an') oder Abfahrt ('ab') am Halt."""
    for meldung in reversed(halt.meldungen):
        zeit: datetime | None = getattr(meldung, f"prognose_{art}")
        if zeit is not None and getattr(meldung, f"status_{art}") in C11_ERLEDIGT:
            return zeit, meldung
    return None


def _pruefe_vor_abfahrt_weg(halte: list[Halt]) -> list[Befund]:
    """C15: Die Ist-Ankunft am nächsten Halt liegt vor der Ist-Abfahrt am vorigen (Warnung, je
    Fahrt einmal mit der größten Lücke) – die gemeldete Abfahrt kann nicht stimmen."""
    treffer = []
    for vorher, nachher in zip(halte, halte[1:], strict=False):
        ab, an = _letzte_erreicht(vorher, "ab"), _letzte_erreicht(nachher, "an")
        if ab is not None and an is not None and ab[0] - an[0] > C15_SPIELRAUM:
            treffer.append((ab[0] - an[0], vorher, ab[0], nachher, an))
    if not treffer:
        return []
    _, vorher, ab_zeit, nachher, (an_zeit, meldung) = max(treffer, key=lambda t: t[0])
    soll_an = nachher.soll_an or nachher.soll_ab
    frueh = (
        f"{_minuten_sekunden(soll_an - an_zeit)} min vor Plan "
        if soll_an is not None and soll_an > an_zeit
        else ""
    )
    plan = ab_zeit == vorher.soll_ab
    text = (
        f"Bus {frueh}an {nachher.name or nachher.halt_id} ({_ortszeit(an_zeit)}), Abfahrt "
        f"{vorher.name or vorher.halt_id} als {_ortszeit(ab_zeit)}"
        f"{' (Planzeit)' if plan else ''} gemeldet – "
        + ("Fahrgäste nach Plan verpassen den Bus" if plan else "die Abfahrt kann nicht stimmen")
        + f"; an {len(treffer)} Halt{'en' if len(treffer) > 1 else ''}"
    )
    return [Befund("C15", WARNUNG, text, meldung.telegramm, meldung.zeile)]


def _pruefe_prognose_moeglich(fahrt: Fahrt) -> list[Befund]:
    """C14: PrognoseMoeglich=false, aber die Meldung enthält Prognosezeiten für noch nicht erreichte
    Halte (Status weder Real noch Geschaetzt; Hinweis, je Fahrt einmal an der ersten solchen
    Meldung, mit Anzahl)."""
    treffer = []
    for nummer, ist_fahrt in fahrt.ist_fahrten:
        element = _kind(ist_fahrt, "PrognoseMoeglich")
        if element is None or (element.text or "").strip() != "false":
            continue
        if any(
            _text(halt, f"Ist{art}Prognose")
            and _text(halt, f"Ist{art}PrognoseStatus") not in C14_ERFOLGT
            for halt in ist_fahrt.iterfind("{*}IstHalt")
            for art in ("Ankunft", "Abfahrt")
        ):
            treffer.append((nummer, _zeile(element)))
    if not treffer:
        return []
    anzahl = f"{len(treffer)} Meldung{'en' if len(treffer) > 1 else ''}"
    text = f"PrognoseMoeglich=false, aber Prognose gesendet ({anzahl}) – Fahrt {fahrt.fahrt}"
    return [Befund("C14", HINWEIS, text, *treffer[0])]


def _pruefe_steig(fahrt: Fahrt, halte: list[Halt]) -> list[Befund]:
    """C13: Steigwechsel zwischen zwei Meldungen (Hinweis), Steig fehlt in einer Komplettfahrt nach
    einer Meldung mit Steig (Warnung), gemeldeter Steig anders als der Soll-Steig aus REF-AUS
    (Hinweis, je Wert einmal). Teilmeldungen ohne Steig lassen den alten gelten (`Halt.steige`).
    """
    befunde = []
    for halt in halte:
        name = halt.name or halt.halt_id
        abweichend: set[str] = set()
        vorher = ""
        for m, geltend in zip(halt.meldungen, halt.steige, strict=True):
            gemeldet = f"gemeldet {_ortszeit(m.empfangen)}" if m.empfangen else "ohne Zeit"
            if vorher and geltend != vorher:
                if geltend:
                    text = (
                        f"Steigwechsel {name}: {vorher} → {geltend} ({gemeldet}) – "
                        f"Fahrt {fahrt.fahrt}"
                    )
                    befunde.append(Befund("C13", HINWEIS, text, m.telegramm, m.zeile))
                else:
                    text = (
                        f"Steig fehlt plötzlich: {name}, zuvor {vorher} ({gemeldet}) – "
                        f"Fahrt {fahrt.fahrt}"
                    )
                    befunde.append(Befund("C13", WARNUNG, text, m.telegramm, m.zeile))
            soll_abweichung = halt.soll_steig and geltend and geltend != halt.soll_steig
            if soll_abweichung and geltend not in abweichend:
                abweichend.add(geltend)
                text = (
                    f"Steig weicht vom Soll (REF-AUS) ab: {name} Soll {halt.soll_steig}, "
                    f"gemeldet {geltend} – Fahrt {fahrt.fahrt}"
                )
                befunde.append(Befund("C13", HINWEIS, text, m.telegramm, m.zeile))
            vorher = geltend
    return befunde


def _pruefe_doppelte_fahrten(
    fahrten: list[Fahrt], sollfahrten: Mapping[str, SollFahrt]
) -> list[Befund]:
    """C9: Je Soll-Fahrt höchstens eine Ist-Fahrt – ersatzweise über Linie, Start und Ende (Halt und
    Zeit); gleicher Start mit anderem Ende ist eine Linienvariante, keine Doppelung.

    Hat jede der Ist-Fahrten ihre eigene Soll-Fahrt in REF-AUS, ist es keine Doppelung.
    """
    Schluessel = tuple[str, str, str, str, str]
    gruppen: dict[Schluessel, list[tuple[Fahrt, int, etree._Element]]] = defaultdict(list)
    for fahrt in fahrten:
        for nummer, ist_fahrt in fahrt.ist_fahrten:
            element = _kind(ist_fahrt, "FahrtRef/FahrtStartEnde")
            start = _text(element, "StartHaltID") if element is not None else None
            zeit = _text(element, "Startzeit") if element is not None else None
            if element is not None and start and zeit:
                ende = _text(element, "EndHaltID") or ""
                endzeit = _text(element, "Endzeit") or ""
                gruppen[(fahrt.linie, start, zeit, ende, endzeit)].append((fahrt, nummer, element))
                break  # erste Meldung mit FahrtStartEnde zählt
    befunde = []
    for (linie, start, zeit, ende, endzeit), eintraege in sorted(gruppen.items()):
        kennungen = sorted({f.fahrt for f, _, _ in eintraege})
        if len(kennungen) < 2 or all(f.schluessel in sollfahrten for f, _, _ in eintraege):
            continue
        for fahrt, nummer, element in eintraege:
            andere = ", ".join(k for k in kennungen if k != fahrt.fahrt)
            text = (
                f"Gleicher Start und gleiches Ende wie Fahrt {andere}: Linie {linie or '–'} "
                f"ab {start} um {zeit} bis {ende or '–'} um {endzeit or '–'} – "
                "zwei Ist-Fahrten für eine Soll-Fahrt (oder Verstärker)?"
            )
            befunde.append(Befund("C9", WARNUNG, text, nummer, _zeile(element)))
    return befunde


def pruefe_fahrtregeln(
    fahrten: list[Fahrt],
    telegramme: list[Telegramm],
    mitschnitt_ende: datetime | None,
    namen: Mapping[str, str] | None = None,
    sollfahrten: Mapping[str, SollFahrt] | None = None,
) -> list[Befund]:
    """C4–C9, C11 und C13–C15 für alle Fahrten (Meldungen in zeitlicher Reihenfolge).

    Die Perlenschnur (Halte mit Meldungen) wird je Fahrt einmal gebaut und von C7, C8, C11 und C13
    gemeinsam genutzt; Befunde sind ihr hier noch nicht zugeordnet.
    """
    namen = namen or {}
    sollfahrten = sollfahrten or {}
    befunde: list[Befund] = []
    for fahrt in fahrten:
        befunde += _pruefe_start_ende(fahrt)
        befunde += _pruefe_kennzeichen(fahrt)
        halte = baue_perlenschnur(fahrt, telegramme, namen, sollfahrten.get(fahrt.schluessel)).halte
        befunde += _pruefe_real(halte)
        befunde += _pruefe_bis_zum_ende(fahrt, halte, mitschnitt_ende)
        befunde += _pruefe_vorbei_ohne_real(halte)
        befunde += _pruefe_vor_abfahrt_weg(halte)
        befunde += _pruefe_steig(fahrt, halte)
        befunde += _pruefe_prognose_moeglich(fahrt)
    befunde += _pruefe_doppelte_fahrten(fahrten, sollfahrten)
    return befunde
