"""Oberfläche: Hochladen, Einfügen, Fehlermeldungen, Ergebnis- und Telegrammseite."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.testdaten import erzeuge_csv, erzeuge_event_liste
from vdv_view import app as app_modul
from vdv_view.app import erstelle_app
from vdv_view.konfiguration import lade_konfiguration


@pytest.fixture
def client() -> TestClient:
    return TestClient(erstelle_app(lade_konfiguration()))


def test_datei_hochladen(client: TestClient) -> None:
    antwort = client.post(
        "/pruefen",
        files=[("dateien", ("liste.txt", erzeuge_event_liste(), "text/plain"))],
        follow_redirects=False,
    )
    assert antwort.status_code == 303
    seite = client.get(antwort.headers["location"])
    assert seite.status_code == 200
    assert "Prüfergebnis" in seite.text
    assert "liste.txt" in seite.text and "Event-Liste" in seite.text
    assert "DatenAbrufenAntwort" in seite.text
    assert seite.text.count("<h1>") == 1
    assert '<section class="reiter" id="fahrten"' in seite.text
    assert '<a href="#fahrten" data-reiter="fahrten">Fahrten' in seite.text


def test_mehrere_dateien_und_text(client: TestClient) -> None:
    seite = client.post(
        "/pruefen",
        files=[
            ("dateien", ("a.txt", erzeuge_event_liste(), "text/plain")),
            ("dateien", ("b.csv", erzeuge_csv(startwert=3), "text/csv")),
        ],
        data={"text": "<DatenBereitAnfrage Sender='Ä'/>"},
    )
    assert seite.status_code == 200
    for name in ("a.txt", "b.csv", "Eingefügter Text"):
        assert name in seite.text


def test_eingefuegter_text(client: TestClient) -> None:
    seite = client.post("/pruefen", data={"text": "<A><B>Ölmühle</B></A>"})
    assert seite.status_code == 200
    assert "Eingefügter Text" in seite.text


def test_ohne_eingabe(client: TestClient) -> None:
    seite = client.post("/pruefen", data={"text": "   "})
    assert seite.status_code == 400
    assert "Bitte eine Datei wählen" in seite.text


def test_unlesbare_eingabe_behaelt_text(client: TestClient) -> None:
    seite = client.post("/pruefen", data={"text": "das ist kein XML"})
    assert seite.status_code == 422
    assert "Format nicht erkannt" in seite.text
    assert "das ist kein XML" in seite.text


def test_zu_grosse_datei(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        app_modul, "MAX_DATEI_BYTES", 1024 * 1024
    )  # klein, damit der Test schnell ist
    inhalt = b"<A>" + b"x" * (1024 * 1024) + b"</A>"
    seite = client.post("/pruefen", files=[("dateien", ("gross.xml", inhalt, "text/xml"))])
    assert seite.status_code == 413
    assert "gross.xml ist größer als 1 MB" in seite.text  # Meldung folgt der Grenze


def test_grenze_300_mb_je_datei(client: TestClient) -> None:
    """Wunsch des Auftraggebers: Mitschnitte bis 300 MB (Speicher ca. 15-fache Dateigröße)."""
    assert app_modul.MAX_DATEI_BYTES == 300 * 1024 * 1024
    assert "höchstens 300 MB je Datei" in client.get("/").text


def test_version_wechseln_und_telegramm_ansehen(
    client: TestClient, test_schemas: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VDV_VIEW_QUELLEN", str(test_schemas))
    client = TestClient(erstelle_app(lade_konfiguration()))
    erst = client.post(
        "/pruefen", data={"text": "<A>\n<X/>\n</A>", "version": "2017b"}, follow_redirects=False
    )
    kennung = erst.headers["location"].rsplit("/", 1)[1]
    neu = client.post(f"/analyse/{kennung}/version", data={"version": "2015a"})
    assert neu.status_code == 200 and "von Hand gewählt" in neu.text
    assert "Element &#39;X&#39;" in neu.text or "Element 'X'" in neu.text
    neue_kennung = str(neu.url).rsplit("/", 1)[1]
    telegramm = client.get(f"/analyse/{neue_kennung}/telegramm/1")
    assert telegramm.status_code == 200
    assert 'id="z2" class="markiert"' in telegramm.text


def test_unbekannte_analyse_und_telegramm(client: TestClient) -> None:
    assert client.get("/analyse/gibtsnicht").status_code == 404
    assert client.post("/analyse/gibtsnicht/version", data={}).status_code == 404
    seite = client.post("/pruefen", data={"text": "<A/>"})
    kennung = str(seite.url).rsplit("/", 1)[1]
    assert client.get(f"/analyse/{kennung}/telegramm/2").status_code == 404
    assert client.get(f"/analyse/{kennung}/telegramm/0").status_code == 404


def test_html_wird_maskiert(client: TestClient) -> None:
    seite = client.post(
        "/pruefen", data={"text": "<A><B>&lt;script&gt;alert(1)&lt;/script&gt;</B></A>"}
    )
    kennung = str(seite.url).rsplit("/", 1)[1]
    telegramm = client.get(f"/analyse/{kennung}/telegramm/1")
    assert "<script>alert" not in telegramm.text


def test_perlenschnur_seite(client: TestClient) -> None:
    antwort = client.post(
        "/pruefen",
        files=[("dateien", ("liste.txt", erzeuge_event_liste(), "text/plain"))],
        follow_redirects=False,
    )
    ergebnis = antwort.headers["location"]
    uebersicht = client.get(ergebnis).text
    assert f'href="{ergebnis}/fahrt/1"' in uebersicht
    assert uebersicht.count('<th class="zahl perlenspalte"') == 6 + 3  # Fahrten + Linien
    assert '<span class="zahlperle fehler" title="1 Halte: Fehler">1</span>' in uebersicht
    assert 'id="fahrtentabelle"' in uebersicht and "tabelle.js" in uebersicht
    assert 'id="fahrtenfilter"' in uebersicht and "filter.js" in uebersicht
    # Filterdaten je Zeile; Sonderzeichen der Kennungen bleiben maskiert
    assert 'data-suche="l1 rück 3#l1" data-fehler="1" data-warnung="0"' in uebersicht
    assert uebersicht.count('data-faellt-aus="0"') == 6
    seite = client.get(f"{ergebnis}/fahrt/2")  # 3#L1 mit B3-Fehler
    assert seite.status_code == 200
    assert seite.text.count("<h1>") == 1
    assert "Perlenschnur" in seite.text
    assert seite.text.count('class="halt"') == 6
    assert "perle fehler" in seite.text and "IstAnkunftPrognoseStatus=Unbekannt" in seite.text
    assert "Markt &#39;Alt&#39; &#34;Mitte&#34;" in seite.text  # Sonderzeichen maskiert
    assert 'rel="prev"' in seite.text and 'rel="next"' in seite.text
    for index in (0, 7, 999):
        assert client.get(f"{ergebnis}/fahrt/{index}").status_code == 404
    assert client.get("/analyse/unbekannt/fahrt/1").status_code == 404


def test_versionswarnung_mit_knopf(test_schemas: Path) -> None:
    konfiguration = lade_konfiguration({"VDV_VIEW_QUELLEN": str(test_schemas)})
    client = TestClient(erstelle_app(konfiguration))
    antwort = client.post(
        "/pruefen", data={"text": "<A/><A/>", "version": "2015a"}, follow_redirects=False
    )
    seite = client.get(antwort.headers["location"]).text
    assert "passt wahrscheinlich nicht zu den Daten" in seite
    assert "Mit 2015a sind nur 0 % der Stichprobe" in seite
    assert '<input type="hidden" name="version" value="2017b">' in seite
    neu = client.post(
        antwort.headers["location"] + "/version", data={"version": "2017b"}, follow_redirects=False
    )
    seite = client.get(neu.headers["location"]).text
    assert "passt wahrscheinlich nicht" not in seite
    assert "Keine Befunde." in seite


def test_pruefvermerk_verstaendlich_mit_original(client: TestClient) -> None:
    antwort = client.post(
        "/pruefen",
        files=[("dateien", ("liste.txt", erzeuge_event_liste(), "text/plain"))],
        follow_redirects=False,
    )
    ergebnis = antwort.headers["location"]
    uebersicht = client.get(ergebnis).text
    assert "Prüfvermerk V2015a (von A2 nicht bestätigt): Zeile 6: In „StatusAntwort“" in uebersicht
    seite = client.get(f"{ergebnis}/telegramm/38").text  # StatusAntwort mit Vermerk
    assert "fehlt das Pflicht-Unterelement DatenVersionID." in seite
    assert 'title="Original: VDVVersion: V2015a Line 6: cvc-complex-type.2.4.b' in seite
    assert "Ã" not in seite
