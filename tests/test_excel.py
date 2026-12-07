"""Excel-Export: Inhalt, Gegenrechnung mit der Oberfläche, Schutz vor Formeln, Download."""

from __future__ import annotations

from datetime import datetime
from io import BytesIO
from pathlib import Path

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from openpyxl.workbook.workbook import Workbook

from tests.testdaten import erzeuge_event_liste
from vdv_view.analyse import Analyse, analysiere
from vdv_view.app import erstelle_app
from vdv_view.excel import PERLENNAMEN, _zeile, dateiname, erzeuge_excel
from vdv_view.konfiguration import lade_konfiguration
from vdv_view.perlenschnur import ZUSTAENDE, baue_perlenschnur
from vdv_view.schemas import SchemaVerzeichnis


def analyse_von(daten: bytes, tmp_path: Path, name: str = "liste.txt") -> Analyse:
    return analysiere([(name, daten)], SchemaVerzeichnis(tmp_path))


def mappe_von(analyse: Analyse) -> Workbook:
    return load_workbook(BytesIO(erzeuge_excel(analyse)))


def zeilen(mappe: Workbook, blatt: str) -> list[dict[str, object]]:
    werte = list(mappe[blatt].iter_rows(values_only=True))
    kopf = [str(k) for k in werte[0]]
    return [dict(zip(kopf, zeile, strict=True)) for zeile in werte[1:]]


def test_blaetter_und_zahlen_passen_zur_oberflaeche(tmp_path: Path) -> None:
    analyse = analyse_von(erzeuge_event_liste(), tmp_path)
    mappe = mappe_von(analyse)
    assert mappe.sheetnames == ["Übersicht", "Befunde", "Linien", "Fahrten", "Halte"]

    uebersicht = {zeile[0]: zeile[1] for zeile in mappe["Übersicht"].iter_rows(values_only=True)}
    assert uebersicht["Telegramme"] == 38
    assert uebersicht["Fahrten"] == 6
    assert uebersicht["Befunde Fehler"] == analyse.zaehler_schwere["Fehler"] == 2

    befunde = zeilen(mappe, "Befunde")
    assert len(befunde) == len(analyse.befunde)
    c2 = next(b for b in befunde if b["Regel"] == "C2")
    assert (c2["Schwere"], c2["Linie"], c2["Fahrt"]) == ("Fehler", "L3", "2#L3")
    assert isinstance(c2["Empfangen"], datetime)
    b5 = next(b for b in befunde if b["Regel"] == "B5")
    assert b5["Fahrt"] is None  # Bestätigung gehört zu keiner Fahrt

    fahrten = zeilen(mappe, "Fahrten")
    halte = zeilen(mappe, "Halte")
    linien = zeilen(mappe, "Linien")
    assert [z["Linie"] for z in linien] == ["L1", "L2", "L3"]
    assert sum(int(str(z["Halte"])) for z in linien) == len(halte)
    assert sum(int(str(z["Fahrten"])) for z in linien) == len(fahrten)
    assert uebersicht["Halte mit Echtzeit"] == 1
    assert mappe["Linien"]["H2"].number_format == "0%"
    assert [f["Fahrt"] for f in fahrten] == [f.fahrt for f in analyse.fahrten]
    # Gegenrechnung: Halte je Perlenfarbe (Fahrten) = gezählte Perlen im Blatt Halte
    for nr, (zeile, fahrt) in enumerate(zip(fahrten, analyse.fahrten, strict=True), start=1):
        eigene = [h for h in halte if h["Nr"] == nr]
        assert zeile["Halte"] == len(eigene) == sum(fahrt.zustaende.values())
        assert zeile["Fehler"] == fahrt.zaehler_schwere["Fehler"]
        for zustand in ZUSTAENDE:
            assert zeile[f"Halte {PERLENNAMEN[zustand]}"] == fahrt.zustaende[zustand]
    assert len(halte) == sum(
        len(baue_perlenschnur(f, analyse.telegramme).halte) for f in analyse.fahrten
    )
    letzter = [h for h in halte if h["Fahrt"] == "2#L3"][-1]
    assert letzter["Perle"] == "Fehler" and "C2: Prognose springt zurück" in str(letzter["Befunde"])
    assert letzter["Abweichung min"] == -3
    assert letzter["Haltestelle"] == "Markt 'Alt' \"Mitte\""


def test_texte_werden_nie_formeln(tmp_path: Path) -> None:
    xml = (
        "<AUSNachricht><IstFahrt><LinienID>=1+1</LinienID><RichtungsID>@SUMME(A1)</RichtungsID>"
        '<FahrtRef><FahrtID><FahrtBezeichner>=HYPERLINK("https://example.org")</FahrtBezeichner>'
        "<Betriebstag>2026-01-15</Betriebstag></FahrtID></FahrtRef>"
        "<Komplettfahrt>true</Komplettfahrt>"
        "<IstHalt><HaltID>-1</HaltID><HaltestellenName>=A1</HaltestellenName>"
        "<Abfahrtszeit>2026-01-15T10:00:00+01:00</Abfahrtszeit></IstHalt>"
        "</IstFahrt></AUSNachricht>"
    )
    mappe = mappe_von(analyse_von(xml.encode("utf-8"), tmp_path, "t.xml"))
    for blatt in mappe.worksheets:
        for zeile in blatt.iter_rows():
            for zelle in zeile:
                assert zelle.data_type != "f", (blatt.title, zelle.coordinate, zelle.value)
    halt = zeilen(mappe, "Halte")[0]
    assert halt["Linie"] == "=1+1" and halt["Haltestelle"] == "=A1"
    assert halt["HaltID"] == "-1"
    assert zeilen(mappe, "Fahrten")[0]["Richtung"] == "@SUMME(A1)"


def test_leere_analyse_und_dateiname(tmp_path: Path) -> None:
    analyse = analyse_von(b'<StatusAnfrage Sender="x"/>', tmp_path, "t.xml")
    mappe = mappe_von(analyse)
    assert zeilen(mappe, "Fahrten") == [] and zeilen(mappe, "Halte") == []
    assert zeilen(mappe, "Linien") == []
    assert dateiname(analyse) == f"vdv-view_{analyse.kennung}.xlsx"  # keine Empfangszeit
    mit_zeit = analyse_von(erzeuge_event_liste(), tmp_path)
    assert dateiname(mit_zeit).startswith("vdv-view_2026-01-1")
    assert dateiname(mit_zeit).endswith(".xlsx")


def test_download_ueber_die_oberflaeche() -> None:
    client = TestClient(erstelle_app(lade_konfiguration()))
    antwort = client.post(
        "/pruefen",
        files=[("dateien", ("liste.txt", erzeuge_event_liste(), "text/plain"))],
        follow_redirects=False,
    )
    ergebnis = antwort.headers["location"]
    assert f'href="{ergebnis}/excel" download' in client.get(ergebnis).text
    datei = client.get(f"{ergebnis}/excel")
    assert datei.status_code == 200
    assert datei.headers["content-type"].startswith("application/vnd.openxmlformats")
    assert 'attachment; filename="vdv-view_2026-01-1' in datei.headers["content-disposition"]
    assert load_workbook(BytesIO(datei.content)).sheetnames[0] == "Übersicht"
    assert client.get("/analyse/gibtsnicht/excel").status_code == 404


def test_steuerzeichen_werden_entfernt() -> None:
    # In XML 1.0 unzulässig, kann aber über Lesefehler-Texte in Befunde gelangen
    blatt = Workbook().create_sheet()
    _zeile(blatt, ["a\x07b", "=x\x00", 3])
    assert [z.value for z in blatt[blatt.max_row]] == ["ab", "=x", 3]
    assert blatt["B1"].data_type == "s"
