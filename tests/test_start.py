"""Die App startet und alle Seiten sind erreichbar."""

from __future__ import annotations

import socket
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vdv_view import __version__
from vdv_view.app import erstelle_app
from vdv_view.konfiguration import lade_konfiguration
from vdv_view.start import main


def test_startseite_zeigt_titel_und_umgelenkte_ordner(umgelenkte_ordner: Path) -> None:
    client = TestClient(erstelle_app(lade_konfiguration()))
    antwort = client.get("/")
    assert antwort.status_code == 200
    assert "VDV-Meldungen prüfen" in antwort.text
    assert str(umgelenkte_ordner / "quellen") in antwort.text  # Hinweis: keine Schemas geladen
    assert 'type="file"' in antwort.text and "<textarea" in antwort.text
    assert antwort.text.count("<h1>") == 1


def test_gesund_und_stil_erreichbar() -> None:
    client = TestClient(erstelle_app())
    assert client.get("/gesund").json() == {"zustand": "ok", "version": __version__}
    assert client.get("/statisch/stil.css").status_code == 200


def test_unbekannte_seite_gibt_404() -> None:
    assert TestClient(erstelle_app()).get("/gibt-es-nicht").status_code == 404


def test_selbsttest_startet_und_beendet(
    umgelenkte_ordner: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(umgelenkte_ordner / "appdata"))
    assert main(["--selbsttest"]) == 0
    protokoll = (umgelenkte_ordner / "appdata" / "VDV-View" / "vdv-view.log").read_text("utf-8")
    assert "Selbsttest bestanden" in protokoll


def test_belegter_port_wird_sauber_gemeldet(
    umgelenkte_ordner: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(umgelenkte_ordner / "appdata"))
    with socket.socket() as belegt:
        belegt.bind(("127.0.0.1", 0))
        belegt.listen()
        monkeypatch.setenv("VDV_VIEW_PORT", str(belegt.getsockname()[1]))
        assert main(["--ohne-browser"]) == 2
