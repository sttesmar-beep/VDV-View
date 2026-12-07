"""VDV-Schriften und XSD-Schemas vom VDV laden.

Die Dateien kommen nie ins Repository. Sie werden in einen Ordner außerhalb geladen
(Standard: ~/vdv-view/quellen, umlenkbar über VDV_VIEW_QUELLEN).

Aufbau des Zielordners:
    xsd/<version>/...        entpackte Schemas, je Version ein Ordner
    xsd/<version>.zip        Original-Download
    schriften/<datei>.pdf    VDV-Schriften
    verzeichnis.json         Version -> Haupt-XSD (für die spätere Versionserkennung)
"""

from __future__ import annotations

import argparse
import json
import logging
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from urllib.parse import quote
from urllib.request import urlopen

from vdv_view.konfiguration import lade_konfiguration
from vdv_view.protokoll import richte_protokoll_ein

log = logging.getLogger(__name__)

VDV_BASIS = "https://www.vdv.de/"
ZEITLIMIT_SEKUNDEN = 120


@dataclass(frozen=True)
class Schema:
    """Ein XSD-Stand von VDV 453 inkl. 454."""

    version: str
    pfad: str  # Pfad auf vdv.de
    haupt_xsd: str  # Dateiname der Haupt-XSD im ZIP (wird rekursiv gesucht)
    schriften: str  # zugehörige Schriften, nur zur Information
    hinweis: str = ""


@dataclass(frozen=True)
class Schrift:
    """Eine VDV-Schrift als PDF."""

    name: str
    pfad: str


SCHEMAS: tuple[Schema, ...] = (
    Schema(
        "2.3.2b",
        "xml-schema-vom-4.7.2013.zipx",
        "VDV453_incl_454_V2.3.2b_ohne_SIRI.xsd",
        "453 v2.3.2 / 454 v1.2.2",
    ),
    Schema(
        "2.3b",
        "vdv-453-v2-3b.zipx",
        "VDV453_incl_454_V2.3b.xsd",
        "453 v2.3 / 454 v1.2",
        "lässt sich mit lxml nicht laden (SIRI-Teile unvollständig)",
    ),
    Schema(
        "2.3d",
        "xml-schema-version-2.3d.zipx",
        "VDV453_incl_454_V2.3d.xsd",
        "453 v2.3 / 454 v1.2",
        "lässt sich mit lxml nicht laden (SIRI-Teile unvollständig)",
    ),
    Schema(
        "2.3f",
        "vdv453-incl-454-v2.3f-ohne-siri.zipx",
        "VDV453_incl_454_V2.3f_ohne_SIRI.xsd",
        "453 v2.3 / 454 v1.2",
    ),
    Schema(
        "2015a",
        "vdv453-incl-454-v2015.a-ohne-siri-20150630.zipx",
        "VDV453_incl_454_V2015.a_ohne_SIRI_20150630.xsd",
        "453 v2.4 / 454 v2.0",
    ),
    Schema(
        "2017b",
        "xsd-453-454-2017b.zipx",
        "VDV453_incl_454_V2017.b_ohne_SIRI.xsd",
        "453 v2.5 / 454 v2.1",
    ),
    Schema(
        "2017c",
        "vdv453-incl-454-v2017c.zipx",
        "VDV453_incl_454_V2017.c_ohne_SIRI.xsd",
        "453 v2.5 / 454 v2.1",
    ),
    Schema(
        "2017d",
        "vdv453-incl-454-v2017d.xsd.zipx",
        "VDV453_incl_454_V2017.d_ohne_SIRI.xsd",
        "453 v2.6 / 454 v2.2",
    ),
    Schema(
        "2017e",
        "vdv453-incl-454-v2017e.xsd.zipx",
        "VDV453_incl_454_V2017.e_ohne_SIRI.xsd",
        "453 v2.6.1 / 454 v2.2.1",
    ),
    Schema(
        "3.0.03a",
        "vdv453-incl-454-v3.0.03.a.zipx",
        "VDV453_incl_454_V3.0.03.a.xsd",
        "453 v3.0 / 454 v3.0",
        "lässt sich mit lxml nicht laden (SIRI-Teile unvollständig)",
    ),
    Schema(
        "3.0.04",
        "vdv453-incl-454-v3.0.04.zipx",
        "VDV453_incl_454_V3.0.04.xsd",
        "453 v3.0 / 454 v3.0",
        "lässt sich mit lxml nicht laden (SIRI-Teile unvollständig)",
    ),
    Schema(
        "3.1.0",
        "vdv453-incl-454-v3.1.0-v12.zipx",
        "VDV453_incl_454_V3.1.0_v12.xsd",
        "453 v3.1.0 / 454 v3.1.0",
    ),
)

SCHRIFTEN: tuple[Schrift, ...] = (
    Schrift("VDV453_v2.3.2.pdf", "453v2.3.2-sds.pdf.pdfx"),
    Schrift("VDV453_v2.4.pdf", "453v24-sds.pdfx"),
    Schrift("VDV453_v2.5.pdf", "453v25-sds.pdfx"),
    Schrift("VDV453_v2.6.pdf", "453v2.6-sds.pdfx"),
    Schrift("VDV453_v2.6.1.pdf", "vdv-schrift-453-v2.6.1-de.pdfx"),
    Schrift("VDV453_v3.0.pdf", "downloads/4337/453v3.0 SDS/forced"),
    Schrift("VDV453_v3.1.0.pdf", "downloads/6116/453v3.1.0 SDS/forced"),
    Schrift("VDV454_v1.2.2.pdf", "454v1.2.2-sds.pdf.pdfx"),
    Schrift("VDV454_v2.0.pdf", "454v2.0-sd.pdfx"),
    Schrift("VDV454_v2.1.pdf", "454v2.1-sds.pdfx"),
    Schrift("VDV454_v2.2.pdf", "454v2.2-sds.pdfx"),
    Schrift("VDV454_v2.2.1.pdf", "454v2.2.1-sd.pdfx"),
    Schrift("VDV454_v3.0.pdf", "downloads/4336/454v3.0 SDS/forced"),
    Schrift("VDV454_v3.1.0.pdf", "downloads/6118/454v3.1.0 SDS/forced"),
)

Laden = Callable[[str], bytes]


class QuellenFehler(Exception):
    """Fehler beim Laden oder Entpacken einer Quelle."""


def url_fuer(pfad: str) -> str:
    """Baut die https-Adresse auf vdv.de; Leerzeichen werden kodiert."""
    url = VDV_BASIS + quote(pfad, safe="/.-_")
    if not pfad.startswith("downloads/"):
        url += "?forced=true"
    return url


def lade_aus_netz(url: str) -> bytes:
    """Lädt eine Datei; nur https ist erlaubt."""
    if not url.startswith("https://"):
        raise QuellenFehler(f"Nur https-Adressen erlaubt: {url}")
    with urlopen(url, timeout=ZEITLIMIT_SEKUNDEN) as antwort:  # noqa: S310 – https geprüft
        daten: bytes = antwort.read()
    return daten


def entpacke_sicher(zip_datei: Path, ziel: Path) -> None:
    """Entpackt ein ZIP; Einträge außerhalb des Zielordners werden abgelehnt."""
    ziel.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_datei) as archiv:
        for eintrag in archiv.infolist():
            teil = PurePosixPath(eintrag.filename)
            if teil.is_absolute() or ".." in teil.parts:
                raise QuellenFehler(f"Unsicherer Pfad im ZIP {zip_datei.name}: {eintrag.filename}")
            if eintrag.is_dir():
                continue
            datei = ziel.joinpath(*teil.parts)
            datei.parent.mkdir(parents=True, exist_ok=True)
            datei.write_bytes(archiv.read(eintrag))


def finde_haupt_xsd(ordner: Path, name: str) -> Path:
    """Sucht die Haupt-XSD rekursiv (manche ZIPs haben Unterordner)."""
    treffer = sorted(ordner.rglob(name))
    if not treffer:
        raise QuellenFehler(f"{name} nicht in {ordner} gefunden")
    return treffer[0]


def lade_quellen(
    ziel: Path,
    *,
    nur_xsd: bool = False,
    neu_laden: bool = False,
    laden: Laden = lade_aus_netz,
) -> dict[str, int]:
    """Lädt alle Schemas (und optional Schriften) nach `ziel`. Wiederholbar.

    Gibt Zähler zurück: geladen, vorhanden (übersprungen).
    """
    zaehler = {"geladen": 0, "vorhanden": 0}
    xsd_ordner = ziel / "xsd"
    xsd_ordner.mkdir(parents=True, exist_ok=True)
    verzeichnis: dict[str, dict[str, str]] = {}

    for schema in SCHEMAS:
        zip_datei = xsd_ordner / f"{schema.version}.zip"
        if zip_datei.exists() and not neu_laden:
            zaehler["vorhanden"] += 1
        else:
            log.info("Lade XSD %s", schema.version)
            zip_datei.write_bytes(laden(url_fuer(schema.pfad)))
            zaehler["geladen"] += 1
        if not zipfile.is_zipfile(zip_datei):
            raise QuellenFehler(f"{zip_datei.name} ist kein gültiges ZIP")
        version_ordner = xsd_ordner / schema.version
        entpacke_sicher(zip_datei, version_ordner)
        haupt = finde_haupt_xsd(version_ordner, schema.haupt_xsd)
        verzeichnis[schema.version] = {
            "haupt_xsd": haupt.relative_to(ziel).as_posix(),
            "schriften": schema.schriften,
            "hinweis": schema.hinweis,
        }

    (ziel / "verzeichnis.json").write_text(
        json.dumps(verzeichnis, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    if not nur_xsd:
        schrift_ordner = ziel / "schriften"
        schrift_ordner.mkdir(parents=True, exist_ok=True)
        for schrift in SCHRIFTEN:
            datei = schrift_ordner / schrift.name
            if datei.exists() and not neu_laden:
                zaehler["vorhanden"] += 1
                continue
            log.info("Lade Schrift %s", schrift.name)
            inhalt = laden(url_fuer(schrift.pfad))
            if not inhalt.startswith(b"%PDF"):
                raise QuellenFehler(f"{schrift.name}: Antwort ist kein PDF")
            datei.write_bytes(inhalt)
            zaehler["geladen"] += 1
    return zaehler


def main(argumente: list[str] | None = None) -> None:
    """Befehl `vdv-view-quellen`."""
    parser = argparse.ArgumentParser(
        prog="vdv-view-quellen", description="VDV-Schriften und XSD-Schemas vom VDV laden."
    )
    parser.add_argument("--ziel", type=Path, help="Zielordner (Standard: VDV_VIEW_QUELLEN)")
    parser.add_argument("--nur-xsd", action="store_true", help="nur Schemas, keine PDFs")
    parser.add_argument("--neu", action="store_true", help="vorhandene Dateien neu laden")
    optionen = parser.parse_args(argumente)
    konf = lade_konfiguration()
    richte_protokoll_ein(konf.protokoll_stufe)
    ziel = optionen.ziel or konf.quellen_ordner
    zaehler = lade_quellen(ziel, nur_xsd=optionen.nur_xsd, neu_laden=optionen.neu)
    log.info(
        "Fertig: %d geladen, %d schon vorhanden – Ordner %s",
        zaehler["geladen"],
        zaehler["vorhanden"],
        ziel,
    )


if __name__ == "__main__":
    main()
