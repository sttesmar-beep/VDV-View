"""Oberfläche im echten Browser (Playwright): Start, Inhalt, Screenshot."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.testdaten import erzeuge_event_liste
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

        # Mitschnitt hochladen und prüfen
        seite.set_input_files(
            "#dateien",
            files=[
                {"name": "liste.txt", "mimeType": "text/plain", "buffer": erzeuge_event_liste()},
            ],
        )
        seite.click("button[type=submit]")
        seite.wait_for_url("**/analyse/**")
        assert seite.locator("h1").inner_text() == "Prüfergebnis"
        assert seite.locator(".liste").count() == 3
        seite.screenshot(path=SCREENSHOT_ORDNER / "pruefergebnis.png", full_page=True)

        # Fahrten nach roten Perlen sortieren (absteigend): Fahrt 3#L1 mit B3-Fehler zuerst
        rot = seite.locator("#fahrtentabelle th[title='Halte: Fehler']")
        rot.click()
        rot.click()
        assert rot.get_attribute("aria-sort") == "descending"
        assert (
            seite.locator("#fahrtentabelle tbody tr td:nth-child(3)").first.inner_text() == "3#L1"
        )
        seite.evaluate("window.scrollTo(0, 0)")  # sonst bildet der Screenshot feste Köpfe ab
        seite.screenshot(path=SCREENSHOT_ORDNER / "pruefergebnis.png", full_page=True)
        rot.click()  # zurück auf aufsteigend

        # Perlenschnur einer Fahrt öffnen (Fahrt mit Folgemeldung und Ist-Zeiten)
        seite.locator("#fahrten + table a").first.click()
        seite.wait_for_url("**/fahrt/**")
        assert seite.locator(".perlenschnur .halt").count() == 6
        seite.locator(".perlenschnur details summary").first.click()
        seite.screenshot(path=SCREENSHOT_ORDNER / "perlenschnur.png", full_page=True)
        seite.go_back()

        # Telegramm mit Befund öffnen
        seite.locator(".befunde a").first.click()
        seite.wait_for_url("**/telegramm/**")
        assert "Telegramm #" in seite.locator("h1").inner_text()
        seite.screenshot(path=SCREENSHOT_ORDNER / "telegramm.png", full_page=True)
        browser.close()
    assert fehler == []
