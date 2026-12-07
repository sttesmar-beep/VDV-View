"""Einheitliches Logging (statt print) – auf die Konsole und in eine Protokolldatei."""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

FORMAT = "%(asctime)s %(levelname)-8s %(name)s: %(message)s"


def protokoll_datei() -> Path:
    """Ablage der Protokolldatei: %LOCALAPPDATA%\\VDV-View bzw. ~/.local/state/vdv-view."""
    basis = os.environ.get("LOCALAPPDATA")
    if basis:
        return Path(basis) / "VDV-View" / "vdv-view.log"
    return Path.home() / ".local" / "state" / "vdv-view" / "vdv-view.log"


def richte_protokoll_ein(stufe: str = "INFO", datei: Path | None = None) -> None:
    """Richtet das Logging ein: Konsole, falls vorhanden, und optional eine Datei."""
    handler: list[logging.Handler] = []
    if sys.stderr is not None:  # ohne Konsole (z. B. pythonw) ist stderr None
        handler.append(logging.StreamHandler())
    if datei is not None:
        datei.parent.mkdir(parents=True, exist_ok=True)
        handler.append(logging.FileHandler(datei, encoding="utf-8"))
    logging.basicConfig(level=stufe, format=FORMAT, handlers=handler, force=True)
