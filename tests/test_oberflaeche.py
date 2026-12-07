"""Oberfläche im echten Browser (Playwright): Start, Inhalt, Screenshot."""

from __future__ import annotations

import os
import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
import uvicorn

from vdv_view.app import erstelle_app
from vdv_view.konfiguration import ADRESSE, lade_konfiguration

pytestmark = pytest.mark.oberflaeche
SCREENSHOT_ORDNER = Path(__file__).resolve().parent.parent / "build" / "screenshots"


def _freier_port() -> int:
    with socket.socket() as sock:
        sock.bind((ADRESSE, 0))
        port: int = sock.getsockname()[1]
    return port


@pytest.fixture
def laufende_app() -> Iterator[str]:
    port = _freier_port()
    server = uvicorn.Server(
        uvicorn.Config(
            erstelle_app(lade_konfiguration()), host=ADRESSE, port=port, log_level="warning"
        )
    )
    faden = threading.Thread(target=server.run, daemon=True)
    faden.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield f"http://{ADRESSE}:{port}/"
    server.should_exit = True
    faden.join(timeout=5)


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
