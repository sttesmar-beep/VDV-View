"""Gemeinsame Test-Einstellungen: Tests fassen nie echte Daten oder Quellen an."""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.testdaten import XSD_LOCKER, XSD_STRENG
from vdv_view.konfiguration import UMGEBUNG_DATEN, UMGEBUNG_QUELLEN

# Optional: Ordner mit den echten VDV-XSDs (von vdv-view-quellen) für Integrationstests.
UMGEBUNG_TEST_QUELLEN = "VDV_VIEW_TEST_QUELLEN"


@pytest.fixture(autouse=True)
def umgelenkte_ordner(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Lenkt Daten-, Quellen- und Protokollordner in einen leeren Testordner um."""
    monkeypatch.setenv(UMGEBUNG_DATEN, str(tmp_path / "mitschnitte"))
    monkeypatch.setenv(UMGEBUNG_QUELLEN, str(tmp_path / "quellen"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    for name in (
        "VDV_VIEW_HALTESTELLEN",
        "VDV_VIEW_ZHV",
        "VDV_VIEW_QUITTUNGEN",
        "VDV_VIEW_RTSTATISTIK",
        "VDV_VIEW_RTPROBLEME",
        "VDV_VIEW_RTAENDERUNGEN",
    ):
        monkeypatch.delenv(name, raising=False)  # sonst griffe ein Test auf echte Dateien zu
    yield tmp_path


@pytest.fixture
def test_schemas(tmp_path: Path) -> Path:
    """Quellenordner mit zwei kleinen Test-Schemas (2015a streng, 2017b locker)."""
    ordner = tmp_path / "test-quellen"
    (ordner / "xsd").mkdir(parents=True)
    (ordner / "xsd" / "streng.xsd").write_text(XSD_STRENG, encoding="utf-8")
    (ordner / "xsd" / "locker.xsd").write_text(XSD_LOCKER, encoding="utf-8")
    verzeichnis = {
        "2015a": {"haupt_xsd": "xsd/streng.xsd", "schriften": "", "hinweis": ""},
        "2017b": {"haupt_xsd": "xsd/locker.xsd", "schriften": "", "hinweis": ""},
    }
    (ordner / "verzeichnis.json").write_text(json.dumps(verzeichnis), encoding="utf-8")
    return ordner


@pytest.fixture
def echte_schemas() -> Path:
    """Echte VDV-XSDs, falls VDV_VIEW_TEST_QUELLEN gesetzt ist – sonst Test überspringen."""
    pfad = os.environ.get(UMGEBUNG_TEST_QUELLEN)
    if not pfad or not (Path(pfad) / "verzeichnis.json").exists():
        pytest.skip(f"{UMGEBUNG_TEST_QUELLEN} nicht gesetzt (echte XSDs nicht geladen)")
    return Path(pfad)
