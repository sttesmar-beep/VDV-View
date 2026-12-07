"""Prüfungen und Befunde.

Stufe a: Lesbarkeit (A1), Schema (A2), Prüfvermerke (A3).
Stufe b: Regeln der Schrift (B1–B5), unabhängig vom Schema – greifen auch ohne geladene XSDs.
Regeltexte sind eigene Zusammenfassungen; Kapitel siehe docs/pruefregeln.md.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass

from lxml import etree

from vdv_view.einlesen import Telegramm
from vdv_view.meldungen import uebersetze, vermerk_lesbar
from vdv_view.schemas import SchemaVerzeichnis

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


def gruppiere(befunde: list[Befund]) -> list[BefundGruppe]:
    """Gruppen nach Schwere, Regel und Text; häufigste zuerst."""
    gruppen: dict[tuple[str, str, str], list[Befund]] = defaultdict(list)
    for befund in befunde:
        gruppen[(befund.schwere, befund.regel, befund.text)].append(befund)
    ergebnis = [
        BefundGruppe(regel, schwere, text, tuple(liste))
        for (schwere, regel, text), liste in gruppen.items()
    ]
    ergebnis.sort(key=lambda g: (SCHWEREN.index(g.schwere), -g.anzahl, g.regel, g.text))
    return ergebnis
