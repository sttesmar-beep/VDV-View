"""Laden der VDV-Quellen – ohne Netz, mit nachgebauten Downloads."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pytest

from vdv_view.quellen import (
    SCHEMAS,
    SCHRIFTEN,
    QuellenFehler,
    entpacke_sicher,
    lade_aus_netz,
    lade_quellen,
    url_fuer,
)


def _zip_mit(dateien: dict[str, bytes]) -> bytes:
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w") as archiv:
        for name, inhalt in dateien.items():
            archiv.writestr(name, inhalt)
    return puffer.getvalue()


class NachgebautesNetz:
    """Liefert für jede Schema-Adresse ein ZIP mit der Haupt-XSD, sonst ein PDF."""

    def __init__(self) -> None:
        self.aufrufe: list[str] = []
        self.zips = {
            url_fuer(s.pfad): _zip_mit({f"unter/{s.haupt_xsd}": b"<xs/>"}) for s in SCHEMAS
        }

    def __call__(self, url: str) -> bytes:
        self.aufrufe.append(url)
        return self.zips.get(url, b"%PDF-1.4 kuenstlich")


def test_laedt_alles_und_ist_wiederholbar(tmp_path: Path) -> None:
    netz = NachgebautesNetz()
    erst = lade_quellen(tmp_path, laden=netz)
    assert erst == {"geladen": len(SCHEMAS) + len(SCHRIFTEN), "vorhanden": 0}
    verzeichnis = json.loads((tmp_path / "verzeichnis.json").read_text(encoding="utf-8"))
    assert verzeichnis["2015a"]["haupt_xsd"] == (
        "xsd/2015a/unter/VDV453_incl_454_V2015.a_ohne_SIRI_20150630.xsd"
    )
    assert sorted(verzeichnis) == sorted(s.version for s in SCHEMAS)
    zweit = lade_quellen(tmp_path, laden=netz)
    assert zweit == {"geladen": 0, "vorhanden": len(SCHEMAS) + len(SCHRIFTEN)}
    assert len(netz.aufrufe) == len(SCHEMAS) + len(SCHRIFTEN)


def test_nur_xsd_laedt_keine_pdfs(tmp_path: Path) -> None:
    netz = NachgebautesNetz()
    lade_quellen(tmp_path, nur_xsd=True, laden=netz)
    assert not (tmp_path / "schriften").exists()
    assert len(netz.aufrufe) == len(SCHEMAS)


def test_kein_zip_wird_abgelehnt(tmp_path: Path) -> None:
    with pytest.raises(QuellenFehler, match="kein gültiges ZIP"):
        lade_quellen(tmp_path, nur_xsd=True, laden=lambda _url: b"<html>Fehlerseite</html>")


def test_kein_pdf_wird_abgelehnt(tmp_path: Path) -> None:
    netz = NachgebautesNetz()

    def laden(url: str) -> bytes:
        return netz.zips.get(url, b"<html>Anmeldung</html>")

    with pytest.raises(QuellenFehler, match="kein PDF"):
        lade_quellen(tmp_path, laden=laden)


def test_zip_mit_pfad_nach_aussen_wird_abgelehnt(tmp_path: Path) -> None:
    boese = tmp_path / "boese.zip"
    boese.write_bytes(_zip_mit({"../ausserhalb.txt": b"x"}))
    with pytest.raises(QuellenFehler, match="Unsicherer Pfad"):
        entpacke_sicher(boese, tmp_path / "ziel")
    assert not (tmp_path / "ausserhalb.txt").exists()


def test_nur_https(tmp_path: Path) -> None:
    with pytest.raises(QuellenFehler, match="https"):
        lade_aus_netz("http://www.vdv.de/")
    assert all(url_fuer(s.pfad).startswith("https://www.vdv.de/") for s in SCHEMAS)


def test_leerzeichen_in_adressen_werden_kodiert() -> None:
    url = url_fuer("downloads/6118/454v3.1.0 SDS/forced")
    assert url == "https://www.vdv.de/downloads/6118/454v3.1.0%20SDS/forced"
