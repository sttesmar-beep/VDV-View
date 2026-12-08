"""Steig: Tafel zeigt den aktuellen Steig mit Wechsel; E8 Steigwechsel (Hinweis) und Steig fehlt."""

from __future__ import annotations

from datetime import timedelta
from io import BytesIO

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from tests.test_dfi import antwort, lage
from tests.test_kommunikation import mitschnitt, ortszeit_berlin
from vdv_view.analyse import Analyse
from vdv_view.app import erstelle_app
from vdv_view.dfi import tafel
from vdv_view.excel import erzeuge_excel
from vdv_view.konfiguration import lade_konfiguration
from vdv_view.pruefung import HINWEIS, WARNUNG

__all__ = ["ortszeit_berlin"]

GESENDET = "<HaltepositionsText>2</HaltepositionsText>"


def mit_steig(steig: str | None, **werte: object) -> str:
    """AZBFahrplanlage mit Steig; None = Element fehlt."""
    xml = lage(**werte)  # type: ignore[arg-type]
    neu = "" if steig is None else f"<HaltepositionsText>{steig}</HaltepositionsText>"
    return xml.replace(GESENDET, neu)


def verlauf(*steige: str | None) -> Analyse:
    """Eine Abfahrt (Plan 10:00), je Steig eine Meldung, Empfang 09:00, 09:10, 09:20 …"""
    return mitschnitt(
        *(
            (600 * i, antwort(mit_steig(s, zst=f"09:{10 * i:02d}", ab=("10:00", "10:02"))))
            for i, s in enumerate(steige)
        ),
        dienst="DFI",
    )


def e8(analyse: Analyse) -> list[tuple[str, str, int]]:
    return [(b.schwere, b.text, b.telegramm) for b in analyse.befunde if b.regel == "E8"]


def test_e8_steigwechsel_hinweis() -> None:
    assert e8(verlauf("2", "2", "A&amp;1 'x'")) == [
        (
            HINWEIS,
            "Steigwechsel 2 → A&1 'x' (gemeldet 09:20:00) – Linie L1 → Groß-Gerau \"Süd\" 50% "
            "& Co; 'x' am Anzeiger 11, Plan 10:00:00+01:00",
            3,
        )
    ]


def test_e8_steig_fehlt_ploetzlich_warnung() -> None:
    befunde = e8(verlauf("2", None, "2"))
    assert [(s, t.split(" –")[0], n) for s, t, n in befunde] == [
        (WARNUNG, "Steig fehlt plötzlich, zuvor 2 (gemeldet 09:10:00)", 2),
    ]


def test_e8_gegenproben() -> None:
    assert e8(verlauf("2", "2", "2")) == []
    assert e8(verlauf(None, "", "3")) == []  # Steig erst nachgereicht: kein Wechsel
    assert e8(verlauf(None, None)) == []


def test_tafel_zeigt_aktuellen_steig_und_wechsel() -> None:
    analyse = verlauf("2", "2", "B7")
    erste, _, dritte = analyse.abfahrten[0].meldungen
    assert erste.gueltig_ab is not None and dritte.gueltig_ab is not None
    vorher = tafel(analyse.abfahrten, "11", erste.gueltig_ab + timedelta(seconds=1)).zeilen[0]
    assert (vorher.steig, vorher.steig_alt) == ("2", "")
    nachher = tafel(analyse.abfahrten, "11", dritte.gueltig_ab + timedelta(seconds=1)).zeilen[0]
    assert (nachher.steig, nachher.steig_alt) == ("B7", "2")
    weg = tafel(verlauf("2", None).abfahrten, "11", dritte.gueltig_ab).zeilen[0]
    assert (weg.steig, weg.steig_alt) == ("", "2")


def test_tafel_html_streicht_alten_steig() -> None:
    client = TestClient(erstelle_app(lade_konfiguration()))
    analyse = verlauf("2", "B7")
    zweite = analyse.abfahrten[0].meldungen[1]
    assert zweite.gueltig_ab is not None
    xml = "\n".join(
        antwort(mit_steig(s, zst=z, ab=("10:00", "10:02")))
        for s, z in (("2", "09:00"), ("B7", "09:10"))
    )
    ort = client.post("/pruefen", data={"text": xml}, follow_redirects=False).headers["location"]
    zeit = int(zweite.gueltig_ab.timestamp()) + 60
    html = client.get(f"{ort}/anzeiger/11/tafel", params={"zeit": zeit}).text
    assert '<del title="Steig vorher">2</del> <ins title="Steig neu">B7</ins>' in html


def test_excel_steig_zuletzt() -> None:
    mappe = load_workbook(BytesIO(erzeuge_excel(verlauf("2", "B7"))))
    zeilen = list(mappe["Abfahrten"].iter_rows(values_only=True))
    kopf = list(zeilen[0])
    zeile = zeilen[1]
    assert (zeile[kopf.index("Steig")], zeile[kopf.index("Steig zuletzt")]) == ("2", "B7")
