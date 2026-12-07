"""Snapshot-Helfer: vergleicht Text mit einer gespeicherten Datei in tests/snapshots/.

Aktualisieren nur bewusst:  VDV_VIEW_SNAPSHOTS_AKTUALISIEREN=1 uv run pytest
Danach den Unterschied mit `git diff tests/snapshots` lesen.
"""

from __future__ import annotations

import difflib
import os
from pathlib import Path

SNAPSHOT_ORDNER = Path(__file__).parent / "snapshots"
UMGEBUNG_AKTUALISIEREN = "VDV_VIEW_SNAPSHOTS_AKTUALISIEREN"


def pruefe_snapshot(name: str, ist: str) -> None:
    """Vergleicht `ist` mit dem Snapshot `name`; legt ihn beim ersten Mal nicht still an."""
    datei = SNAPSHOT_ORDNER / name
    if os.environ.get(UMGEBUNG_AKTUALISIEREN) == "1":
        datei.parent.mkdir(parents=True, exist_ok=True)
        datei.write_bytes(ist.encode("utf-8"))
        return
    if not datei.exists():
        raise AssertionError(
            f"Snapshot {name} fehlt. Bewusst anlegen mit {UMGEBUNG_AKTUALISIEREN}=1."
        )
    soll = datei.read_bytes().decode("utf-8")
    if soll != ist:
        unterschied = "".join(
            difflib.unified_diff(
                soll.splitlines(keepends=True),
                ist.splitlines(keepends=True),
                fromfile=f"snapshot/{name}",
                tofile="ist",
            )
        )
        raise AssertionError(f"Snapshot {name} weicht ab:\n{unterschied[:4000]}")
