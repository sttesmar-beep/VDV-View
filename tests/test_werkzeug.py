"""Ereignisse des Überwachungswerkzeugs ohne XML (CSV-Export: SUBSCRIPTION_FAILURE, SYSTEM_LOG,
CONNECTION_ERROR …): einlesen, in Zeitleiste und Kommunikation zeigen."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from tests.test_fahrtregeln import csv_zeile, halt, ist_fahrt
from tests.test_kommunikation import ortszeit_berlin
from vdv_view.analyse import analysiere
from vdv_view.app import erstelle_app
from vdv_view.einlesen import lies_eingabe
from vdv_view.excel import erzeuge_excel
from vdv_view.konfiguration import lade_konfiguration
from vdv_view.schemas import SchemaVerzeichnis

__all__ = ["ortszeit_berlin"]
TAG = "2026-01-15"
FREMD = "Timeout connecting to [/partner.example:80] – 'x' \"y\" 50% & <b>; Ümlaut"


def werkzeug_zeile(
    uhrzeit: str, art: str, text: str = "", richtung: str = "INCOMING", dienst: str = "AUS"
) -> str:
    inhalt = text.replace('"', '""')
    zeile = f"{TAG}T{uhrzeit}:00.123456789Z,{art},System A,{dienst},{richtung},{len(text)}"
    return f'{zeile},"{inhalt}"\n'


def daten() -> bytes:
    xml = ist_fahrt(halte=halt("A", "10:00"))
    return (
        csv_zeile("08:50", xml)
        + werkzeug_zeile("09:00", "SUBSCRIPTION_FAILURE")
        + werkzeug_zeile("09:00", "SYSTEM_LOG", "Anfang des Logs für Abo 9")
        + werkzeug_zeile("09:05", "CONNECTION_ERROR", FREMD, "OUTGOING")
        + werkzeug_zeile("09:06", "DATA_REPLY_MSG")  # leere Antwort: kein Ereignis
        + werkzeug_zeile("09:07", "SUBSCRIPTION_STATUS_MSG", "<#*#*><###T>S<(((>")
        + csv_zeile("09:10", xml)
    ).encode("utf-8")


def test_einlesen_trennt_werkzeug_ereignisse() -> None:
    eingabe = lies_eingabe("m.csv", daten())
    assert len(eingabe.telegramme) == 2
    arten = [(e.art, e.dienst, e.richtung, e.text) for e in eingabe.werkzeug]
    assert arten == [
        ("SUBSCRIPTION_FAILURE", "AUS", "INCOMING", ""),
        ("SYSTEM_LOG", "AUS", "INCOMING", "Anfang des Logs für Abo 9"),
        ("CONNECTION_ERROR", "AUS", "OUTGOING", FREMD),
        ("SUBSCRIPTION_STATUS_MSG", "AUS", "INCOMING", "<#*#*><###T>S<(((>"),
    ]
    assert eingabe.werkzeug[0].zeit_roh == f"{TAG}T09:00:00.123456789Z"
    assert eingabe.werkzeug[0].system == "System A"
    assert eingabe.werkzeug[0].fehler and eingabe.werkzeug[2].fehler
    assert not eingabe.werkzeug[1].fehler
    assert eingabe.hinweise == [
        "1 Zeile(n) ohne XML übersprungen.",
        "4 Ereignis(se) des Werkzeugs ohne XML (siehe Kommunikation).",
    ]


def test_analyse_zeitleiste_und_seite() -> None:
    analyse = analysiere([("m.csv", daten())], SchemaVerzeichnis(Path("/nicht/da")))
    assert [e.art for e in analyse.werkzeug] == [
        "SUBSCRIPTION_FAILURE",
        "SYSTEM_LOG",
        "CONNECTION_ERROR",
        "SUBSCRIPTION_STATUS_MSG",
    ]
    z = analyse.zeitleiste
    assert z is not None and z.minuten == 1
    belegt = [(i, s.anzahl, s.fehler) for i, s in enumerate(z.werkzeug) if s]
    assert belegt == [(10, 2, True), (15, 1, True), (17, 1, False)]  # Beginn 09:50 Ortszeit

    client = TestClient(erstelle_app(lade_konfiguration()))
    ort = client.post(
        "/pruefen", files={"dateien": ("m.csv", daten(), "text/csv")}, follow_redirects=False
    ).headers["location"]
    seite = client.get(ort).text
    assert 'id="werkzeugtabelle"' in seite
    assert "CONNECTION_ERROR" in seite and "10:05:00" in seite
    assert "&lt;b&gt;; Ümlaut" in seite and "<b>; Ümlaut" not in seite  # maskiert
    assert ">Werkzeug</text>" in seite  # eigene Zeile in der Zeitleiste


def test_ohne_werkzeug_ereignisse_keine_tabelle() -> None:
    xml = ist_fahrt(halte=halt("A", "10:00"))
    inhalt = (csv_zeile("08:50", xml) + csv_zeile("08:51", xml)).encode("utf-8")
    analyse = analysiere([("m.csv", inhalt)], SchemaVerzeichnis(Path("/nicht/da")))
    assert analyse.werkzeug == []
    assert analyse.zeitleiste is not None and analyse.zeitleiste.werkzeug == []
    client = TestClient(erstelle_app(lade_konfiguration()))
    ort = client.post(
        "/pruefen", files={"dateien": ("m.csv", inhalt, "text/csv")}, follow_redirects=False
    ).headers["location"]
    seite = client.get(ort).text
    assert 'id="werkzeugtabelle"' not in seite and ">Werkzeug</text>" not in seite


def test_excel_blatt_werkzeug() -> None:
    inhalt = daten() + werkzeug_zeile("09:08", "MAPPING_ERROR", "=SUMME(A1:A2)").encode("utf-8")
    analyse = analysiere([("m.csv", inhalt)], SchemaVerzeichnis(Path("/nicht/da")))
    mappe = load_workbook(BytesIO(erzeuge_excel(analyse)))
    assert mappe.sheetnames[-2:] == ["Werkzeug Übersicht", "Werkzeug"]
    zeilen = list(mappe["Werkzeug"].iter_rows(values_only=True))
    assert zeilen[0] == (
        "Zeit",
        "Ereignis",
        "Fehler",
        "Gruppe",
        "Zusammenfassung",
        "Meldung",
        "System",
        "Dienst",
        "Richtung",
        "Original",
        "Quelle",
        "Zeile",
        "Zeit im Mitschnitt",
    )
    assert len(zeilen) == 6
    zeit, art, fehler, gruppe, zusammen, meldung, system, dienst, richtung, original = zeilen[3][
        :10
    ]
    assert (zeit.strftime("%H:%M:%S"), art, fehler) == ("10:05:00", "Verbindungsfehler", "ja")
    assert (gruppe, meldung, original) == ("Abo und Verbindung", FREMD, FREMD)
    assert zusammen == f"AUS: Verbindungsfehler 1×, Abo-Status 1× – {FREMD}"  # > 2 min nach 09:00
    assert (system, dienst, richtung) == ("System A", "AUS", "OUTGOING")
    assert zeilen[3][10:] == ("m.csv", 4, f"{TAG}T09:05:00.123456789Z")
    assert zeilen[2][2] is None  # Systemprotokoll ist kein Fehler
    assert zeilen[4][5] is None and zeilen[4][9] == "<#*#*><###T>S<(((>"  # unlesbar: nur Original
    assert zeilen[5][3:6] == ("Sonstige", "=SUMME(A1:A2)", "=SUMME(A1:A2)")  # nicht verloren
    assert zeilen[5][9] == "=SUMME(A1:A2)"  # Text bleibt Text, keine Formel
    assert mappe["Werkzeug"]["J6"].data_type == "s"
    uebersicht = list(mappe["Werkzeug Übersicht"].iter_rows(values_only=True))
    assert uebersicht[0] == (
        "Gruppe",
        "Art",
        "Meldung",
        "Anzahl",
        "Fehler",
        "Erste",
        "Letzte",
        "Fahrten",
    )
    assert [(z[0], z[1], z[3], z[4]) for z in uebersicht[1:]] == [
        ("Abo und Verbindung", "Abo-Störung", 2, "ja"),
        ("Abo und Verbindung", "Abo-Störung", 2, "ja"),
        ("Sonstige", "Zuordnungsfehler", 1, "ja"),
    ]


def test_excel_ohne_werkzeug_ereignisse_kein_blatt() -> None:
    xml = ist_fahrt(halte=halt("A", "10:00"))
    inhalt = (csv_zeile("08:50", xml) + csv_zeile("08:51", xml)).encode("utf-8")
    analyse = analysiere([("m.csv", inhalt)], SchemaVerzeichnis(Path("/nicht/da")))
    assert "Werkzeug" not in load_workbook(BytesIO(erzeuge_excel(analyse))).sheetnames
