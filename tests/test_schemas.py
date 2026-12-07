"""Versionserkennung und Schemaprüfung – mit kleinen Test-Schemas."""

from __future__ import annotations

from pathlib import Path

import pytest

from vdv_view.einlesen import lies_eingabe, nummeriere
from vdv_view.pruefung import pruefe_schema
from vdv_view.schemas import SchemaVerzeichnis, erkenne_version, normalisiere_version


def _telegramme(text: str) -> list:  # type: ignore[type-arg]
    return nummeriere([lies_eingabe("t", text.encode("utf-8"))])


@pytest.mark.parametrize(
    ("text", "erwartet"),
    [
        ("V2015a", "2015a"),
        ("v2015.a", "2015a"),
        ("2017E", "2017e"),
        ("3.1.0", "3.1.0"),
        ("V9999", ""),
        ("", ""),
    ],
)
def test_version_normalisieren(text: str, erwartet: str) -> None:
    assert normalisiere_version(text) == erwartet


def test_gleichstand_waehlt_strengste_aelteste(test_schemas: Path) -> None:
    ergebnis = erkenne_version(
        _telegramme("<A><Pflicht>x</Pflicht></A>"), SchemaVerzeichnis(test_schemas)
    )
    assert ergebnis.version == "2015a"
    assert ergebnis.passend == ["2015a", "2017b"]
    assert "100%" in ergebnis.grund


def test_beste_trefferquote_gewinnt(test_schemas: Path) -> None:
    ergebnis = erkenne_version(
        _telegramme("<A/><A/><A><Pflicht/></A>"), SchemaVerzeichnis(test_schemas)
    )
    assert ergebnis.version == "2017b"
    assert ergebnis.quote == pytest.approx({"2015a": 1 / 3, "2017b": 1.0})


def test_vorgabe_und_vermerk_haben_vorrang(test_schemas: Path) -> None:
    verzeichnis = SchemaVerzeichnis(test_schemas)
    telegramme = _telegramme("<A/>")
    assert erkenne_version(telegramme, verzeichnis, "3.1.0").grund == "von Hand gewählt"
    telegramme[0].vermerk_version = "V2015a"
    ergebnis = erkenne_version(telegramme, verzeichnis)
    assert (ergebnis.version, ergebnis.grund) == (
        "2015a",
        "aus dem Prüfvermerk des Überwachungswerkzeugs",
    )


def test_ohne_schemas(tmp_path: Path) -> None:
    verzeichnis = SchemaVerzeichnis(tmp_path / "leer")
    assert not verzeichnis.vorhanden
    assert erkenne_version(_telegramme("<A/>"), verzeichnis).version == ""
    assert pruefe_schema(_telegramme("<A/>"), verzeichnis, "2015a") == []


def test_kaputtes_schema_wird_uebersprungen(test_schemas: Path) -> None:
    (test_schemas / "xsd" / "streng.xsd").write_text("<kein-schema/>", encoding="utf-8")
    verzeichnis = SchemaVerzeichnis(test_schemas)
    assert verzeichnis.schema("2015a") is None
    assert verzeichnis.nutzbare_versionen() == ["2017b"]


def test_schemafehler_mit_zeile(test_schemas: Path) -> None:
    telegramme = _telegramme("<A>\n  <Falsch/>\n</A>")
    befunde = pruefe_schema(telegramme, SchemaVerzeichnis(test_schemas), "2015a")
    assert len(befunde) == 1
    assert (befunde[0].regel, befunde[0].zeile, befunde[0].telegramm) == ("A2", 2, 1)
    assert "Falsch" in befunde[0].text


def test_versionswarnung_bei_vorgabe_und_vermerk(test_schemas: Path) -> None:
    # <A/> ist nur unter dem lockeren 2017b gültig
    verzeichnis = SchemaVerzeichnis(test_schemas)
    telegramme = _telegramme("<A/><A/><A/>")
    von_hand = erkenne_version(telegramme, verzeichnis, "2015a")
    assert von_hand.version == "2015a" and von_hand.besser == "2017b"
    assert von_hand.quote == pytest.approx({"2015a": 0.0, "2017b": 1.0})
    assert von_hand.probe == 3
    telegramme[0].vermerk_version = "V2015a"
    assert erkenne_version(telegramme, verzeichnis).besser == "2017b"


def test_keine_versionswarnung(test_schemas: Path) -> None:
    verzeichnis = SchemaVerzeichnis(test_schemas)
    # Probe wählt selbst die beste Version
    assert erkenne_version(_telegramme("<A/>"), verzeichnis).besser == ""
    # Unterschied unter der Schwelle: 10 von 11 gültig gegen 11 von 11
    knapp = _telegramme("<A><Pflicht/></A>" * 10 + "<A/>")
    assert erkenne_version(knapp, verzeichnis, "2015a").besser == ""
    # Gewählte Version nicht ladbar/unbekannt: keine Warnung (eigener Hinweis in der Analyse)
    assert erkenne_version(knapp, verzeichnis, "3.1.0").besser == ""
    # Ohne Schemas keine Probe
    leer = SchemaVerzeichnis(test_schemas / "fehlt")
    assert erkenne_version(knapp, leer, "2015a").probe == 0
