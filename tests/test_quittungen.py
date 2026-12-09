"""Quittungen für bekannte Befunde: Ablage außerhalb des Repositorys, Anzeige, Excel."""

from __future__ import annotations

import json
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from tests.test_dfi import antwort, lage
from vdv_view.app import erstelle_app
from vdv_view.konfiguration import lade_konfiguration
from vdv_view.pruefung import WARNUNG, Befund, BefundGruppe
from vdv_view.quittungen import (
    GANZE_REGEL,
    UMGEBUNG_QUITTUNGEN,
    Quittungen,
    quittungsdatei,
)


@pytest.fixture
def datei(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    pfad = tmp_path / "q" / "quittungen.json"
    monkeypatch.setenv(UMGEBUNG_QUITTUNGEN, str(pfad))
    return pfad


def test_pfad_standard_und_umgelenkt(tmp_path: Path) -> None:
    assert quittungsdatei({"LOCALAPPDATA": str(tmp_path)}) == (
        tmp_path / "VDV-View" / "quittungen.json"
    )
    assert quittungsdatei({UMGEBUNG_QUITTUNGEN: "/x/q.json"}) == Path("/x/q.json")


def test_quittieren_finden_aufheben(datei: Path) -> None:
    q = Quittungen(datei)
    befund = Befund("E6", WARNUNG, "Doppelt am Anzeiger 11 um 14:54:22 – 'x' \"y\" 50%", 3)
    assert q.zu(befund) is None
    q.quittiere("E6", befund.text, "gemeldet an Hersteller; Ticket #4711 <b>")
    anderer_tag = Befund("E6", WARNUNG, "Doppelt am Anzeiger 11 um 09:00:00 – 'x' \"y\" 50%", 9)
    gefunden = Quittungen(datei).zu(anderer_tag)  # neu geladen, andere Uhrzeit: gleiches Muster
    assert gefunden is not None and gefunden.vermerk == "gemeldet an Hersteller; Ticket #4711 <b>"
    assert Quittungen(datei).zu(Befund("E6", WARNUNG, "Doppelt am Anzeiger 12 um 1:00", 1)) is None
    q.hebe_auf("E6", befund.text)
    assert Quittungen(datei).zu(befund) is None


def test_ganze_regel(datei: Path) -> None:
    q = Quittungen(datei)
    q.quittiere("E6", GANZE_REGEL, "bekannt")
    assert q.zu(Befund("E6", WARNUNG, "irgendwas", 1)) is not None
    assert q.zu(Befund("E4", WARNUNG, "irgendwas", 1)) is None


def test_kaputte_datei_gilt_als_leer(datei: Path) -> None:
    datei.parent.mkdir(parents=True)
    datei.write_text("{kein json", encoding="utf-8")
    q = Quittungen(datei)
    assert q.alle() == [] and "nicht lesbar" in q.hinweis
    q.quittiere("E6", GANZE_REGEL, "neu")  # überschreibt nicht stillschweigend: Sicherung bleibt
    assert json.loads(datei.read_text(encoding="utf-8"))[0]["regel"] == "E6"
    assert list(datei.parent.glob("quittungen.json.kaputt*"))


def _pruefung(client: TestClient) -> str:
    xml = "\n".join(
        antwort(lage(zst=z, ab=("10:00", ab))) for z, ab in (("09:01", "10:10"), ("09:02", "10:04"))
    )
    ort = client.post("/pruefen", data={"text": xml}, follow_redirects=False).headers["location"]
    return str(ort)


def test_quittung_in_oberflaeche_und_excel(datei: Path) -> None:
    client = TestClient(erstelle_app(lade_konfiguration()))
    ort = _pruefung(client)
    seite = client.get(ort).text
    assert 'action="' + ort + '/quittung"' in seite
    antwort_seite = client.post(
        f"{ort}/quittung",
        data={"regel": "E4", "text": "egal", "ganze_regel": "1", "vermerk": "gemeldet 08.12."},
        follow_redirects=False,
    )
    assert antwort_seite.status_code == 303 and antwort_seite.headers["location"].endswith(
        "#befunde"
    )
    seite = client.get(ort).text
    assert 'class="befundgruppe quittiert"' in seite and "gemeldet 08.12." in seite
    assert "1 Gruppe quittiert" in seite
    mappe = load_workbook(BytesIO(client.get(f"{ort}/excel").content))
    zeilen = list(mappe["Befunde"].iter_rows(values_only=True))
    spalte = list(zeilen[0]).index("Quittiert")
    assert [z[spalte] for z in zeilen[1:] if z[1] == "E4"] == ["gemeldet 08.12."]
    client.post(f"{ort}/quittung/aufheben", data={"regel": "E4", "text": GANZE_REGEL})
    assert "befundgruppe quittiert" not in client.get(ort).text


def test_quittung_ohne_vermerk_abgelehnt(datei: Path) -> None:
    client = TestClient(erstelle_app(lade_konfiguration()))
    ort = _pruefung(client)
    antwort_seite = client.post(
        f"{ort}/quittung", data={"regel": "E4", "text": "x", "vermerk": " "}
    )
    assert antwort_seite.status_code == 422
    assert not datei.exists()


def test_quittung_fuer_gruppe_je_linie(datei: Path) -> None:
    a = Befund(
        "C9", WARNUNG, "Gleicher Start und gleiches Ende wie Fahrt 2#363: Linie 363 um 10:00", 1
    )
    b = Befund(
        "C9", WARNUNG, "Gleicher Start und gleiches Ende wie Fahrt 1#363: Linie 363 um 10:00", 2
    )
    gruppe = BefundGruppe("C9", WARNUNG, "Linie 363: gleicher Start wie eine andere Fahrt", (a, b))
    q = Quittungen(datei)
    assert q.zu_gruppe(gruppe) is None
    q.quittiere("C9", a.text, "nur eine Fahrt")  # einzelne Fahrt: Gruppe noch nicht quittiert
    assert q.zu_gruppe(gruppe) is None
    q.quittiere("C9", b.text, "die andere auch")  # alle einzeln quittiert: Gruppe quittiert
    assert q.zu_gruppe(gruppe) is not None
    q.hebe_auf("C9", a.text)
    q.hebe_auf("C9", b.text)
    q.quittiere("C9", gruppe.text, "Linie 363 Ringlinie")
    gefunden = Quittungen(datei).zu_gruppe(gruppe)
    assert gefunden is not None and gefunden.vermerk == "Linie 363 Ringlinie"
    # Excel fragt je Befund – mit dem Gruppentext greift die Quittung der Linie
    assert q.zu(a) is None
    assert q.zu(a, gruppe.text) is not None
