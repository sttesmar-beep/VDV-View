"""Ereignisse des Überwachungswerkzeugs ohne VDV-XML: übersetzen, zusammenfassen, prüfen (W1–W3).

Das Werkzeug (Datendrehscheibe) schreibt in den CSV-Export eigene Zeilen: Zuordnungsfehler seiner
Stammdaten (MAPPING_ERROR), Abo-Status, Verbindungsfehler, Logs. Die Texte sind englisch oder in
einem eigenen Klammerformat; hier werden sie ins Deutsche gebracht.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from lxml import etree

from vdv_view.einlesen import Telegramm, Werkzeugereignis
from vdv_view.fahrten import Fahrt, zeilenbereich
from vdv_view.kommunikation import ortszeit
from vdv_view.pruefung import HINWEIS, WARNUNG, Befund

ART_NAMEN = {
    "MAPPING_ERROR": "Zuordnungsfehler",
    "SUBSCRIPTION_FAILURE": "Abo-Fehler",
    "SUBSCRIPTION_STATUS_MSG": "Abo-Status",
    "CONNECTION_ERROR": "Verbindungsfehler",
    "PERFORMANCE_ERROR": "Zeitüberschreitung",
    "SERVICE_START_STOP_MSG": "Dienst gestoppt/gestartet",
    "SYSTEM_LOG": "Systemprotokoll",
    "CONTENT_ERROR": "Inhaltsfehler",
}

# Schlüssel im Klammerformat der Abo-Statusmeldungen
STATUS_TEXTE = {
    "all_subscriptions_cancelled": "alle Abos gekündigt",
    "subscription_meta_data_unknown": "Abo-Metadaten unbekannt",
    "masterdata_type_meta_data_azb": "Stammdaten Anzeiger (AZB)",
    "subscription_producer_has_no_subscription": "Lieferant hat kein Abo",
}

_FEHLER_EINTRAG = re.compile(
    r"Missing (stop_point|published_line_name): '(.*?)' \(referenced by: ([^)]*)\)"
)
_STOP_ID = re.compile(r"'stopId':\s*([^,}\s]+)")
_STATUS_TEIL = re.compile(r"<###V>(\w+)'''|<###T>Q<\(\(\(>'''(.*?)'''")
_START_DIENST = re.compile(
    r"Bisheriger StartDienstZst: (.+?)\+\d\d:\d\d\s*Neuer StartDienstZst: (.+?)\+\d\d:\d\d"
    r"(?:\s*Zeitpunkt frühester AboAntwort: (.+?)\+\d\d:\d\d)?"
)
_VERBINDUNG = re.compile(
    r"Request URL: (\S+?)/?Error message: (.*?)(?:The error signals|$)", re.DOTALL
)
_INHALT_VERSION = re.compile(r"VDVVersion: (\S+?)(?=Line \d+:)")
_INHALT_STELLE = re.compile(
    r"Line (\d+): (?:[\w.-]+: )?(.*?)(?=Line \d+: |<\?xml|<\w|$)", re.DOTALL
)


def _inhaltsfehler(text: str) -> tuple[str, dict[str, list[str]]] | None:
    """(Version, Meldung → Zeilen) eines CONTENT_ERROR; eine Meldung kann mehrere Stellen nennen."""
    version = _INHALT_VERSION.search(text)
    if version is None:
        return None
    je_meldung: dict[str, list[str]] = {}
    for zeile, meldung in _INHALT_STELLE.findall(text[version.end() :]):
        je_meldung.setdefault(meldung.strip(), []).append(zeile)
    return (version.group(1), je_meldung) if je_meldung else None


def inhaltsfehler_kern(ereignis: Werkzeugereignis) -> str:
    """Inhaltsfehler ohne Zeilennummern – gleich für alle Meldungen mit denselben Fehlern."""
    stellen = _inhaltsfehler(ereignis.text)
    if stellen is None:
        return uebersetze(ereignis)
    version, je_meldung = stellen
    return f"Schemafehler laut Werkzeug ({version}): {'; '.join(je_meldung)}"


def art_name(art: str) -> str:
    """Deutscher Name der Ereignisart; unbekannte bleiben, wie sie sind."""
    return ART_NAMEN.get(art, art)


def zuordnungsfehler(text: str) -> list[tuple[str, str, tuple[str, ...]]]:
    """(„Halt“ oder „Linie“, Kennung, verweisende Fahrten) je Eintrag eines MAPPING_ERROR."""
    ergebnis = []
    for treffer in _FEHLER_EINTRAG.finditer(text):
        art, wert, verweise = treffer.groups()
        if art == "stop_point":
            stop = _STOP_ID.search(wert)
            kennung, art_de = (stop.group(1) if stop else wert), "Halt"
        else:
            kennung, art_de = wert, "Linie"
        fahrten = tuple(v.strip() for v in verweise.split(",") if v.strip())
        ergebnis.append((art_de, kennung, fahrten))
    return ergebnis


def _fahrten_text(fahrten: tuple[str, ...]) -> str:
    return f"{'Fahrten' if len(fahrten) > 1 else 'Fahrt'} {', '.join(fahrten)}"


def _status(text: str) -> str:
    teile: list[str] = []
    for schluessel, wert in _STATUS_TEIL.findall(text):
        if schluessel:
            teile.append(STATUS_TEXTE.get(schluessel, schluessel.replace("_", " ")))
        elif wert and teile:
            teile[-1] += f": {wert}"
    return ", ".join(teile)  # nichts Lesbares: leer, das Original bleibt am Ereignis


def uebersetze(ereignis: Werkzeugereignis) -> str:
    """Deutscher Text der Meldung; Unbekanntes bleibt im Original."""
    text = ereignis.text.strip()
    if not text:
        return ""
    if ereignis.art == "MAPPING_ERROR" and (eintraege := zuordnungsfehler(text)):
        return "; ".join(
            f"{'Halt' if art == 'Halt' else 'Linienname'} {kennung} nicht zugeordnet "
            f"({_fahrten_text(fahrten)})"
            for art, kennung, fahrten in eintraege
        )
    if text.startswith("<#*#*>"):
        return _status(text)
    if treffer := _START_DIENST.search(text):
        alt, neu, frueh = treffer.groups()
        zusatz = f" (früheste Abo-Antwort {frueh})" if frueh else ""
        return f"Partner neu gestartet: StartDienstZst {alt} → {neu}{zusatz}"
    if ereignis.art == "CONNECTION_ERROR" and (treffer := _VERBINDUNG.search(text)):
        adresse, meldung = treffer.groups()
        meldung = meldung.strip()
        if ziel := re.match(r"Timeout connecting to \[/?(.*?)\]", meldung):
            meldung = f"Zeitüberschreitung beim Verbindungsaufbau zu {ziel.group(1)}"
        return f"Anfrage fehlgeschlagen: {meldung} ({adresse})"
    if treffer := re.match(
        r"Anfang des Logs für Abo (\S+?):\s*Vorliegende Konfiguration:\s*", text
    ):
        # Paare der Form Schluessel "Wert": Komma nach jedem schließenden Anführungszeichen
        rest = re.sub(r'"(?=\w+\s+")', '", ', text[treffer.end() :])
        return f"Protokoll für Abo {treffer.group(1)} – Konfiguration: {rest}"
    if text == "Status: FAILED":
        return "Status: fehlgeschlagen"
    if ereignis.art == "CONTENT_ERROR" and (stellen := _inhaltsfehler(text)):
        version, je_meldung = stellen
        teile = [f"Zeile {', '.join(z)}: {m}" for m, z in je_meldung.items()]
        return f"Schemafehler laut Werkzeug ({version}), {'; '.join(teile)}"
    return text


# ----------------------------------------------------------------------------- Zusammenfassen
STOERUNG_PAUSE = timedelta(
    minutes=2
)  # längere Pause = neue Störung (DFI-Timeouts kommen minütlich)
# Störung: Abo-Fehler, Verbindungsfehler, Zeitüberschreitung, Neustart des Dienstes (beendet Abos)
FEHLER_ARTEN = (
    "SUBSCRIPTION_FAILURE",
    "CONNECTION_ERROR",
    "PERFORMANCE_ERROR",
    "SERVICE_START_STOP_MSG",
)
ABO_GRUPPE = "Abo und Verbindung"
INHALT_GRUPPE = "Inhaltsfehler (Schemaprüfung des Werkzeugs)"
SONSTIGE_GRUPPE = "Sonstige"
OHNE_LINIE = "unbekannt"
TEXTE_MAX = 3  # so viele verschiedene Texte je Störung


@dataclass
class WerkzeugZeile:
    """Gleiche Meldungen bzw. eine Abo-Störung, zusammengefasst."""

    art: str  # Zuordnungsfehler, Abo-Störung, Abo-Ereignis, Inhaltsfehler
    text: str
    fehler: bool
    ereignisse: list[Werkzeugereignis] = field(default_factory=list)
    fahrten: list[tuple[str, int]] = field(default_factory=list)  # (Fahrt, Fahrtseite; 0 = keine)

    @property
    def anzahl(self) -> int:
        return len(self.ereignisse)

    @property
    def erste(self) -> datetime | None:
        return min((e.zeit for e in self.ereignisse if e.zeit), default=None)

    @property
    def letzte(self) -> datetime | None:
        return max((e.zeit for e in self.ereignisse if e.zeit), default=None)


@dataclass
class WerkzeugGruppe:
    titel: str
    zeilen: list[WerkzeugZeile]

    @property
    def anzahl(self) -> int:
        return sum(z.anzahl for z in self.zeilen)


def sortiere(ereignisse: list[Werkzeugereignis]) -> list[Werkzeugereignis]:
    """Zeitlich, ohne Zeit zuletzt; bei gleicher Zeit in Reihenfolge der Datei."""
    return sorted(
        ereignisse,
        key=lambda w: (w.zeit is None, w.zeit.timestamp() if w.zeit else 0.0, w.quelle, w.position),
    )


def finde_fahrt(verweis: str, fahrten: list[Fahrt]) -> tuple[int, Fahrt] | None:
    """Fahrt zu einem Verweis des Werkzeugs („FahrtBezeichner-JJJJ-MM-TT“); (Nummer, Fahrt)."""
    treffer = re.fullmatch(r"(.+)-(\d{4}-\d\d-\d\d)", verweis.strip())
    bezeichner, tag = treffer.groups() if treffer else (verweis.strip(), "")
    for nummer, fahrt in enumerate(fahrten, start=1):
        if fahrt.fahrt == bezeichner and fahrt.betriebstag.startswith(tag):
            return nummer, fahrt
    return None


def stoerungen(ereignisse: list[Werkzeugereignis]) -> list[list[Werkzeugereignis]]:
    """Abo- und Verbindungsereignisse je Dienst; höchstens STOERUNG_PAUSE auseinander = eine Gruppe.

    Zeitlich sortiert nach dem ersten Ereignis (bei gleicher Zeit nach Dienst).
    """
    offen: dict[str, list[Werkzeugereignis]] = {}
    gruppen: list[list[Werkzeugereignis]] = []
    for e in sortiere([e for e in ereignisse if e.art not in ("MAPPING_ERROR", "CONTENT_ERROR")]):
        gruppe = offen.get(e.dienst)
        vorher = gruppe[-1] if gruppe else None
        if gruppe and vorher and e.zeit and vorher.zeit and e.zeit - vorher.zeit <= STOERUNG_PAUSE:
            gruppe.append(e)
        else:
            offen[e.dienst] = [e]
            gruppen.append(offen[e.dienst])
    gruppen.sort(
        key=lambda g: (g[0].zeit is None, g[0].zeit.timestamp() if g[0].zeit else 0.0, g[0].dienst)
    )
    return gruppen


def ist_stoerung(gruppe: list[Werkzeugereignis]) -> bool:
    """Fehler, Verbindungsabbruch, Dienst-Neustart oder gekündigte Abos (nicht nur Status/Log)."""
    return any(e.art in FEHLER_ARTEN or "all_subscriptions_cancelled" in e.text for e in gruppe)


def beschreibe_stoerung(gruppe: list[Werkzeugereignis]) -> str:
    """„Abo-Fehler 1×, … – deutsche Texte (verschiedene, höchstens TEXTE_MAX)“."""
    zaehler: dict[str, int] = {}
    for e in gruppe:
        zaehler[art_name(e.art)] = zaehler.get(art_name(e.art), 0) + 1
    texte: list[str] = []
    muster: set[str] = set()
    for e in gruppe:
        deutsch = uebersetze(e)
        kern = re.sub(r"\d+", "#", deutsch)
        if deutsch and kern not in muster:
            muster.add(kern)
            texte.append(deutsch)
    anzahl = ", ".join(f"{art} {n}×" for art, n in zaehler.items())
    if len(texte) > TEXTE_MAX:
        texte = [*texte[:TEXTE_MAX], f"{len(texte) - TEXTE_MAX} weitere"]
    return f"{anzahl} – {'; '.join(texte)}" if texte else anzahl


def stoerung_text(gruppe: list[Werkzeugereignis]) -> str:
    """„Abo-Störung AUS um 17:05:49 (bis 17:06:04): …“ – für Befund W2 und Zeitleiste."""
    erste, letzte = gruppe[0].zeit, gruppe[-1].zeit
    um = f"um {ortszeit(erste)}" if erste else "ohne Zeit"
    bis = ""
    if erste and letzte and ortszeit(letzte) != ortszeit(erste):
        bis = f" (bis {ortszeit(letzte)})"
    return f"Abo-Störung {gruppe[0].dienst} {um}{bis}: {beschreibe_stoerung(gruppe)}"


def fasse_zusammen(
    ereignisse: list[Werkzeugereignis], fahrten: list[Fahrt], namen: Mapping[str, str]
) -> list[WerkzeugGruppe]:
    """Abo-Störungen, Zuordnungsfehler je Linie (über die genannte Fahrt), Inhaltsfehler."""
    abo = [
        WerkzeugZeile(
            "Abo-Störung" if ist_stoerung(g) else "Abo-Ereignis",
            f"{g[0].dienst or '–'}: {beschreibe_stoerung(g)}",
            ist_stoerung(g),
            g,
        )
        for g in stoerungen(ereignisse)
    ]
    je_linie: dict[str, dict[tuple[str, str], WerkzeugZeile]] = {}
    inhalt: dict[str, WerkzeugZeile] = {}
    sonstige: dict[str, WerkzeugZeile] = {}
    for e in sortiere(ereignisse):
        if e.art == "CONTENT_ERROR":
            text = inhaltsfehler_kern(e)
            inhalt.setdefault(text, WerkzeugZeile("Inhaltsfehler", text, True)).ereignisse.append(e)
            continue
        if e.art == "MAPPING_ERROR" and not zuordnungsfehler(e.text):  # Muster unbekannt
            text = uebersetze(e) or "–"
            sonstige.setdefault(text, WerkzeugZeile(art_name(e.art), text, True)).ereignisse.append(
                e
            )
            continue
        for art, kennung, verweise in zuordnungsfehler(e.text) if e.art == "MAPPING_ERROR" else []:
            for verweis in verweise:
                gefunden = finde_fahrt(verweis, fahrten)
                if art == "Linie":
                    linie = kennung
                    text = f"Linienname {kennung} nicht zugeordnet"
                else:
                    linie = gefunden[1].linie if gefunden else OHNE_LINIE
                    name = namen.get(kennung)
                    text = f"Halt {kennung}{f' ({name})' if name else ''} nicht zugeordnet"
                zeile = je_linie.setdefault(linie, {}).setdefault(
                    (art, kennung), WerkzeugZeile("Zuordnungsfehler", text, True)
                )
                if not zeile.ereignisse or zeile.ereignisse[-1] is not e:
                    zeile.ereignisse.append(e)
                eintrag = (gefunden[1].fahrt, gefunden[0]) if gefunden else (verweis, 0)
                if eintrag not in zeile.fahrten:
                    zeile.fahrten.append(eintrag)
    gruppen = [WerkzeugGruppe(ABO_GRUPPE, abo)] if abo else []
    linien = [
        WerkzeugGruppe(f"Linie {linie}", list(zeilen.values()))
        for linie, zeilen in je_linie.items()
        if linie != OHNE_LINIE
    ]
    linien.sort(key=lambda g: (-g.anzahl, g.titel))
    gruppen += linien
    if OHNE_LINIE in je_linie:
        gruppen.append(WerkzeugGruppe(f"Linie {OHNE_LINIE}", list(je_linie[OHNE_LINIE].values())))
    if inhalt:
        gruppen.append(WerkzeugGruppe(INHALT_GRUPPE, list(inhalt.values())))
    if sonstige:
        gruppen.append(WerkzeugGruppe(SONSTIGE_GRUPPE, list(sonstige.values())))
    return gruppen


# ----------------------------------------------------------------------------- Befunde W1–W3
W1_URSACHE = "Stammdaten der Drehscheibe ergänzen oder Lieferung prüfen"


class _Anker:
    """Telegramm, an dem ein Befund zu einer Werkzeug-Meldung hängt: das letzte davor."""

    def __init__(self, telegramme: list[Telegramm]) -> None:
        mit_zeit = sorted((t for t in telegramme if t.zeit), key=lambda t: (t.zeit or 0, t.nummer))
        self._alle = mit_zeit
        self._zeiten = [t.zeit.timestamp() for t in mit_zeit if t.zeit]
        self._je_dienst: dict[str, tuple[list[float], list[Telegramm]]] = {}
        for t in mit_zeit:
            zeiten, liste = self._je_dienst.setdefault(t.dienst, ([], []))
            zeiten.append(t.zeit.timestamp() if t.zeit else 0.0)
            liste.append(t)

    def davor(self, zeit: datetime | None, dienst: str) -> Telegramm | None:
        """Letztes Telegramm desselben Dienstes bis `zeit` (sonst irgendeines, sonst das erste)."""
        zeiten, liste = self._je_dienst.get(dienst) or (self._zeiten, self._alle)
        if not liste:
            return None
        if zeit is None:
            return liste[0]
        stelle = bisect_right(zeiten, zeit.timestamp())
        return liste[stelle - 1] if stelle else liste[0]


def _ist_halt_zeile(ist_fahrt: etree._Element, halt_id: str) -> int:
    """Zeile des IstHalt mit dieser HaltID (sonst der IstFahrt), damit der Befund am Halt steht."""
    for halt in ist_fahrt.iterfind("{*}IstHalt"):
        kennung = halt.find("{*}HaltID")
        if kennung is not None and (kennung.text or "").strip() == halt_id:
            return zeilenbereich(halt)[0]
    return zeilenbereich(ist_fahrt)[0]


def _w1_ort(
    e: Werkzeugereignis,
    fahrt: Fahrt | None,
    halt_id: str,
    anker: _Anker,
    zeit_je: dict[int, datetime],
) -> tuple[int, int] | None:
    """(Telegramm, Zeile): letzte Meldung der Fahrt bis zum Fehler, sonst Telegramm davor."""
    if fahrt is not None and fahrt.ist_fahrten:
        grenze = e.zeit.timestamp() if e.zeit else float("inf")
        davor = [
            (n, el)
            for n, el in fahrt.ist_fahrten
            if (z := zeit_je.get(n)) and z.timestamp() <= grenze
        ]
        nummer, element = (davor or fahrt.ist_fahrten)[-1]
        return nummer, _ist_halt_zeile(element, halt_id) if halt_id else zeilenbereich(element)[0]
    telegramm = anker.davor(e.zeit, e.dienst)
    return (telegramm.nummer, 0) if telegramm else None


def pruefe_werkzeug(
    ereignisse: list[Werkzeugereignis],
    telegramme: list[Telegramm],
    fahrten: list[Fahrt],
    namen: Mapping[str, str],
    schema_befunde: list[Befund],
) -> list[Befund]:
    """W1 Zuordnungsfehler (je Fahrt einmal), W2 Abo-Störung, W3 Inhaltsfehler laut Werkzeug."""
    if not ereignisse:
        return []
    anker = _Anker(telegramme)
    zeit_je = {t.nummer: t.zeit for t in telegramme if t.zeit}
    befunde: list[Befund] = []
    gemeldet: set[tuple[str, str, str]] = set()
    for e in sortiere(ereignisse):
        for art, kennung, verweise in zuordnungsfehler(e.text) if e.art == "MAPPING_ERROR" else []:
            for verweis in verweise:
                gefunden = finde_fahrt(verweis, fahrten)
                fahrt = gefunden[1] if gefunden else None
                schluessel = (art, kennung, fahrt.schluessel if fahrt else verweis)
                if schluessel in gemeldet:
                    continue
                gemeldet.add(schluessel)
                if art == "Halt":
                    name = namen.get(kennung)
                    was = f"Halt {kennung}{f' ({name})' if name else ''}"
                else:
                    was = f"Linienname {kennung}"
                ort = _w1_ort(e, fahrt, kennung if art == "Halt" else "", anker, zeit_je)
                if ort:
                    text = f"{was} in der Datendrehscheibe nicht zugeordnet – {W1_URSACHE}"
                    befunde.append(Befund("W1", WARNUNG, text, *ort))
    for gruppe in stoerungen(ereignisse):
        telegramm = anker.davor(gruppe[0].zeit, gruppe[0].dienst)
        if not ist_stoerung(gruppe) or telegramm is None:
            continue
        befunde.append(Befund("W2", WARNUNG, stoerung_text(gruppe), telegramm.nummer))
    mit_schemafehler = {b.telegramm for b in schema_befunde}
    for e in sortiere([e for e in ereignisse if e.art == "CONTENT_ERROR"]):
        telegramm = anker.davor(e.zeit, e.dienst)
        if telegramm is None:
            continue
        text = inhaltsfehler_kern(e)
        if telegramm.nummer in mit_schemafehler:
            text += " – unsere Schemaprüfung (A2) meldet dieses Telegramm ebenfalls"
        befunde.append(Befund("W3", HINWEIS, text, telegramm.nummer))
    return befunde
