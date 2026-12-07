"""Gesamtablauf der Analyse – Zahlen, Snapshot, Ablage."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.snapshot import pruefe_snapshot
from tests.testdaten import erzeuge_csv, erzeuge_event_liste
from vdv_view.analyse import Ablage, analysiere, zusammenfassung
from vdv_view.einlesen import EinleseFehler
from vdv_view.schemas import SchemaVerzeichnis


def test_eventliste_ohne_schemas(tmp_path: Path) -> None:
    analyse = analysiere([("liste.txt", erzeuge_event_liste())], SchemaVerzeichnis(tmp_path))
    assert len(analyse.telegramme) == 38
    assert len(analyse.fahrten) == 6
    assert sum(len(f.meldungen) for f in analyse.fahrten) == 6 + 3  # Erst- und Folgemeldungen
    assert analyse.version.version == "2015a"  # aus dem Prüfvermerk
    assert any("Keine XSD-Schemas" in h for h in analyse.hinweise)
    # Prüfvermerk ohne Schema: Hinweis „nicht bestätigt“
    assert sorted(b.regel for b in analyse.befunde) == ["A3", "B2", "B3", "B4", "B5", "C2"]
    assert "nicht bestätigt" in next(b.text for b in analyse.befunde if b.regel == "A3")


def test_snapshot_zusammenfassung(tmp_path: Path) -> None:
    analyse = analysiere(
        [("liste.txt", erzeuge_event_liste()), ("export.csv", erzeuge_csv(startwert=7))],
        SchemaVerzeichnis(tmp_path),
    )
    pruefe_snapshot("zusammenfassung_standard.txt", zusammenfassung(analyse))


def test_fahrten_gegenrechnung(tmp_path: Path) -> None:
    analyse = analysiere([("c", erzeuge_csv(anzahl_fahrten=9))], SchemaVerzeichnis(tmp_path))
    ist_fahrten = sum(
        len(list(t.wurzel.iter("IstFahrt"))) for t in analyse.telegramme if t.wurzel is not None
    )
    assert sum(len(f.meldungen) for f in analyse.fahrten) == ist_fahrten == 9 + 5
    assert all(len(f.halte) >= 3 for f in analyse.fahrten)
    assert analyse.fahrten == sorted(
        analyse.fahrten, key=lambda f: (f.linie, f.betriebstag, f.fahrt, f.schluessel)
    )


def test_eine_kaputte_datei_von_zweien(tmp_path: Path) -> None:
    analyse = analysiere([("gut", b"<A/>"), ("leer", b"")], SchemaVerzeichnis(tmp_path))
    assert len(analyse.telegramme) == 1
    assert "leer: leer" in analyse.hinweise


def test_nur_kaputte_dateien(tmp_path: Path) -> None:
    with pytest.raises(EinleseFehler):
        analysiere([("x", b"kein xml")], SchemaVerzeichnis(tmp_path))


def test_mit_test_schemas(test_schemas: Path) -> None:
    analyse = analysiere(
        [("t", b"<A/><A><Pflicht/></A><A><X/></A>")], SchemaVerzeichnis(test_schemas), "2015a"
    )
    assert analyse.zaehler_schwere == {"Fehler": 2, "Warnung": 0, "Hinweis": 0}
    assert analyse.gueltige_telegramme == 1
    assert [g.anzahl for g in analyse.gruppen] == [1, 1]


def test_mit_echten_vdv_schemas(echte_schemas: Path) -> None:
    analyse = analysiere([("liste.txt", erzeuge_event_liste())], SchemaVerzeichnis(echte_schemas))
    assert analyse.version.version == "2015a"
    fehler = [b for b in analyse.befunde if b.regel == "A2"]
    assert len(fehler) == 1 and "DatenVersionID" in fehler[0].text
    assert "von A2 bestätigt" in next(b.text for b in analyse.befunde if b.regel == "A3")
    # Dieselben Daten als CSV (ohne Prüfvermerk): Die StatusAntwort ohne DatenVersionID ist
    # unter 2015a ungültig – die Probe wählt daher 2017b (beste Quote, älteste davon).
    aus_csv = analysiere([("c", erzeuge_csv())], SchemaVerzeichnis(echte_schemas))
    assert aus_csv.version.version == "2017b"
    assert aus_csv.version.passend == ["2017b", "2017c", "2017d", "2017e"]
    assert aus_csv.version.quote["2015a"] < 1.0
    assert not [b for b in aus_csv.befunde if b.regel == "A2"]


def test_ablage_behaelt_nur_die_letzten(tmp_path: Path) -> None:
    ablage = Ablage(groesse=2)
    analysen = [analysiere([("t", b"<A/>")], SchemaVerzeichnis(tmp_path)) for _ in range(3)]
    for analyse in analysen:
        ablage.lege_ab(analyse)
    assert ablage.hole(analysen[0].kennung) is None
    assert ablage.hole(analysen[2].kennung) is analysen[2]
    assert len({a.kennung for a in analysen}) == 3
