"""Die App startet und alle Seiten sind erreichbar."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from vdv_view import __version__
from vdv_view.app import erstelle_app
from vdv_view.konfiguration import lade_konfiguration


def test_startseite_zeigt_titel_und_umgelenkte_ordner(umgelenkte_ordner: Path) -> None:
    client = TestClient(erstelle_app(lade_konfiguration()))
    antwort = client.get("/")
    assert antwort.status_code == 200
    assert "VDV-Meldungen prüfen" in antwort.text
    assert str(umgelenkte_ordner / "mitschnitte") in antwort.text
    assert antwort.text.count("<h1>") == 1


def test_gesund_und_stil_erreichbar() -> None:
    client = TestClient(erstelle_app())
    assert client.get("/gesund").json() == {"zustand": "ok", "version": __version__}
    assert client.get("/statisch/stil.css").status_code == 200


def test_unbekannte_seite_gibt_404() -> None:
    assert TestClient(erstelle_app()).get("/gibt-es-nicht").status_code == 404
