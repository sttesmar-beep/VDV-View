"""Einstellungen: Standardwerte, Umlenkung, kaputte Eingaben."""

from __future__ import annotations

from pathlib import Path

import pytest

from vdv_view.konfiguration import ADRESSE, STANDARD_PORT, lade_konfiguration


def test_standardwerte_ohne_umgebung() -> None:
    konf = lade_konfiguration({})
    assert konf.port == STANDARD_PORT
    assert konf.daten_ordner == Path.home() / "vdv-view" / "mitschnitte"
    assert konf.protokoll_stufe == "INFO"


def test_umlenkung_per_umgebung(tmp_path: Path) -> None:
    konf = lade_konfiguration(
        {
            "VDV_VIEW_DATEN": str(tmp_path / "ä ö"),
            "VDV_VIEW_PORT": "9000",
            "VDV_VIEW_PROTOKOLL_STUFE": "debug",
        }
    )
    assert konf.daten_ordner == tmp_path / "ä ö"
    assert konf.port == 9000
    assert konf.protokoll_stufe == "DEBUG"


@pytest.mark.parametrize("wert", ["abc", "", "80", "70000", "8453;rm"])
def test_ungueltiger_port_wird_abgelehnt(wert: str) -> None:
    with pytest.raises(ValueError, match="VDV_VIEW_PORT"):
        lade_konfiguration({"VDV_VIEW_PORT": wert})


def test_adresse_nur_lokal() -> None:
    assert ADRESSE == "127.0.0.1"
