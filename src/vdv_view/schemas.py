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
        verzeichnis = quellen_ordner / "verzeichnis.json"
        if verzeichnis.exists():
            daten = json.loads(verzeichnis.read_text(encoding="utf-8"))
            self._pfade = {v: quellen_ordner / i["haupt_xsd"] for v, i in daten.items()}

    @property
    def vorhanden(self) -> bool:
        return bool(self._pfade)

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
    passend: list[str] = field(default_factory=list)  # Versionen mit bester Trefferquote
    quote: dict[str, float] = field(default_factory=dict)


def erkenne_version(
    telegramme: list[Telegramm], verzeichnis: SchemaVerzeichnis, vorgabe: str = ""
) -> VersionsErgebnis:
    """Vorgabe > Prüfvermerk > Probe gegen alle ladbaren Schemas.

    Bei Gleichstand gewinnt die älteste Version: Sie ist die strengste, zu der die Probe passt.
    """
    if vorgabe:
        return VersionsErgebnis(vorgabe, "von Hand gewählt")
    vermerke = Counter(
        normalisiere_version(t.vermerk_version) for t in telegramme if t.vermerk_version
    )
    vermerke.pop("", None)
    if vermerke:
        version = vermerke.most_common(1)[0][0]
        return VersionsErgebnis(version, "aus dem Prüfvermerk des Überwachungswerkzeugs")
    if not verzeichnis.vorhanden:
        return VersionsErgebnis("", "keine XSD-Schemas geladen")
    lesbar = [t.wurzel for t in telegramme if t.wurzel is not None]
    if not lesbar:
        return VersionsErgebnis("", "keine lesbaren Telegramme")
    schritt = max(1, len(lesbar) // PROBE_GROESSE)
    probe = lesbar[::schritt][:PROBE_GROESSE]
    quote: dict[str, float] = {}
    for version in verzeichnis.nutzbare_versionen():
        schema = verzeichnis.schema(version)
        assert schema is not None  # noqa: S101 – durch nutzbare_versionen sichergestellt
        gueltig = sum(1 for wurzel in probe if schema.validate(wurzel))
        quote[version] = gueltig / len(probe)
    if not quote:
        return VersionsErgebnis("", "kein Schema ladbar")
    beste = max(quote.values())
    passend = [v for v in VERSIONEN if quote.get(v) == beste]
    return VersionsErgebnis(
        passend[0],
        f"erkannt durch Probe mit {len(probe)} Telegrammen ({beste:.0%} gültig)",
        passend,
        quote,
    )
