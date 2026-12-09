"""Telegramme einlesen: Event-Liste, CSV-Export oder reines XML.

Erkennt Zeichensatz und Format selbst. Jedes Telegramm wird mit einem sicheren Parser gelesen
(keine Entitäten, kein Netz). Ergebnis ist eine zeitlich sortierte Liste von Telegrammen.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import datetime

from lxml import etree

FORMAT_EVENTLISTE = "Event-Liste"
FORMAT_CSV = "CSV-Export"
FORMAT_XML = "XML"

_KOPFZEILE = re.compile(r"^ ([A-Z][A-Z_]*)=(.*)$")
# Größtes Feld einer CSV-Zeile (ein Telegramm); Uploads sind ohnehin auf 300 MB begrenzt
CSV_FELD_MAX = 64 * 1024 * 1024
# XML beginnt mit Deklaration, Kommentar oder einem Elementnamen
_XML_ANFANG = re.compile(r"<[?!A-Za-z_]")
_CSV_ANFANG = re.compile(r"^\d{4}-\d\d-\d\dT[0-9:.]+Z?,")
_DEKLARATION = re.compile(r"^\s*<\?xml[^>]*\?>", re.S)
_DEKLARATION_KODIERUNG = re.compile(rb"<\?xml[^>]*encoding=[\"']([A-Za-z0-9._-]+)[\"']")
_WURZEL_ANFANG = re.compile(r"<([A-Za-z_][\w.-]*)")
_VERMERK_VERSION = re.compile(r"VDVVersion:\s*(\S+)")


def sicherer_parser() -> etree.XMLParser:
    """XML-Parser ohne Entitätenauflösung und ohne Netzzugriff."""
    return etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)


@dataclass
class Telegramm:
    """Ein VDV-Telegramm (Anfrage oder Antwort)."""

    nummer: int
    quelle: str
    position: int  # Position in der Datei (Zeile bzw. Block), zum Wiederfinden
    xml: str
    zeit: datetime | None = None
    dienst: str = ""
    wurzel: etree._Element | None = field(default=None, repr=False)
    lesefehler: str = ""
    vermerk: str = ""  # Prüfvermerk des Überwachungswerkzeugs
    vermerk_version: str = ""
    formatiert: bool = False  # einzeiliges XML wurde für die Anzeige formatiert
    zeit_roh: str = ""  # Zeit wie im Mitschnitt (alle Nachkommastellen), leer bei reinem XML
    richtung: str = ""  # Richtung bzw. Anfrage/Antwort laut Mitschnitt
    doppel_von: int = 0  # Nummer des gleichen, zuerst protokollierten Telegramms (A4), sonst 0
    system: str = (
        ""  # Lieferant laut Mitschnitt (CSV: Spalte System, Event-Liste: SATELLITE_SYSTEM)
    )

    @property
    def art(self) -> str:
        """Name des Wurzelelements, z. B. DatenAbrufenAntwort."""
        if self.wurzel is not None:
            return etree.QName(self.wurzel).localname
        treffer = _WURZEL_ANFANG.search(_DEKLARATION.sub("", self.xml, count=1))
        return treffer.group(1) if treffer else "?"


# Ereignisarten des CSV-Exports, die Telegramme tragen; alle anderen ohne XML sind Ereignisse des
# Überwachungswerkzeugs (SYSTEM_LOG, SUBSCRIPTION_FAILURE, CONNECTION_ERROR …).
TELEGRAMM_ARTEN = ("EXTERNAL_MSG", "DATA_REPLY_MSG")
WERKZEUG_TEXT_MAX = 2000  # SYSTEM_LOG kann > 10 000 Zeichen lang sein


@dataclass(frozen=True)
class Werkzeugereignis:
    """Eine Zeile des Überwachungswerkzeugs ohne VDV-XML (Statusmeldung, Fehler, Log)."""

    quelle: str
    position: int
    zeit: datetime | None
    zeit_roh: str
    art: str
    system: str
    dienst: str
    richtung: str
    text: str  # gekürzt auf WERKZEUG_TEXT_MAX Zeichen

    @property
    def fehler(self) -> bool:
        """Fehler- oder Ausfallmeldung (…_ERROR, …_FAILURE)."""
        return self.art.endswith(("_ERROR", "_FAILURE"))


@dataclass
class Eingabe:
    """Eine eingelesene Datei bzw. der eingefügte Text."""

    name: str
    format: str
    zeichensatz: str
    telegramme: list[Telegramm]
    hinweise: list[str] = field(default_factory=list)
    werkzeug: list[Werkzeugereignis] = field(default_factory=list)


class EinleseFehler(ValueError):
    """Die Eingabe ist leer oder in keinem bekannten Format."""


# ----------------------------------------------------------------------------- Hilfen
def dekodiere(daten: bytes) -> tuple[str, str]:
    """Bytes → Text: UTF-8 (auch mit BOM), sonst Kodierung der XML-Deklaration, sonst Latin-1."""
    if daten.startswith(b"\xef\xbb\xbf"):
        return daten[3:].decode("utf-8", errors="replace"), "UTF-8 (BOM)"
    try:
        return daten.decode("utf-8"), "UTF-8"
    except UnicodeDecodeError:
        pass
    treffer = _DEKLARATION_KODIERUNG.search(daten[:2000])
    if treffer:
        kodierung = treffer.group(1).decode("ascii")
        try:
            return daten.decode(kodierung), kodierung.upper()
        except (LookupError, UnicodeDecodeError):
            pass
    return daten.decode("iso-8859-1"), "ISO-8859-1"


# UTF-8-Mehrbytefolgen, die als ISO-8859-1 gelesen wurden (z. B. "Ã¤" statt "ä")
_UTF8_ALS_LATIN1 = re.compile("[\xc2-\xf4][\x80-\xbf]+")


def repariere_utf8(text: str) -> str:
    """Als ISO-8859-1 gelesene UTF-8-Stellen zurückwandeln; anderes bleibt unverändert.

    Die Event-Liste ist ISO-8859-1, ihre Prüfvermerke stehen aber in UTF-8 (Mischkodierung).
    """

    def zurueck(treffer: re.Match[str]) -> str:
        try:
            return treffer.group().encode("iso-8859-1").decode("utf-8")
        except UnicodeDecodeError:
            return treffer.group()

    return _UTF8_ALS_LATIN1.sub(zurueck, text)


def lies_zeit(text: str) -> datetime | None:
    """ISO-Zeitstempel mit bis zu 9 Nachkommastellen (Nanosekunden) lesen."""
    text = text.strip()
    if not text:
        return None
    text = re.sub(r"(\.\d{6})\d+", r"\1", text).replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def parse_xml(telegramm: Telegramm) -> None:
    """Liest das XML des Telegramms; Fehler landen in `lesefehler`."""
    text = _DEKLARATION.sub("", telegramm.xml, count=1).strip()
    if not text:
        telegramm.lesefehler = "leeres Telegramm"
        return
    try:
        wurzel = etree.fromstring(text.encode("utf-8"), sicherer_parser())
    except etree.XMLSyntaxError as fehler:
        telegramm.lesefehler = str(fehler)
        return
    if "\n" not in text:
        # Einzeiliges XML (z. B. CSV-Export) formatieren, damit Fehlerzeilen aussagekräftig sind.
        etree.indent(wurzel, space="  ")
        text = etree.tostring(wurzel, encoding="unicode")
        wurzel = etree.fromstring(text.encode("utf-8"), sicherer_parser())
        telegramm.formatiert = True
    telegramm.xml = text
    telegramm.wurzel = wurzel


def erkenne_format(text: str) -> str:
    """Bestimmt das Format anhand des Anfangs."""
    anfang = text.lstrip("\r\n")[:2000]
    if _KOPFZEILE.match(anfang.split("\n", 1)[0].rstrip("\r")):
        return FORMAT_EVENTLISTE
    if _CSV_ANFANG.match(anfang):
        return FORMAT_CSV
    if anfang.lstrip().startswith("<"):
        return FORMAT_XML
    raise EinleseFehler(
        "Format nicht erkannt. Erwartet: Event-Liste, CSV-Export oder XML-Telegramme."
    )


# ----------------------------------------------------------------------------- Formate
def _aus_eventliste(name: str, text: str) -> tuple[list[Telegramm], list[str]]:
    """Blöcke aus Kopfzeilen ` SCHLUESSEL=Wert` und optionalem XML bzw. Prüfvermerk."""
    zeilen = text.replace("\r\n", "\n").split("\n")
    bloecke: list[tuple[int, dict[str, str], list[str]]] = []
    for nr, zeile in enumerate(zeilen, start=1):
        kopfzeile = _KOPFZEILE.match(zeile)
        if kopfzeile and (not bloecke or bloecke[-1][2]):
            bloecke.append((nr, {}, []))
        if kopfzeile:
            bloecke[-1][1].setdefault(kopfzeile.group(1), kopfzeile.group(2).strip())
        elif bloecke and (bloecke[-1][2] or zeile.strip()):
            bloecke[-1][2].append(zeile)

    telegramme: list[Telegramm] = []
    vermerke: list[tuple[str, str, str]] = []  # (xml, version, text)
    for nr, kopf, inhalt in bloecke:
        rumpf = "\n".join(inhalt).strip()
        if not rumpf:
            continue  # reiner Index-Eintrag (JOURNEYREF …)
        if "CONTEXT_PATH" not in kopf and "<" in rumpf:
            start = rumpf.find("<")
            gefunden = _VERMERK_VERSION.search(rumpf[:start])
            vermerke.append(
                (rumpf[start:], gefunden.group(1) if gefunden else "", rumpf[:start].strip())
            )
            continue
        pfad = kopf.get("CONTEXT_PATH", "").strip("/").split("/")
        telegramme.append(
            Telegramm(
                nummer=0,
                quelle=name,
                position=nr,
                xml=rumpf,
                zeit=lies_zeit(kopf.get("TIME", "")),
                dienst=pfad[1].upper() if len(pfad) > 1 else "",
                zeit_roh=kopf.get("TIME", ""),
                richtung=kopf.get("MESSAGE_REQUEST_OR_REPLY", ""),
                system=kopf.get("SATELLITE_SYSTEM", "").strip(),
            )
        )
    # Prüfvermerke dem Telegramm mit gleichem Inhalt zuordnen. Das Werkzeug gibt das XML
    # umformatiert wieder (Attributreihenfolge, <a/> statt <a></a>) – daher kanonisch vergleichen.
    hinweise = []
    ohne_partner = 0
    nach_inhalt: dict[str, Telegramm] = {}
    arten = {_wurzelname(xml) for xml, _v, _t in vermerke}
    for t in telegramme:
        if _wurzelname(t.xml) in arten:
            nach_inhalt.setdefault(_kanonisch(t.xml), t)
    for xml, version, vermerk in vermerke:
        partner = nach_inhalt.get(_kanonisch(xml))
        if partner is None:
            ohne_partner += 1
            continue
        partner.vermerk = repariere_utf8(re.sub(r"\s*\n\s*", " ", vermerk).strip())
        partner.vermerk_version = version
    if ohne_partner:
        hinweise.append(f"{ohne_partner} Prüfvermerk(e) ohne zugehöriges Telegramm.")
    return telegramme, hinweise


def _wurzelname(xml: str) -> str:
    treffer = _WURZEL_ANFANG.search(_DEKLARATION.sub("", xml, count=1))
    return treffer.group(1) if treffer else ""


def _kanonisch(xml: str) -> str:
    """Inhaltlicher Vergleichswert: ohne Leerraum zwischen Elementen, kanonisches XML."""
    text = _DEKLARATION.sub("", xml, count=1).strip()
    try:
        parser = etree.XMLParser(resolve_entities=False, no_network=True, remove_blank_text=True)
        return etree.tostring(
            etree.fromstring(text.encode("utf-8"), parser), method="c14n"
        ).decode()
    except etree.XMLSyntaxError:
        return re.sub(r"\s+", "", text)


def _aus_csv(name: str, text: str) -> tuple[list[Telegramm], list[str], list[Werkzeugereignis]]:
    """CSV ohne Kopfzeile: Zeit, Ereignisart, System, Dienst, Richtung, Länge, Inhalt."""
    telegramme: list[Telegramm] = []
    werkzeug: list[Werkzeugereignis] = []
    ohne_xml = 0
    # DFI-Telegramme sind oft länger als die Standardgrenze (128 KB) des csv-Moduls
    csv.field_size_limit(max(csv.field_size_limit(), CSV_FELD_MAX))
    try:
        zeilen = list(csv.reader(io.StringIO(text)))
    except csv.Error as fehler:
        raise EinleseFehler(f"{name}: CSV nicht lesbar ({fehler})") from None
    for nr, spalten in enumerate(zeilen, start=1):
        if len(spalten) < 7:
            ohne_xml += 1
            continue
        inhalt = spalten[6].strip()
        if not _XML_ANFANG.match(inhalt):
            art = spalten[1].strip()
            if art in TELEGRAMM_ARTEN:  # z. B. DATA_REPLY_MSG ohne Inhalt
                ohne_xml += 1
                continue
            werkzeug.append(
                Werkzeugereignis(
                    quelle=name,
                    position=nr,
                    zeit=lies_zeit(spalten[0]),
                    zeit_roh=spalten[0].strip(),
                    art=art,
                    system=spalten[2].strip(),
                    dienst=spalten[3].strip().upper(),
                    richtung=spalten[4].strip(),
                    text=inhalt[:WERKZEUG_TEXT_MAX],
                )
            )
            continue
        telegramme.append(
            Telegramm(
                nummer=0,
                quelle=name,
                position=nr,
                xml=inhalt,
                zeit=lies_zeit(spalten[0]),
                dienst=spalten[3].strip().upper(),
                zeit_roh=spalten[0].strip(),
                richtung=spalten[4].strip(),
                system=spalten[2].strip(),
            )
        )
    hinweise = [f"{ohne_xml} Zeile(n) ohne XML übersprungen."] if ohne_xml else []
    if werkzeug:
        hinweise.append(
            f"{len(werkzeug)} Ereignis(se) des Werkzeugs ohne XML (siehe Kommunikation)."
        )
    return telegramme, hinweise, werkzeug


def _aus_xml(name: str, text: str) -> tuple[list[Telegramm], list[str]]:
    """Ein oder mehrere XML-Dokumente hintereinander, mit oder ohne Deklaration."""
    telegramme: list[Telegramm] = []
    hinweise: list[str] = []
    position = 0
    fremdtext = 0
    while True:
        rest = text[position:]
        anfang = re.search(r"(<\?xml[^>]*\?>\s*)?<([A-Za-z_][\w.-]*)", rest)
        if anfang is None:
            if rest.strip():
                fremdtext += 1
            break
        if rest[: anfang.start()].strip():
            fremdtext += 1
        name_wurzel = anfang.group(2)
        start = position + anfang.start()
        kopf_ende = text.find(">", position + anfang.end())
        if kopf_ende == -1:
            ende = len(text)
        elif text[kopf_ende - 1] == "/":
            ende = kopf_ende + 1
        else:
            schluss = text.find(f"</{name_wurzel}>", kopf_ende)
            ende = len(text) if schluss == -1 else schluss + len(name_wurzel) + 3
        zeile = text.count("\n", 0, start) + 1
        telegramme.append(Telegramm(nummer=0, quelle=name, position=zeile, xml=text[start:ende]))
        position = ende
    if fremdtext:
        hinweise.append(f"Text außerhalb von XML an {fremdtext} Stelle(n) ignoriert.")
    return telegramme, hinweise


# ----------------------------------------------------------------------------- Einstieg
def lies_eingabe(name: str, daten: bytes) -> Eingabe:
    """Liest eine Datei oder den eingefügten Text."""
    if not daten.strip():
        raise EinleseFehler(f"{name}: leer")
    text, zeichensatz = dekodiere(daten)
    art = erkenne_format(text)
    werkzeug: list[Werkzeugereignis] = []
    if art == FORMAT_EVENTLISTE:
        telegramme, hinweise = _aus_eventliste(name, text)
    elif art == FORMAT_CSV:
        telegramme, hinweise, werkzeug = _aus_csv(name, text)
    else:
        telegramme, hinweise = _aus_xml(name, text)
    if not telegramme:
        raise EinleseFehler(f"{name}: keine Telegramme gefunden")
    for telegramm in telegramme:
        parse_xml(telegramm)
    return Eingabe(name, art, zeichensatz, telegramme, hinweise, werkzeug)


def nummeriere(eingaben: list[Eingabe]) -> list[Telegramm]:
    """Alle Telegramme zeitlich sortieren (ohne Zeit: Reihenfolge der Datei) und nummerieren."""
    alle = [t for eingabe in eingaben for t in eingabe.telegramme]
    hat_zeit = all(t.zeit is not None for t in alle)
    if hat_zeit:
        alle.sort(key=lambda t: (t.zeit.timestamp() if t.zeit else 0.0, t.quelle, -t.position))
    for nummer, telegramm in enumerate(alle, start=1):
        telegramm.nummer = nummer
    return alle


def markiere_doppel(telegramme: list[Telegramm]) -> None:
    """A4: Gleiche Zeit (wie im Mitschnitt, alle Nachkommastellen), Richtung, Dienst und Inhalt =
    dasselbe Ereignis doppelt protokolliert. Spätere bekommen `doppel_von`; ohne Zeit nie doppel."""
    erste: dict[tuple[str, str, str, str], int] = {}
    for t in telegramme:
        if not t.zeit_roh:
            continue
        schluessel = (t.zeit_roh, t.richtung, t.dienst, t.xml)
        if schluessel in erste:
            t.doppel_von = erste[schluessel]
        else:
            erste[schluessel] = t.nummer
