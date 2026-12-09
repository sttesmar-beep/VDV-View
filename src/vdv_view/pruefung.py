"""Prüfungen und Befunde.

Stufe a: Lesbarkeit (A1), Schema (A2), Prüfvermerke (A3).
Stufe b: Regeln der Schrift (B1–B5), unabhängig vom Schema – greifen auch ohne geladene XSDs.
Stufe c: Plausibilität der Zeiten je Meldung (C1–C3).
Regeltexte sind eigene Zusammenfassungen; Kapitel siehe docs/pruefregeln.md.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from lxml import etree

from vdv_view.einlesen import Telegramm, lies_zeit
from vdv_view.meldungen import uebersetze, vermerk_lesbar
from vdv_view.schemas import VERSIONEN, SchemaVerzeichnis

FEHLER = "Fehler"
WARNUNG = "Warnung"
HINWEIS = "Hinweis"
SCHWEREN = (FEHLER, WARNUNG, HINWEIS)


@dataclass(frozen=True)
class Befund:
    """Ein einzelnes Prüfergebnis."""

    regel: str
    schwere: str
    text: str
    telegramm: int  # Nummer des Telegramms
    zeile: int = 0  # Zeile im Telegramm (bei Schemafehlern)
    original: str = ""  # Originalmeldung des XML-Prüfers (englisch), falls übersetzt
    objekt_typ: str = ""  # „Halt“ oder „Linie“, wenn der Befund ein Stammdaten-Objekt betrifft
    objekt: str = ""  # HaltID bzw. Linienname – für „Probleme je Objekt“


@dataclass(frozen=True)
class BefundGruppe:
    """Gleiche Befunde zusammengefasst."""

    regel: str
    schwere: str
    text: str
    befunde: tuple[Befund, ...]

    @property
    def anzahl(self) -> int:
        return len(self.befunde)


def pruefe_doppel(telegramme: list[Telegramm]) -> list[Befund]:
    """A4: Sammelhinweis auf doppelt protokollierte Telegramme (siehe einlesen.markiere_doppel)."""
    doppel = [t for t in telegramme if t.doppel_von]
    if not doppel:
        return []
    erstes = doppel[0]
    anzahl = f"{len(doppel)} Telegramm{'e' if len(doppel) != 1 else ''}"
    return [
        Befund(
            "A4",
            HINWEIS,
            f"{anzahl} doppelt im Mitschnitt protokolliert (gleiche Empfangszeit bis auf die "
            f"letzte Stelle, Richtung und Inhalt), z. B. #{erstes.nummer} = #{erstes.doppel_von} "
            "– geprüft wird nur das erste",
            erstes.nummer,
        )
    ]


def pruefe_lesbarkeit(telegramme: list[Telegramm]) -> list[Befund]:
    """A1: Jedes Telegramm ist wohlgeformtes XML."""
    return [
        Befund("A1", FEHLER, f"XML nicht lesbar: {t.lesefehler}", t.nummer)
        for t in telegramme
        if t.lesefehler
    ]


def pruefe_schema(
    telegramme: list[Telegramm], verzeichnis: SchemaVerzeichnis, version: str
) -> list[Befund]:
    """A2: Jedes lesbare Telegramm ist gültig gegen das XSD der Version."""
    schema = verzeichnis.schema(version) if version else None
    if schema is None:
        return []
    befunde = []
    for telegramm in telegramme:
        if telegramm.wurzel is None or schema.validate(telegramm.wurzel):
            continue
        for fehler in schema.error_log:  # type: ignore[attr-defined]  # lxml-stubs unvollständig
            befunde.append(
                Befund(
                    "A2",
                    FEHLER,
                    uebersetze(fehler.message),
                    telegramm.nummer,
                    fehler.line,
                    fehler.message,
                )
            )
    return befunde


_UNERWARTET = re.compile(r"Element '(?:\{[^}]*\})?([^']+)': This element is not expected")


def kennzeichne_versionsbefunde(
    befunde: list[Befund], verzeichnis: SchemaVerzeichnis, version: str
) -> list[Befund]:
    """A2: „Element nicht erlaubt“ für ein Element, das die geprüfte Version gar nicht kennt, eine
    andere geladene Version aber schon – vermutlich falsche Version, kein Fehler der Daten."""
    if not version or not befunde:
        return befunde
    eigene = verzeichnis.elemente(version)
    andere = [v for v in verzeichnis.nutzbare_versionen() if v != version]
    ergebnis = []
    for befund in befunde:
        treffer = _UNERWARTET.search(befund.original)
        name = treffer.group(1) if treffer else ""
        if name and name not in eigene:
            kennen = [v for v in andere if name in verzeichnis.elemente(v)]
            if kennen:
                neuer = [v for v in kennen if VERSIONEN.index(v) > VERSIONEN.index(version)]
                wo = f"erst ab {neuer[0]}" if neuer else f"nur in {', '.join(kennen)}"
                text = (
                    f"{befund.text} – „{name}“ gibt es in {version} nicht, {wo}: VDV-Version prüfen"
                )
                befund = Befund(
                    befund.regel,
                    befund.schwere,
                    text,
                    befund.telegramm,
                    befund.zeile,
                    befund.original,
                )
        ergebnis.append(befund)
    return ergebnis


# Nachkontrolle der Version: so viele A2-Befunde, davon die Mehrheit „VDV-Version prüfen“
VERDACHT_MIN = 5
_ERST_AB = re.compile(r"gibt es in \S+ nicht, erst ab (\S+): VDV-Version prüfen$")


def vermutete_version(befunde: list[Befund]) -> str:
    """Version, die die meisten als „VDV-Version prüfen“ gekennzeichneten A2-Befunde nennen –
    nur wenn es mindestens VERDACHT_MIN sind und sie die Mehrheit der A2-Befunde bilden."""
    a2 = [b for b in befunde if b.regel == "A2"]
    ab = Counter(m.group(1) for b in a2 if (m := _ERST_AB.search(b.text)))
    markiert = sum(ab.values())
    if markiert < VERDACHT_MIN or markiert * 2 < len(a2):
        return ""
    return ab.most_common(1)[0][0]


def pruefe_vermerke(telegramme: list[Telegramm], schema_befunde: list[Befund]) -> list[Befund]:
    """A3: Prüfvermerke des Überwachungswerkzeugs übernehmen und mit A2 abgleichen."""
    mit_a2 = {b.telegramm for b in schema_befunde}
    befunde = []
    for t in telegramme:
        if not t.vermerk:
            continue
        abgleich = "von A2 bestätigt" if t.nummer in mit_a2 else "von A2 nicht bestätigt"
        version, text = vermerk_lesbar(t.vermerk)
        kopf = f"Prüfvermerk {version}" if version else "Prüfvermerk"
        befunde.append(
            Befund("A3", HINWEIS, f"{kopf} ({abgleich}): {text}", t.nummer, 0, t.vermerk)
        )
    return befunde


# Zeitangabe nach ISO 8601 ohne Zeitzone (weder Z noch ±hh:mm)
_ZEIT_OHNE_ZONE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?")


def _name(element: etree._Element) -> str:
    """Elementname ohne Namensraum."""
    return etree.QName(element).localname


def _kind(element: etree._Element, name: str) -> etree._Element | None:
    return element.find("{*}" + name)


def _zeile(element: etree._Element) -> int:
    zeile = element.sourceline
    return zeile if isinstance(zeile, int) else 0


def _pruefe_fahrt_ref(nummer: int, ref: etree._Element) -> list[Befund]:
    """B1/B2: FahrtRef mit FahrtID und/oder FahrtStartEnde."""
    hat_id = _kind(ref, "FahrtID") is not None
    hat_start_ende = _kind(ref, "FahrtStartEnde") is not None
    if not hat_id and not hat_start_ende:
        text = "FahrtRef ohne FahrtID und ohne FahrtStartEnde – Fahrt nicht zuordenbar"
        return [Befund("B1", FEHLER, text, nummer, _zeile(ref))]
    if hat_id and hat_start_ende:
        return []
    fehlt = "FahrtStartEnde" if hat_id else "FahrtID"
    text = f"FahrtRef ohne {fehlt} – beide Angaben werden dringend empfohlen"
    return [Befund("B2", HINWEIS, text, nummer, _zeile(ref))]


def _pruefe_prognosestatus(nummer: int, halt: etree._Element) -> list[Befund]:
    """B3: Bei Prognosestatus „Unbekannt“ darf keine Prognosezeit gesendet werden."""
    befunde = []
    for art in ("Abfahrt", "Ankunft"):
        status = _kind(halt, f"Ist{art}PrognoseStatus")
        prognose = _kind(halt, f"Ist{art}Prognose")
        if (
            status is not None
            and (status.text or "").strip() == "Unbekannt"
            and prognose is not None
        ):
            text = f"Ist{art}PrognoseStatus=Unbekannt, aber Ist{art}Prognose gesendet"
            befunde.append(Befund("B3", FEHLER, text, nummer, _zeile(prognose)))
    return befunde


def _pruefe_zeitzone(nummer: int, element: etree._Element) -> list[Befund]:
    """B4: Zeitangaben ohne Zeitzone gelten als UTC – wird gemeldet."""
    werte = [(_name(element), element.text or "")]
    werte += [
        (f"{_name(element)}@{etree.QName(a).localname}", str(w)) for a, w in element.attrib.items()
    ]
    return [
        Befund(
            "B4", HINWEIS, f"Zeit ohne Zeitzone in {feld} – gilt als UTC", nummer, _zeile(element)
        )
        for feld, wert in werte
        if _ZEIT_OHNE_ZONE.fullmatch(wert.strip())
    ]


def _pruefe_ergebnis(nummer: int, element: etree._Element) -> list[Befund]:
    """B5: Bestaetigung/Status mit Ergebnis="notok" melden (mit Fehlernummer/-text)."""
    if element.get("Ergebnis") != "notok":
        return []
    text = f"{_name(element)} mit Ergebnis=notok"
    if element.get("Fehlernummer") is not None:
        text += f", Fehlernummer {element.get('Fehlernummer')}"
    fehlertext = _kind(element, "Fehlertext")
    beschreibung = (fehlertext.text or "").strip() if fehlertext is not None else ""
    if beschreibung:
        text += f": {beschreibung}"
    return [Befund("B5", WARNUNG, text, nummer, _zeile(element))]


def pruefe_fachregeln(telegramme: list[Telegramm]) -> list[Befund]:
    """B1–B5 für alle lesbaren Telegramme (in Dokumentreihenfolge)."""
    befunde: list[Befund] = []
    for telegramm in telegramme:
        if telegramm.wurzel is None:
            continue
        nummer = telegramm.nummer
        for element in telegramm.wurzel.iter(etree.Element):
            name = _name(element)
            if name == "FahrtRef":
                befunde += _pruefe_fahrt_ref(nummer, element)
            elif name == "IstHalt":
                befunde += _pruefe_prognosestatus(nummer, element)
            elif name in ("Bestaetigung", "Status"):
                befunde += _pruefe_ergebnis(nummer, element)
            befunde += _pruefe_zeitzone(nummer, element)
    return befunde


# C2: Rücksprünge der Prognose unter dieser Grenze sind eher Rundung (Hinweis), ab ihr Fehler
C2_GRENZE = timedelta(seconds=60)


@dataclass(frozen=True)
class _Zeitpunkt:
    """Eine Zeitangabe eines IstHalts für die Plausibilitätsprüfung."""

    zeit: datetime
    roh: str  # Uhrzeit wie gesendet, z. B. 10:12:00+01:00
    halt: int  # Position des Halts in der Meldung
    name: str  # HaltestellenName, sonst HaltID
    zeile: int


def _zeitpunkte(
    halte: list[etree._Element], felder: tuple[str, str], status: tuple[str, str] | None = None
) -> list[_Zeitpunkt]:
    """Zeiten der Halte in Meldungsreihenfolge, je Halt erst Ankunft, dann Abfahrt.

    Prognosen mit Status „Unbekannt“ bleiben außen vor (meldet schon B3).
    """
    ergebnis = []
    for position, halt in enumerate(halte):
        name_element = _kind(halt, "HaltestellenName")
        if name_element is None or not (name_element.text or "").strip():
            name_element = _kind(halt, "HaltID")
        name = (name_element.text or "").strip() if name_element is not None else ""
        for nummer, feld in enumerate(felder):
            element = _kind(halt, feld)
            if element is None:
                continue
            if status is not None:
                status_element = _kind(halt, status[nummer])
                if (
                    status_element is not None
                    and (status_element.text or "").strip() == "Unbekannt"
                ):
                    continue
            text = (element.text or "").strip()
            zeit = lies_zeit(text)
            if zeit is None:
                continue
            if zeit.tzinfo is None:
                zeit = zeit.replace(tzinfo=UTC)
            roh = text.split("T", 1)[-1]
            ergebnis.append(_Zeitpunkt(zeit, roh, position, name, _zeile(element)))
    return ergebnis


def _sekunden(differenz: timedelta) -> str:
    return f"−{round(differenz.total_seconds())} s"


def _ruecksprung(
    regel: str, was: str, nummer: int, zeiten: list[_Zeitpunkt]
) -> list[tuple[Befund, timedelta, tuple[int, int]]]:
    """Zeit sinkt von einem Halt zum nächsten (gleicher Halt: siehe C3); mit beiden Positionen."""
    ergebnis = []
    for vorher, nachher in zip(zeiten, zeiten[1:], strict=False):
        if nachher.halt != vorher.halt and nachher.zeit < vorher.zeit:
            differenz = vorher.zeit - nachher.zeit
            text = (
                f"{was} springt zurück: {vorher.name} {vorher.roh} → {nachher.name} "
                f"{nachher.roh} ({_sekunden(differenz)})"
            )
            befund = Befund(regel, FEHLER, text, nummer, nachher.zeile)
            ergebnis.append((befund, differenz, (vorher.halt, nachher.halt)))
    return ergebnis


def _abfahrt_vor_ankunft(nummer: int, zeiten: list[_Zeitpunkt], was: str) -> list[Befund]:
    """C3: Am selben Halt liegt die Abfahrt nicht vor der Ankunft."""
    befunde = []
    for ankunft, abfahrt in zip(zeiten, zeiten[1:], strict=False):
        if ankunft.halt == abfahrt.halt and abfahrt.zeit < ankunft.zeit:
            text = (
                f"{was}: Abfahrt vor Ankunft an {ankunft.name} – Ankunft {ankunft.roh}, "
                f"Abfahrt {abfahrt.roh} ({_sekunden(ankunft.zeit - abfahrt.zeit)})"
            )
            befunde.append(Befund("C3", FEHLER, text, nummer, abfahrt.zeile))
    return befunde


def _text_von(element: etree._Element, pfad: str) -> str:
    treffer = element.find("/".join("{*}" + teil for teil in pfad.split("/")))
    return (treffer.text or "").strip() if treffer is not None else ""


# C12: Status, deren Zeit schon eingetreten sein muss; Toleranz für abweichende Uhren
C12_STATUS = ("Real", "Geschaetzt")
C12_TOLERANZ = timedelta(minutes=2)
# C12-Ursache: Ankunft gilt als „gleich der Empfangszeit“ bis zu diesem Abstand
C12_GLEICH = timedelta(seconds=60)
C12_PLANZEIT = "Abfahrt als Planzeit eingesetzt, Bus früher dran (vermutlich ohne Halt)"


def abfahrt_als_planzeit(
    status_ab: str,
    ist_ab: datetime | None,
    soll_ab: datetime | None,
    ist_an: datetime | None,
    empfang: datetime | None,
) -> bool:
    """Muster „Abfahrt als Planzeit, Bus früher dran“ (siehe docs/pruefregeln.md): Geschaetzt-
    Abfahrt genau gleich der Planzeit, die Ankunft davor und gleich der Empfangszeit (bis
    C12_GLEICH). Gilt für C12 (Ursache im Text) und die Perlenschnur („(Plan)“, Abweichung aus der
    Ankunft)."""
    if status_ab != "Geschaetzt" or ist_ab is None or ist_an is None or empfang is None:
        return False
    if soll_ab is None or len({z.tzinfo is None for z in (ist_ab, soll_ab, ist_an, empfang)}) > 1:
        return False
    return ist_ab == soll_ab and ist_an < ist_ab and abs(ist_an - empfang) <= C12_GLEICH


def _planzeit_statt_abfahrt(halt: etree._Element, abfahrt: datetime, empfang: datetime) -> bool:
    """C12-Ursache für einen IstHalt (Elemente lesen, dann abfahrt_als_planzeit)."""

    def zeit(name: str) -> datetime | None:
        element = _kind(halt, name)
        return None if element is None else lies_zeit((element.text or "").strip())

    return abfahrt_als_planzeit(
        "Geschaetzt", abfahrt, zeit("Abfahrtszeit"), zeit("IstAnkunftPrognose"), empfang
    )


def _zukunft(
    nummer: int,
    halte: list[etree._Element],
    empfang: datetime | None,
    fahrt: tuple[str, str],
    gemeldet: set[tuple[str, ...]],
) -> tuple[list[Befund], set[int]]:
    """C12: Eine Zeit mit Status Real oder Geschaetzt liegt mehr als C12_TOLERANZ nach dem Empfang
    des Telegramms. Je Fahrt und Halt (HaltID, Sollzeit) nur beim ersten Mal ein Befund; die
    Positionen aller betroffenen Halte gehen an den Sammelhinweis zu C2."""
    if empfang is None:
        return [], set()
    befunde: list[Befund] = []
    positionen: set[int] = set()
    for position, halt in enumerate(halte):
        treffer = []
        for art in ("Ankunft", "Abfahrt"):
            status_element = _kind(halt, f"Ist{art}PrognoseStatus")
            status = (status_element.text or "").strip() if status_element is not None else ""
            element = _kind(halt, f"Ist{art}Prognose")
            if status not in C12_STATUS or element is None:
                continue
            text = (element.text or "").strip()
            zeit = lies_zeit(text)
            if zeit is None or (zeit.tzinfo is None) != (empfang.tzinfo is None):
                continue
            if zeit - empfang > C12_TOLERANZ:
                plan = _kind(halt, f"{art}szeit")
                plan_roh = (plan.text or "").strip().split("T", 1)[-1] if plan is not None else "–"
                treffer.append((status, art, text.split("T", 1)[-1], plan_roh, element, zeit))
        if not treffer:
            continue
        positionen.add(position)
        status, art, roh, plan_roh, element, zeit = treffer[-1]
        halt_id = _kind(halt, "HaltID")
        schluessel = (*fahrt, (halt_id.text or "") if halt_id is not None else "", art, plan_roh)
        if schluessel in gemeldet:
            continue
        gemeldet.add(schluessel)
        name_element = _kind(halt, "HaltestellenName")
        if name_element is None or not (name_element.text or "").strip():
            name_element = _kind(halt, "HaltID")
        name = (name_element.text or "").strip() if name_element is not None else ""
        text = (
            f"{status}-Zeit liegt nach dem Empfang des Telegramms: {name} {art} {roh} "
            f"(Plan {plan_roh})"
        )
        if (
            status == "Geschaetzt"
            and art == "Abfahrt"
            and _planzeit_statt_abfahrt(halt, zeit, empfang)
        ):
            text += f" – {C12_PLANZEIT}"
        befunde.append(Befund("C12", FEHLER, text, nummer, _zeile(element)))
    return befunde, positionen


def _pruefe_ist_fahrt(
    nummer: int,
    fahrt: etree._Element,
    empfang: datetime | None = None,
    folgen: list[Befund] | None = None,
    gemeldet: set[tuple[str, ...]] | None = None,
) -> list[Befund]:
    """C1–C3 und C12 für eine IstFahrt (jede Meldung für sich).

    `folgen` sammelt C2-Fehler, an denen ein Halt mit C12 beteiligt ist (für den Sammelhinweis).
    """
    folgen = [] if folgen is None else folgen
    gemeldet = set() if gemeldet is None else gemeldet
    halte = [h for h in fahrt if isinstance(h.tag, str) and _name(h) == "IstHalt"]
    soll = _zeitpunkte(halte, ("Ankunftszeit", "Abfahrtszeit"))
    prognose = _zeitpunkte(
        halte,
        ("IstAnkunftPrognose", "IstAbfahrtPrognose"),
        ("IstAnkunftPrognoseStatus", "IstAbfahrtPrognoseStatus"),
    )
    befunde: list[Befund] = []
    komplett = _kind(fahrt, "Komplettfahrt")
    if komplett is not None and (komplett.text or "").strip() == "true":
        befunde += [b for b, _, _ in _ruecksprung("C1", "Sollzeit", nummer, soll)]
    kennung = (
        _text_von(fahrt, "FahrtRef/FahrtID/FahrtBezeichner"),
        _text_von(fahrt, "FahrtRef/FahrtID/Betriebstag"),
    )
    c12, in_zukunft = _zukunft(nummer, halte, empfang, kennung, gemeldet)
    befunde += c12
    for befund, differenz, (vorher, nachher) in _ruecksprung("C2", "Prognose", nummer, prognose):
        if differenz < C2_GRENZE:
            befund = Befund("C2", HINWEIS, befund.text, befund.telegramm, befund.zeile)
        elif {vorher, nachher} & in_zukunft:
            folgen.append(befund)
        befunde.append(befund)
    befunde += _abfahrt_vor_ankunft(nummer, soll, "Soll")
    befunde += _abfahrt_vor_ankunft(nummer, prognose, "Prognose")
    befunde.sort(key=lambda b: (b.zeile, b.regel))
    return befunde


def pruefe_plausibilitaet(telegramme: list[Telegramm]) -> list[Befund]:
    """C1–C3 und C12 für alle IstFahrten aller lesbaren Telegramme; dazu ein Sammelhinweis C12,
    wenn C2-Fehler Halte mit C12 betreffen (Folgefehler statt eigener Rücksprünge)."""
    befunde: list[Befund] = []
    folgen: list[Befund] = []
    gemeldet: set[tuple[str, ...]] = set()
    for telegramm in telegramme:
        if telegramm.wurzel is None:
            continue
        for element in telegramm.wurzel.iter(etree.Element):
            if _name(element) == "IstFahrt":
                befunde += _pruefe_ist_fahrt(
                    telegramm.nummer, element, telegramm.zeit, folgen, gemeldet
                )
    if folgen:
        alle = sum(1 for b in befunde if b.regel == "C2" and b.schwere == FEHLER)
        text = (
            f"{len(folgen)} von {alle} C2-Fehlern betreffen einen Halt mit C12 (Geschaetzt- oder "
            "Real-Zeit nach dem Empfang) – vermutlich Folge davon, kein eigener Rücksprung der "
            "Prognose"
        )
        befunde.append(Befund("C12", HINWEIS, text, folgen[0].telegramm, folgen[0].zeile))
    return befunde


# Befunde, deren Text je eine Fahrt nennt, werden je Linie zu einer Gruppe: Regel → (Muster, Text);
# der Text darf Gruppen des Musters verwenden (\1, siehe re.Match.expand)
JE_LINIE: dict[str, tuple[tuple[re.Pattern[str], str], ...]] = {
    "R5": ((re.compile(r"^(.*(?:Ausfall|fällt laut Mitschnitt aus).*): [^:]+$"), r"\1"),),
    "R6": ((re.compile(r"^(.*Zusatzfahrt.*): [^:]+$"), r"\1"),),
    "R3": (
        (
            re.compile(
                r"^(RMV ordnet die Fahrt nicht zu|RMV-Zuordnungsproblem, Fahrt inzwischen "
                r"zugeordnet): .* – („[^“]*“)"
            ),
            r"\1 – \2",
        ),
    ),
    "R1": (
        (
            re.compile(r"^Verspätung weicht von der RMV-Echtzeitstatistik ab: "),
            "Verspätung weicht von der RMV-Echtzeitstatistik ab",
        ),
    ),
    "R2": (
        (
            re.compile(r"^Fahrt fehlt in der RMV-Echtzeitstatistik: "),
            "Fahrt fehlt in der RMV-Echtzeitstatistik – Zuordnung bei der RMV prüfen",
        ),
    ),
    "C2": ((re.compile(r"^Prognose springt zurück: "), "Prognose springt zurück"),),
    "C8": (
        (
            re.compile(r"^Fahrt verstummt \d+ min vor dem geplanten Ende"),
            "Fahrt verstummt vor dem geplanten Ende",
        ),
    ),
    "C12": (
        (
            re.compile(
                r"^(\w+)-Zeit liegt nach dem Empfang des Telegramms: .* – "
                rf"({re.escape(C12_PLANZEIT)})$"
            ),
            r"\1-Zeit liegt nach dem Empfang des Telegramms – \2",
        ),
        (
            re.compile(r"^(\w+)-Zeit liegt nach dem Empfang des Telegramms: "),
            r"\1-Zeit liegt nach dem Empfang des Telegramms",
        ),
    ),
    "C9": (
        (
            re.compile(r"^Gleicher Start und gleiches Ende wie Fahrt "),
            "gleicher Start und gleiches Ende wie eine andere Fahrt – zwei Ist-Fahrten für eine "
            "Soll-Fahrt (oder Verstärker)?",
        ),
    ),
    "C10": (
        (
            re.compile(r"^Ist-Fahrt .* fehlt in REF-AUS"),
            "Ist-Fahrt fehlt in REF-AUS – keine Soll-Fahrt",
        ),
        (re.compile(r"^Sollzeit weicht von REF-AUS ab"), "Sollzeit weicht von REF-AUS ab"),
        (
            re.compile(r" nicht in der Soll-Fahrt \(REF-AUS\)"),
            "Halt nicht in der Soll-Fahrt (REF-AUS)",
        ),
        (re.compile(r" aus REF-AUS nie gemeldet"), "Halt aus REF-AUS nie gemeldet"),
    ),
}


def gruppentext(befund: Befund, linie: str | None) -> str:
    """Text der Befundgruppe: je Linie zusammengefasst (siehe JE_LINIE) oder der Befundtext."""
    if linie is not None:
        for regex, text in JE_LINIE.get(befund.regel, ()):
            if treffer := regex.search(befund.text):
                return f"Linie {linie or '–'}: {treffer.expand(text)}"
    return befund.text


def gruppiere(befunde: list[Befund], linien: Mapping[int, str] | None = None) -> list[BefundGruppe]:
    """Gruppen nach Schwere, Regel und Text; häufigste zuerst.

    `linien` ordnet Befunden (über `id`) die Linie ihrer Fahrt zu; Befunde aus JE_LINIE werden damit
    je Linie zusammengefasst, ihre eigenen Texte bleiben an den Einzelbefunden.
    """
    linien = linien or {}
    gruppen: dict[tuple[str, str, str], list[Befund]] = defaultdict(list)
    for befund in befunde:
        text = gruppentext(befund, linien.get(id(befund)))
        gruppen[(befund.schwere, befund.regel, text)].append(befund)
    ergebnis = [
        BefundGruppe(regel, schwere, text, tuple(liste))
        for (schwere, regel, text), liste in gruppen.items()
    ]
    ergebnis.sort(key=lambda g: (SCHWEREN.index(g.schwere), -g.anzahl, g.regel, g.text))
    return ergebnis
