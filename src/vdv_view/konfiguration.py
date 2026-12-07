"""Einstellungen aus Umgebungsvariablen.

Alle Pfade zu echten Daten und zu den VDV-Quellen liegen außerhalb des Repositorys und sind
per Umgebungsvariable umlenkbar (für Tests und für verschiedene Rechner).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

UMGEBUNG_DATEN = "VDV_VIEW_DATEN"
UMGEBUNG_QUELLEN = "VDV_VIEW_QUELLEN"
UMGEBUNG_PORT = "VDV_VIEW_PORT"
UMGEBUNG_PROTOKOLL_STUFE = "VDV_VIEW_PROTOKOLL_STUFE"

STANDARD_ORDNER = Path.home() / "vdv-view"
STANDARD_PORT = 8453
# Nur auf dem eigenen Rechner erreichbar – bewusst fest, nicht einstellbar.
ADRESSE = "127.0.0.1"


@dataclass(frozen=True)
class Konfiguration:
    """Laufzeit-Einstellungen."""

    daten_ordner: Path
    quellen_ordner: Path
    port: int
    protokoll_stufe: str


def lade_konfiguration(umgebung: dict[str, str] | None = None) -> Konfiguration:
    """Liest die Einstellungen aus der Umgebung; fehlende Werte bekommen Standardwerte."""
    werte = dict(os.environ) if umgebung is None else umgebung
    daten = Path(werte.get(UMGEBUNG_DATEN, str(STANDARD_ORDNER / "mitschnitte")))
    quellen = Path(werte.get(UMGEBUNG_QUELLEN, str(STANDARD_ORDNER / "quellen")))
    port_text = werte.get(UMGEBUNG_PORT, str(STANDARD_PORT))
    try:
        port = int(port_text)
    except ValueError as fehler:
        raise ValueError(f"{UMGEBUNG_PORT} ist keine Zahl: {port_text!r}") from fehler
    if not 1024 <= port <= 65535:
        raise ValueError(f"{UMGEBUNG_PORT} muss zwischen 1024 und 65535 liegen: {port}")
    stufe = werte.get(UMGEBUNG_PROTOKOLL_STUFE, "INFO").upper()
    return Konfiguration(
        daten_ordner=daten.expanduser(),
        quellen_ordner=quellen.expanduser(),
        port=port,
        protokoll_stufe=stufe,
    )
