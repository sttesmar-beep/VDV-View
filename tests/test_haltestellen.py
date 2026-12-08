"""Haltestellennamen: aus dem Mitschnitt (IstHalt, DFI Start/Ziel, REF-AUS) und aus einer Liste."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.test_dfi import antwort, lage
from tests.test_fahrtregeln import halt, ist_fahrt, pruefe
from vdv_view.analyse import analysiere
from vdv_view.app import erstelle_app
from vdv_view.einlesen import Telegramm, lies_eingabe, nummeriere
from vdv_view.haltestellen import (
    UMGEBUNG_LISTE,
    lade_liste,
    lies_liste,
    listendatei,
    namen_aus_mitschnitt,
)
from vdv_view.konfiguration import lade_konfiguration
from vdv_view.perlenschnur import baue_perlenschnur
from vdv_view.schemas import SchemaVerzeichnis


def telegramme(text: str) -> list[Telegramm]:
    return nummeriere([lies_eingabe("m.xml", text.encode("utf-8"))])


def test_namen_aus_isthalt_dfi_und_ref_aus() -> None:
    ist = ist_fahrt(
        halte="<IstHalt><HaltID>A</HaltID><HaltestellenName>Am Markt</HaltestellenName></IstHalt>"
    )
    fahrt_info = (
        "<FahrtInfo><StartHst>S1</StartHst><StartHstLang>Start &amp; Co</StartHstLang>"
        "<ZielHst>Z1</ZielHst><ZielHstLang>Zielplatz</ZielHstLang></FahrtInfo>"
    )
    dfi = antwort(lage().replace("<HaltID>", f"{fahrt_info}<HaltID>"))
    ref = (
        "<REFAUSNachricht><SollFahrt><SollHalt><HaltID>R1</HaltID>"
        "<HaltestellenName> Rathaus </HaltestellenName></SollHalt>"
        "<SollHalt><HaltID>R2</HaltID><HaltestellenName></HaltestellenName></SollHalt>"
        "</SollFahrt></REFAUSNachricht>"
    )
    namen = namen_aus_mitschnitt(telegramme(f"<AUSNachricht>{ist}</AUSNachricht>\n{dfi}\n{ref}"))
    assert namen == {"A": "Am Markt", "S1": "Start & Co", "Z1": "Zielplatz", "R1": "Rathaus"}


@pytest.mark.parametrize(
    ("inhalt", "kodierung"),
    [
        ('HaltID;Name\n12611602;Groß-Gerau Süd\n10451102;"Bahnhof; Nord"\n', "utf-8-sig"),
        ('12611602,Groß-Gerau Süd\n10451102,"Bahnhof; Nord"\n', "latin-1"),
        (
            '"SeqNo";"Type";"DHID";"Parent";"Name"\n'
            '"1";"S";"12611602";"";"Groß-Gerau Süd"\n"2";"S";"10451102";"";"Bahnhof; Nord"\n',
            "utf-8",
        ),
        ("HaltID\tName\n12611602\tGroß-Gerau Süd\n10451102\tBahnhof; Nord\n\n;\n", "cp1252"),
    ],
    ids=["semikolon-kopf", "komma-latin1", "spalten-dhid-name", "tab-cp1252"],
)
def test_liste_lesen(tmp_path: Path, inhalt: str, kodierung: str) -> None:
    datei = tmp_path / "haltestellen.csv"
    datei.write_bytes(inhalt.encode(kodierung))
    liste = lies_liste(datei)
    assert liste.namen == {"12611602": "Groß-Gerau Süd", "10451102": "Bahnhof; Nord"}
    assert liste.hinweis == ""


def test_liste_gegenproben(tmp_path: Path) -> None:
    assert lade_liste({"LOCALAPPDATA": str(tmp_path)}) is None  # keine Datei: keine Liste
    kaputt = tmp_path / "kaputt.csv"
    kaputt.write_bytes(b"nur eine Spalte\nohne Trenner\n")
    liste = lies_liste(kaputt)
    assert liste.namen == {} and "keine Zeile" in liste.hinweis
    assert listendatei({UMGEBUNG_LISTE: str(kaputt)}) == kaputt
    assert (
        listendatei({"LOCALAPPDATA": str(tmp_path)}) == tmp_path / "VDV-View" / "haltestellen.csv"
    )


def test_liste_fuellt_fehlende_namen_mitschnitt_geht_vor(tmp_path: Path) -> None:
    halte = halt("A", "10:00") + halt("B", "10:05").replace(
        "</IstHalt>", "<HaltestellenName>B laut ITCS</HaltestellenName></IstHalt>"
    )
    daten = pruefe(("09:00", ist_fahrt(halte=halte)), tmp_path=tmp_path).rohdaten
    analyse = analysiere(
        daten, SchemaVerzeichnis(tmp_path), liste={"A": "Aus der Liste", "B": "B aus Liste"}
    )
    namen = [
        h.name
        for h in baue_perlenschnur(analyse.fahrten[0], analyse.telegramme, analyse.namen).halte
    ]
    assert namen == ["Aus der Liste", "B laut ITCS"]
    assert analyse.namen_info == "2 Halte: 1 Name aus dem Mitschnitt, 1 aus der Haltestellenliste"


def test_anzeiger_heisst_wie_sein_halt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    liste = tmp_path / "liste.csv"
    liste.write_text("H1;Hauptwache <Süd>\n", encoding="utf-8")
    monkeypatch.setenv(UMGEBUNG_LISTE, str(liste))
    client = TestClient(erstelle_app(lade_konfiguration()))
    antwort_seite = client.post(
        "/pruefen", data={"text": antwort(lage(zst="09:40"))}, follow_redirects=False
    )
    ort = antwort_seite.headers["location"]
    seite = client.get(ort).text
    assert "Hauptwache &lt;Süd&gt;" in seite  # Spalte Haltestelle in der Anzeiger-Übersicht
    assert "1 Halt: 1 Name aus der Haltestellenliste" in seite
    assert "Hauptwache &lt;Süd&gt;" in client.get(f"{ort}/anzeiger/11").text
