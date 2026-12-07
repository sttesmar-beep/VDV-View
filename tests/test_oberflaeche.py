"""Oberfläche im echten Browser (Playwright): Start, Inhalt, Screenshot."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from vdv_view.konfiguration import lade_konfiguration
from vdv_view.server import HintergrundServer

pytestmark = pytest.mark.oberflaeche
SCREENSHOT_ORDNER = Path(__file__).resolve().parent.parent / "build" / "screenshots"


@pytest.fixture
def laufende_app() -> Iterator[str]:
    server = HintergrundServer(lade_konfiguration())
    server.starte()
    yield server.adresse
    server.stoppe()


def test_startseite_im_browser(laufende_app: str) -> None:
    sync_api = pytest.importorskip("playwright.sync_api")
    pfad = os.environ.get("VDV_VIEW_CHROMIUM")  # optional: vorinstallierter Browser
    with sync_api.sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=pfad) if pfad else pw.chromium.launch()
        seite = browser.new_page(viewport={"width": 1280, "height": 720})
        fehler: list[str] = []
        seite.on("console", lambda m: fehler.append(m.text) if m.type == "error" else None)
        seite.goto(laufende_app)
        assert seite.locator("h1").inner_text() == "VDV-Meldungen prüfen"
        assert seite.locator("h1").count() == 1
        SCREENSHOT_ORDNER.mkdir(parents=True, exist_ok=True)
        seite.screenshot(path=SCREENSHOT_ORDNER / "startseite.png", full_page=True)
        browser.close()
    assert fehler == []
