"""Oberfläche im echten Browser (Playwright): Start, Inhalt, Screenshot."""

from __future__ import annotations

import os
import re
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
        # Reiter: Fahrten ist vorgewählt, die anderen Bereiche sind ausgeblendet
        assert seite.locator("section#fahrten").is_visible()
        assert seite.locator("section#befunde").is_hidden()
        assert seite.locator(".reiterleiste a.aktiv").get_attribute("data-reiter") == "fahrten"
        with seite.expect_download() as herunterladen:
            seite.click("text=Als Excel herunterladen")
        assert herunterladen.value.suggested_filename.endswith(".xlsx")
        # Arten, Kommunikation, Status, Linien, Fahrten – dazu je Regel eine Befundtabelle
        seite.click(".reiterleiste a[data-reiter=befunde]")
        sync_api.expect(seite.locator("section#fahrten")).to_be_hidden()
        assert seite.url.endswith("#befunde")
        regeln = seite.locator("#befundliste details.regelblock")
        assert regeln.count() >= 1 and seite.locator("#befundfilter").is_visible()
        assert seite.locator(".liste").count() == 5 + regeln.count()
        assert not regeln.first.locator("table").is_visible()  # zugeklappt
        regeln.first.locator("> summary").click()
        assert regeln.first.locator("table").is_visible()
        seite.screenshot(path=SCREENSHOT_ORDNER / "pruefergebnis.png", full_page=True)

        # Fahrten nach roten Perlen sortieren (absteigend): Fahrt 3#L1 mit B3-Fehler zuerst
        seite.click(".reiterleiste a[data-reiter=fahrten]")
        sync_api.expect(seite.locator("section#fahrten")).to_be_visible()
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

        # Filter: nur Fahrten mit Fehlern (3#L1 mit B3, 2#L3 mit C2), dann Suche nach Linie
        zeilen = seite.locator("#fahrtentabelle tbody tr:visible")
        assert zeilen.count() == 6
        seite.select_option("#fahrtenfilter select[name=auswahl]", "fehler")
        assert zeilen.count() == 2
        assert seite.locator("#fahrtenzahl").inner_text() == "2 von 6 Fahrten"
        seite.fill("#fahrtenfilter input[name=suche]", "l3")
        assert [z.inner_text() for z in zeilen.locator("td:nth-child(3)").all()] == ["2#L3"]
        seite.fill("#fahrtenfilter input[name=suche]", "gibt es nicht")
        assert zeilen.count() == 0 and seite.locator("#keine-fahrt").is_visible()
        seite.select_option("#fahrtenfilter select[name=auswahl]", "ohne-echtzeit")
        seite.fill("#fahrtenfilter input[name=suche]", "")
        assert zeilen.count() == 0  # alle Testfahrten haben Prognosen
        seite.select_option("#fahrtenfilter select[name=auswahl]", "auffaellig")
        assert zeilen.count() == 2
        seite.evaluate("window.scrollTo(0, 0)")
        seite.screenshot(path=SCREENSHOT_ORDNER / "fahrtenfilter.png", full_page=True)
        # Einstellung bleibt nach Neuladen erhalten, Zurücksetzen zeigt wieder alle
        seite.reload()
        assert zeilen.count() == 2
        seite.click("#fahrtenfilter button[type=reset]")
        sync_api.expect(zeilen).to_have_count(6)  # Zurücksetzen wirkt nach dem Ereignis

        # Befundfilter: Regel wählen, Schwere abwählen, Suche ohne Treffer, zurücksetzen
        seite.click(".reiterleiste a[data-reiter=befunde]")
        sync_api.expect(seite.locator("section#befunde")).to_be_visible()
        bloecke = seite.locator("#befundliste details.regelblock:visible")
        alle = bloecke.count()
        assert alle >= 2
        seite.select_option("#befundfilter select[name=regel]", "B3")
        sync_api.expect(bloecke).to_have_count(1)
        assert (
            bloecke.first.get_attribute("data-regel") == "B3"
            and bloecke.first.get_attribute("open") is not None
        )  # gewählte Regel klappt auf
        seite.select_option("#befundfilter select[name=regel]", "")
        seite.uncheck("#befundfilter input[name=schwere][value=Fehler]")
        assert seite.locator("#befundliste details[data-regel=B3]").is_hidden()
        seite.fill("#befundfilter input[name=suche]", "gibt es nicht")
        sync_api.expect(bloecke).to_have_count(0)
        assert seite.locator("#kein-befund").is_visible()
        assert seite.locator("#befundzahl").inner_text().startswith("0 von ")
        seite.click("#befundfilter button[type=reset]")
        sync_api.expect(bloecke).to_have_count(alle)

        # Perlenschnur einer Fahrt öffnen (Fahrt mit Folgemeldung und Ist-Zeiten)
        seite.click(".reiterleiste a[data-reiter=fahrten]")
        sync_api.expect(seite.locator("section#fahrten")).to_be_visible()
        seite.locator("#fahrtentabelle a").first.click()
        seite.wait_for_url("**/fahrt/**")
        assert seite.locator(".perlenschnur .halt").count() == 6
        seite.locator(".perlenschnur details summary").first.click()
        seite.screenshot(path=SCREENSHOT_ORDNER / "perlenschnur.png", full_page=True)
        seite.go_back()
        sync_api.expect(seite.locator("section#fahrten")).to_be_visible()  # Zurück: gleicher Reiter

        # Telegramm mit Befund öffnen (Regel aufklappen); die Kachel „Fehler“ führt zu den Befunden
        seite.click(".kacheln a.kachel:has-text('Fehler')")
        sync_api.expect(seite.locator("section#befunde")).to_be_visible()
        seite.locator("#befundliste details.regelblock > summary").first.click()
        seite.locator(".befunde a:visible").first.click()
        seite.wait_for_url("**/telegramm/**")
        assert "Telegramm #" in seite.locator("h1").inner_text()
        seite.screenshot(path=SCREENSHOT_ORDNER / "telegramm.png", full_page=True)
        browser.close()
    assert fehler == []


def test_test_anzeiger_im_browser(laufende_app: str) -> None:
    """DFI-Tafel: Link aus der Übersicht, Zeitregler lädt nach, „Abspielen“ lässt Zeit laufen."""
    from tests.test_dfi import abo, antwort, lage

    sync_api = pytest.importorskip("playwright.sync_api")
    pfad = os.environ.get("VDV_VIEW_CHROMIUM")
    text = "\n".join(
        [
            abo("11"),
            antwort(lage(zst="09:40", ab=("10:00", "10:03"))),
            antwort(lage(zst="09:48", fahrt="2#L2", linie="L2", ab=("10:20", None), status="Soll")),
        ]
    )
    with sync_api.sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=pfad) if pfad else pw.chromium.launch()
        seite = browser.new_page(viewport={"width": 1280, "height": 900})
        fehler: list[str] = []
        seite.on("console", lambda m: fehler.append(m.text) if m.type == "error" else None)
        seite.goto(laufende_app)
        seite.fill("#text", text)
        seite.click("button[type=submit]")
        seite.wait_for_url("**/analyse/**")
        seite.click(".reiterleiste a[data-reiter=anzeiger]")
        seite.click("#anzeigertabelle a:text-is('11')")
        seite.wait_for_url("**/anzeiger/11")
        tafel = seite.locator("#tafel")
        sync_api.expect(tafel.locator("tbody tr")).to_have_count(1)  # 09:40: nur L1
        sync_api.expect(seite.locator(".ohne-js")).to_be_hidden()

        # Streifen über dem Regler: Klick auf eine Minute stellt die Zeit ein
        minute = seite.locator(".streifen .minute").last
        ziel = minute.get_attribute("data-zeit")
        minute.click()
        sync_api.expect(seite.locator("input[type=range]")).to_have_value(str(ziel))
        sync_api.expect(tafel.locator("tbody tr")).to_have_count(2)

        # Regler ans Ende (09:48): L2 ist bekannt
        regler = seite.locator("input[type=range]")
        regler.evaluate("(e) => { e.value = e.max; e.dispatchEvent(new Event('input')); }")
        sync_api.expect(tafel.locator("tbody tr")).to_have_count(2)
        assert "zeit=" in seite.url
        seite.screenshot(path=SCREENSHOT_ORDNER / "test-anzeiger.png", full_page=True)

        # Abspielen ab 09:46: nach zwei Schritten erscheint L2, am Ende hält es von selbst an
        regler.evaluate(
            "(e) => { e.value = Number(e.max) - 120; e.dispatchEvent(new Event('input')); }"
        )
        sync_api.expect(tafel.locator("tbody tr")).to_have_count(1)
        knopf = seite.locator("#abspielen")
        knopf.click()
        sync_api.expect(knopf).to_have_attribute("aria-pressed", "true")
        sync_api.expect(tafel.locator("tbody tr")).to_have_count(2, timeout=5000)
        sync_api.expect(knopf).to_have_attribute("aria-pressed", "false", timeout=5000)
        assert regler.evaluate("(e) => e.value === e.max")

        # Tafel links (bleibt beim Blättern stehen), Meldungen rechts daneben, zugeklappt
        bereich = tafel.locator(".tafelbereich")
        links = tafel.locator(".tafel").bounding_box()
        rechts = tafel.locator(".tafelmeldungen").bounding_box()
        assert links and rechts and rechts["x"] >= links["x"] + links["width"]
        assert tafel.locator(".tafel").evaluate("(e) => getComputedStyle(e).position") == "sticky"
        meldungen = tafel.locator("details.tafelmeldung")
        sync_api.expect(meldungen).to_have_count(2)
        sync_api.expect(tafel.locator("details.tafelmeldung[open]")).to_have_count(0)

        # Überfahren mit der Maus hebt das Gegenstück hervor (beide Richtungen)
        zeilen = tafel.locator("tbody tr")
        zeilen.nth(1).hover()
        nummer = zeilen.nth(1).get_attribute("data-abfahrt")
        sync_api.expect(tafel.locator(f"details[data-abfahrt='{nummer}']")).to_have_class(
            re.compile(r"\bberuehrt\b")
        )
        meldungen.first.locator("summary").hover()
        sync_api.expect(zeilen.first).to_have_class(re.compile(r"\bberuehrt\b"))
        sync_api.expect(tafel.locator(".beruehrt")).to_have_count(2)

        # Klick auf Tafelzeile markiert und öffnet die Meldung, der Rest wird blass
        zeile = zeilen.first
        zeile.click()
        meldung = tafel.locator("details.tafelmeldung.gewaehlt")
        sync_api.expect(meldung).to_have_count(1)
        sync_api.expect(meldung).to_have_attribute("open", "")
        assert meldung.get_attribute("data-abfahrt") == zeile.get_attribute("data-abfahrt")
        sync_api.expect(zeile).to_have_attribute("aria-selected", "true")
        sync_api.expect(bereich).to_have_class(re.compile(r"\bmit-auswahl\b"))
        blass = zeilen.nth(1).evaluate("(e) => Number(getComputedStyle(e).opacity)")
        assert blass < 1
        regler.evaluate(
            "(e) => { e.value = Number(e.max) - 60; e.dispatchEvent(new Event('input')); }"
        )
        sync_api.expect(tafel.locator("tbody tr.gewaehlt")).to_have_count(1)
        sync_api.expect(tafel.locator("details.tafelmeldung[open]")).to_have_count(1)
        seite.screenshot(path=SCREENSHOT_ORDNER / "test-anzeiger-meldungen.png", full_page=True)
        kopf = tafel.locator("details.tafelmeldung > summary").first
        kopf.click()  # Klick auf die markierte Meldung hebt die Markierung auf und klappt zu
        sync_api.expect(tafel.locator(".gewaehlt")).to_have_count(0)
        sync_api.expect(tafel.locator("details.tafelmeldung[open]")).to_have_count(0)
        sync_api.expect(tafel.locator(".mit-auswahl")).to_have_count(0)
        kopf.press("Enter")  # umgekehrte Richtung, per Tastatur: Meldung markiert die Tafelzeile
        sync_api.expect(tafel.locator("tbody tr.gewaehlt")).to_have_count(1)
        sync_api.expect(tafel.locator("details.tafelmeldung[open]")).to_have_count(1)
        browser.close()
    assert fehler == []
