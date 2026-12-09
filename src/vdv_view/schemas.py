"""XSD-Schemas laden, VDV-Version erkennen, Telegramme gegen das Schema prüfen."""

from __future__ import annotations

import json
import logging
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from lxml import etree

from vdv_view.einlesen import Telegramm, sicherer_parser
from vdv_view.quellen import SCHEMAS

log = logging.getLogger(__name__)

VERSIONEN: tuple[str, ...] = tuple(s.version for s in SCHEMAS)  # alt → neu
PROBE_GROESSE = 200
# Versionswarnung, wenn eine andere Version mindestens so viel mehr Probe-Telegramme gültig macht
WARNSCHWELLE = 0.10


def normalisiere_version(text: str) -> str:
    """'V2015a', 'v2015.a', '2017e' → Schreibweise aus VERSIONEN; unbekannt → ''."""
    kurz = re.sub(r"^[vV]", "", text.strip()).lower()
    kandidaten = {v.lower().replace(".", ""): v for v in VERSIONEN}
    return kandidaten.get(kurz.replace(".", ""), "")


class SchemaVerzeichnis:
    """Die geladenen XSD-Stände (aus vdv-view-quellen); Schemas werden bei Bedarf geladen."""

    def __init__(self, quellen_ordner: Path) -> None:
        self.ordner = quellen_ordner
        self._pfade: dict[str, Path] = {}
        self._schemas: dict[str, etree.XMLSchema | None] = {}
        self._elemente: dict[str, frozenset[str]] = {}
        verzeichnis = quellen_ordner / "verzeichnis.json"
        if verzeichnis.exists():
            daten = json.loads(verzeichnis.read_text(encoding="utf-8"))
            self._pfade = {v: quellen_ordner / i["haupt_xsd"] for v, i in daten.items()}

    @property
    def vorhanden(self) -> bool:
        return bool(self._pfade)

    def elemente(self, version: str) -> frozenset[str]:
        """Namen aller im XSD der Version (samt include/import) deklarierten Elemente."""
        if version not in self._elemente:
            namen: set[str] = set()
            offen = [self._pfade[version]] if version in self._pfade else []
            gesehen: set[Path] = set()
            while offen:
                pfad = offen.pop().resolve()
                if pfad in gesehen or not pfad.exists():
                    continue
                gesehen.add(pfad)
                try:
                    baum = etree.parse(str(pfad), sicherer_parser())
                except etree.XMLSyntaxError as fehler:
                    log.warning("XSD %s nicht lesbar: %s", pfad, fehler)
                    continue
                for knoten in baum.iter(etree.Element):
                    art = etree.QName(knoten).localname  # XSD-Namensraum: nur xs:-Elemente
                    if art == "element" and (name := knoten.get("name")):
                        namen.add(name)
                    elif art in ("include", "import"):
                        ort = knoten.get("schemaLocation") or ""
                        if ort and "://" not in ort:
                            offen.append(pfad.parent / ort)
            self._elemente[version] = frozenset(namen)
        return self._elemente[version]

    def schema(self, version: str) -> etree.XMLSchema | None:
        """Kompiliertes Schema oder None (nicht geladen bzw. mit lxml nicht ladbar)."""
        if version not in self._schemas:
            pfad = self._pfade.get(version)
            geladen: etree.XMLSchema | None = None
            if pfad is not None and pfad.exists():
                try:
                    geladen = etree.XMLSchema(etree.parse(str(pfad), sicherer_parser()))
                except (etree.XMLSchemaParseError, etree.XMLSyntaxError) as fehler:
                    log.warning("Schema %s nicht ladbar: %s", version, fehler)
            self._schemas[version] = geladen
        return self._schemas[version]

    def nutzbare_versionen(self) -> list[str]:
        return [v for v in VERSIONEN if v in self._pfade and self.schema(v) is not None]


@dataclass
class VersionsErgebnis:
    """Welche Version geprüft wird und warum."""

    version: str
    grund: str
    passend: list[str] = field(default_factory=list)  # beste Quote, davon die wenigsten Fehler
    quote: dict[str, float] = field(default_factory=dict)  # Anteil gültiger Probe-Telegramme
    probe: int = 0  # Anzahl Telegramme der Probe
    fehler: dict[str, int] = field(default_factory=dict)  # Fehlermeldungen in der Probe
    verdacht: str = ""  # nach der vollen Prüfung vermutete Version (pruefung.vermutete_version)

    @property
    def besser(self) -> str:
        """Deutlich besser passende Version (älteste der besten) oder ''.

        Nur wenn die geprüfte Version selbst in der Probe bewertet wurde und eine andere
        Version mindestens WARNSCHWELLE mehr Telegramme gültig macht.
        """
        if self.version not in self.quote or not self.passend:
            return ""
        beste = self.passend[0]
        if self.quote[beste] - self.quote[self.version] >= WARNSCHWELLE:
            return beste
        return ""

    @property
    def empfehlung(self) -> str:
        """Version für „Neu prüfen mit …“: laut Probe deutlich besser, sonst laut Befunden.

        Die Version laut Befunden nur, wenn sie in der Probe nicht schlechter abschneidet – sonst
        mischt der Sender Versionen, und eine Neuprüfung brächte nur andere Fehler.
        """
        if self.besser:
            return self.besser
        if not self.verdacht or self.verdacht == self.version:
            return ""
        if self.quote.get(self.verdacht, 0.0) < self.quote.get(self.version, 0.0):
            return ""
        return self.verdacht


@dataclass
class Probe:
    """Ergebnis der Stichprobe je Version."""

    quote: dict[str, float]
    fehler: dict[str, int]
    anzahl: int
    arten: int


def ziehe_probe(telegramme: list[Telegramm]) -> tuple[list[etree._Element], int]:
    """Bis zu PROBE_GROESSE Telegramme, gleichmäßig auf die Telegrammarten verteilt und je Art
    gleichmäßig über den Mitschnitt – so sind auch Antworten vertreten, wenn Anfragen und
    Antworten sich abwechseln (ein fester Schritt traf sonst nur Anfragen)."""
    je_art: dict[str, list[etree._Element]] = {}
    for t in telegramme:
        if t.wurzel is not None:
            je_art.setdefault(t.art, []).append(t.wurzel)
    if not je_art:
        return [], 0
    anteil = max(1, PROBE_GROESSE // len(je_art))
    probe: list[etree._Element] = []
    for art in sorted(je_art):
        liste = je_art[art]
        schritt = max(1, len(liste) // anteil)
        probe += liste[::schritt][:anteil]
    return probe[: max(PROBE_GROESSE, len(je_art))], len(je_art)


def probiere_versionen(telegramme: list[Telegramm], verzeichnis: SchemaVerzeichnis) -> Probe:
    """Anteil gültiger Telegramme und Zahl der Fehlermeldungen je ladbarer Version."""
    if not verzeichnis.vorhanden:
        return Probe({}, {}, 0, 0)
    probe, arten = ziehe_probe(telegramme)
    if not probe:
        return Probe({}, {}, 0, 0)
    quote: dict[str, float] = {}
    fehler: dict[str, int] = {}
    for version in verzeichnis.nutzbare_versionen():
        schema = verzeichnis.schema(version)
        assert schema is not None  # noqa: S101 – durch nutzbare_versionen sichergestellt
        gueltig = 0
        fehler[version] = 0
        for wurzel in probe:
            if schema.validate(wurzel):
                gueltig += 1
            else:
                fehler[version] += len(schema.error_log)  # type: ignore[arg-type]  # lxml-stubs unvollständig
        quote[version] = gueltig / len(probe)
    return Probe(quote, fehler, len(probe), arten)


def _xsd_version(telegramme: list[Telegramm]) -> str:
    """Häufigste bekannte XSDVersionID aus AboAnfrage/AboAntwort (ab 2015a vorgesehen)."""
    zaehler = Counter(
        normalisiere_version(t.wurzel.get("XSDVersionID") or "")
        for t in telegramme
        if t.wurzel is not None and t.art in ("AboAnfrage", "AboAntwort")
    )
    zaehler.pop("", None)
    return zaehler.most_common(1)[0][0] if zaehler else ""


def erkenne_version(
    telegramme: list[Telegramm], verzeichnis: SchemaVerzeichnis, vorgabe: str = ""
) -> VersionsErgebnis:
    """Vorgabe > XSDVersionID > Prüfvermerk > Probe gegen alle ladbaren Schemas.

    Die Probe wertet die Quote gültiger Telegramme; bei gleicher Quote gewinnt die Version mit
    weniger Fehlermeldungen, danach die älteste (die strengste, zu der die Probe passt).
    Die Probe läuft immer, damit eine offensichtlich falsche Version auffällt (siehe besser).
    """
    probe = probiere_versionen(telegramme, verzeichnis)
    quote, fehler = probe.quote, probe.fehler
    beste = max(((q, -fehler[v]) for v, q in quote.items()), default=(0.0, 0))
    passend = [v for v in VERSIONEN if v in quote and (quote[v], -fehler[v]) == beste]

    def ergebnis(version: str, grund: str) -> VersionsErgebnis:
        return VersionsErgebnis(version, grund, passend, quote, probe.anzahl, fehler)

    if vorgabe:
        return ergebnis(vorgabe, "von Hand gewählt")
    if gesendet := _xsd_version(telegramme):
        return ergebnis(gesendet, "aus XSDVersionID der Abo-Telegramme")
    vermerke = Counter(
        normalisiere_version(t.vermerk_version) for t in telegramme if t.vermerk_version
    )
    vermerke.pop("", None)
    if vermerke:
        return ergebnis(
            vermerke.most_common(1)[0][0], "aus dem Prüfvermerk des Überwachungswerkzeugs"
        )
    if not verzeichnis.vorhanden:
        return ergebnis("", "keine XSD-Schemas geladen")
    if not probe.anzahl:
        return ergebnis("", "keine lesbaren Telegramme")
    if not quote:
        return ergebnis("", "kein Schema ladbar")
    arten = f" aus {probe.arten} Telegrammart{'en' if probe.arten != 1 else ''}"
    return ergebnis(
        passend[0],
        f"erkannt durch Probe mit {probe.anzahl} Telegrammen{arten} ({beste[0]:.0%} gültig)",
    )
