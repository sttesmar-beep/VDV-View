"""Sprechende Regelnamen: Spalte „Name“ im Katalog, Anzeige als „Kürzel · Name“."""

from __future__ import annotations

from io import BytesIO

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from tests.testdaten import erzeuge_event_liste
from vdv_view.app import erstelle_app
from vdv_view.konfiguration import lade_konfiguration
from vdv_view.regelkatalog import katalog, lies_katalog, regel_mit_name


def test_jede_regel_hat_einen_eindeutigen_namen() -> None:
    regeln = katalog()
    assert len(regeln) >= 47
    ohne = sorted(nr for nr, r in regeln.items() if not r.name)
    assert ohne == []
    namen = [r.name for r in regeln.values()]
    assert sorted(n for n in set(namen) if namen.count(n) > 1) == []
    assert all(len(n) <= 40 for n in namen)  # kurz: passt in Filter und Überschrift


def test_katalog_liest_namen() -> None:
    regeln = lies_katalog(
        "## Stufe c – je Fahrt\n| Nr | Name | Regel | Kapitel | Schwere | Ab | Status |\n"
        "|---|---|---|---|---|---|---|\n"
        "| C12 | Ist-Zeit in der Zukunft | Zeit `Real` … | 6.1 | Fehler | 2.x | x |\n"
    )
    assert regeln["C12"].name == "Ist-Zeit in der Zukunft"
    assert regeln["C12"].text == "Zeit Real …"


def test_regel_mit_name() -> None:
    assert regel_mit_name("C12") == "C12 · Ist-Zeit in der Zukunft"
    assert regel_mit_name("Z9") == "Z9"  # unbekannt: nur das Kürzel


def _hochladen() -> tuple[TestClient, str]:
    client = TestClient(erstelle_app(lade_konfiguration()))
    ort = client.post(
        "/pruefen",
        files=[("dateien", ("liste.txt", erzeuge_event_liste(), "text/plain"))],
        follow_redirects=False,
    ).headers["location"]
    return client, str(ort)


def test_oberflaeche_zeigt_namen() -> None:
    client, ort = _hochladen()
    seite = client.get(ort).text
    assert "<b>B3</b> Status Unbekannt ohne Zeit" in seite  # Befundliste
    assert '<option value="B3">B3 · Status Unbekannt ohne Zeit</option>' in seite  # Regelfilter
    fahrten = "".join(client.get(f"{ort}/fahrt/{i}").text for i in range(1, 7))
    assert "C2 · Prognose springt zurück</span>:" in fahrten  # Perlenschnur


def test_excel_hat_regelnamen() -> None:
    client, ort = _hochladen()
    mappe = load_workbook(BytesIO(client.get(f"{ort}/excel").content))
    zeilen = list(mappe["Befunde"].iter_rows(values_only=True))
    kopf = list(zeilen[0])
    assert kopf[1:3] == ["Regel", "Regelname"]
    assert ("B3", "Status Unbekannt ohne Zeit") in {(z[1], z[2]) for z in zeilen[1:]}
