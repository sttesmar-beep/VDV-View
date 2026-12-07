"""Gemeinsame Test-Einstellungen: Tests fassen nie echte Daten oder Quellen an."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from vdv_view.konfiguration import UMGEBUNG_DATEN, UMGEBUNG_QUELLEN


@pytest.fixture(autouse=True)
def umgelenkte_ordner(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Lenkt Daten- und Quellenordner in einen leeren Testordner um."""
    monkeypatch.setenv(UMGEBUNG_DATEN, str(tmp_path / "mitschnitte"))
    monkeypatch.setenv(UMGEBUNG_QUELLEN, str(tmp_path / "quellen"))
    yield tmp_path
