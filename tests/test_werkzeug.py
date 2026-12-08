"""Ereignisse des Überwachungswerkzeugs ohne XML (CSV-Export: SUBSCRIPTION_FAILURE, SYSTEM_LOG,
CONNECTION_ERROR …): einlesen, in Zeitleiste und Kommunikation zeigen."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from tests.test_fahrtregeln import csv_zeile, halt, ist_fahrt
from tests.test_kommunikation import ortszeit_berlin
from vdv_view.analyse import analysiere
from vdv_view.app import erstelle_app
from vdv_view.einlesen import lies_eingabe
from vdv_view.konfiguration import lade_konfiguration
from vdv_view.schemas import SchemaVerzeichnis

__all__ = ["ortszeit_berlin"]
TAG = "2026-01-15"
FREMD = "Timeout connecting to [/partner.example:80] – 'x' \"y\" 50% & <b>; Ümlaut"


def werkzeug_zeile(uhrzeit: str, art: str, text: str = "", richtung: str = "INCOMING") -> str:
    inhalt = text.replace('"', '""')
    return f'{TAG}T{uhrzeit}:00.123456789Z,{art},System A,AUS,{richtung},{len(text)},"{inhalt}"\n'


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
