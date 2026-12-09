"""H1–H3: Halte des Mitschnitts gegen die ZHV (zentrales Haltestellenverzeichnis) prüfen."""

from __future__ import annotations

from pathlib import Path

from tests.test_fahrtregeln import TAG, csv_zeile, halt, ist_fahrt
from vdv_view.analyse import Analyse, analysiere
from vdv_view.pruefung import HINWEIS, WARNUNG
from vdv_view.schemas import SchemaVerzeichnis
from vdv_view.zhv import lies_zhv

KOPF = (
    '"SeqNo";"Type";"DHID";"Parent";"Name";"Latitude";"Longitude";"MunicipalityCode";'
    '"Municipality";"DistrictCode";"District";"Description";"Authority";"DelfiName";"THID";'
    '"TariffProvider";"LastOperationDate";"SEV"'
)
ORT = 'Ort; ""Süd"" 50% & \'x\''  # im CSV verdoppelte Anführungszeichen


def zeile(typ: str, dhid: str, name: str, bis: str = "", sev: str = "nein") -> str:
    eltern = ":".join(dhid.split(":")[:-1]) if typ != "S" else dhid
    return (
        f'"1";"{typ}";"{dhid}";"{eltern}";"{name}";"50,1";"8,1";"0";"-";"-";"-";"";"rms";"-";'
        f'"-";"-";"{bis}";"{sev}"'
    )


ZHV = "\n".join(
    [
        KOPF,
        zeile("S", "de:06533:1", ORT, "2026-12-12T00:00:00"),
        zeile("A", "de:06533:1:1", "Bereich 1"),
        zeile("Q", "de:06533:1:1:1", "Steig 1"),
        zeile("Q", "de:06533:1:1:2", "Steig 2"),
        zeile("S", "de:06533:2", "Altstadt", "2025-12-13T00:00:00"),
        zeile("Q", "de:06533:2:1:1", "Altstadt | 1"),
        zeile("S", "de:06533:3", "Wassergasse (Ersatz)", "2026-12-12T00:00:00"),
        zeile("Q", "de:06533:3:99:99", "Wassergasse (Ersatz) | Nxxx"),
        zeile("S", "de:06533:4", "Ohne Datum", "1999-12-31T00:00:00"),
        zeile("Q", "de:06533:4:1:1", "Ohne Datum | 1"),
        zeile("S", "de:08111:9", "Woanders", "2026-12-12T00:00:00"),
    ]
)
HALTE = "".join(
    halt(h, f"10:0{i}")
    for i, h in enumerate(
        [
            "de:06533:1:1:1",  # bekannt
            "de:06533:1:1:9",  # Steig unbekannt
            "de:06533:5:1:1",  # Haltestelle unbekannt
            "de:06533:2:1:1",  # außer Betrieb
            "de:06533:3:99:99",  # Ersatzhalt
            "de:06533:4:1:1",  # 1999-12-31 = ohne Datum, kein Befund
            "A",  # keine DHID: nicht geprüft
        ]
    )
)


def zhv_datei(
    tmp_path: Path, inhalt: str = ZHV, name: str = "zHV_aktuell_csv.2026-11-11.csv"
) -> Path:
    pfad = tmp_path / name
    pfad.write_bytes(("﻿" + inhalt + "\n").encode("utf-8"))
    return pfad


def pruefe(tmp_path: Path, zhv: Path | None) -> Analyse:
    daten = (
        csv_zeile("08:55", ist_fahrt(fahrt="1#L1", halte=HALTE))
        + csv_zeile("08:56", ist_fahrt(fahrt="2#L1", halte=HALTE))
        + csv_zeile("08:57", ist_fahrt(fahrt="1#L1", halte=HALTE))
    ).encode("utf-8")
    return analysiere([("m.csv", daten)], SchemaVerzeichnis(tmp_path), zhv=zhv)


def h_befunde(analyse: Analyse) -> list[tuple[str, str, str, int]]:
    return sorted(
        (b.regel, b.schwere, b.text, 1) for b in analyse.befunde if b.regel.startswith("H")
    )


STEIG = (
    "Halt de:06533:1:1:9 nicht in der ZHV – Haltestelle de:06533:1 (Ort; \"Süd\" 50% & 'x') "
    "bekannt, Steige dort: de:06533:1:1:1, de:06533:1:1:2"
)
GANZ = "Halt de:06533:5:1:1 nicht in der ZHV – auch die Haltestelle de:06533:5 fehlt"
AUSSER = "Halt de:06533:2:1:1 (Altstadt) laut ZHV nur bis 13.12.2025 in Betrieb"
ERSATZ = (
    "Ersatzhalt de:06533:3:99:99 (Wassergasse (Ersatz)) – Umleitung oder Baustelle; "
    "nachgelagerte Systeme (z. B. Fahrplanauskunft) kennen diese Fahrtführung oft nicht"
)


def test_zhv_befunde_je_fahrt_und_halt(tmp_path: Path) -> None:
    analyse = pruefe(tmp_path, zhv_datei(tmp_path))
    erwartet = [
        ("H1", WARNUNG, GANZ, 1),
        ("H1", WARNUNG, STEIG, 1),
        ("H2", HINWEIS, AUSSER, 1),
        ("H3", HINWEIS, ERSATZ, 1),
    ]
    assert h_befunde(analyse) == sorted(erwartet * 2)  # zwei Fahrten, je Fahrt einmal
    gruppen = [(g.regel, g.text, g.anzahl) for g in analyse.gruppen if g.regel.startswith("H")]
    assert sorted(gruppen) == sorted((r, t, 2) for r, _, t, _ in erwartet)
    befund = next(b for b in analyse.befunde if b.regel == "H3")
    assert (befund.objekt_typ, befund.objekt) == ("Halt", "de:06533:3:99:99")
    assert analyse.zhv_info == (
        "ZHV (Stand 2026-11-11): 6 DHIDs geprüft – 2 nicht in der ZHV, 1 außer Betrieb, "
        "1 Ersatzhalt"
    )


def test_ohne_zhv_keine_h_befunde(tmp_path: Path) -> None:
    analyse = pruefe(tmp_path, None)
    assert h_befunde(analyse) == []
    assert analyse.zhv_info == ""


def test_zhv_fehlt_oder_kaputt(tmp_path: Path) -> None:
    analyse = pruefe(tmp_path, tmp_path / "gibt-es-nicht.csv")
    assert h_befunde(analyse) == []
    assert analyse.zhv_info.startswith("ZHV nicht lesbar: ")
    kaputt = zhv_datei(tmp_path, "nur;Mist\n1;2", "zhv.csv")
    analyse = pruefe(tmp_path, kaputt)
    assert h_befunde(analyse) == []
    assert analyse.zhv_info == "ZHV zhv.csv: Spalten DHID, Type, Name fehlen – nicht geprüft"


def test_liest_nur_benoetigte_haltestellen(tmp_path: Path) -> None:
    zhv = lies_zhv(zhv_datei(tmp_path), {"de:06533:1:1:9", "de:06533:4:1:1"})
    assert sorted(zhv.eintraege) == [
        "de:06533:1",
        "de:06533:1:1",
        "de:06533:1:1:1",
        "de:06533:1:1:2",
        "de:06533:4",
        "de:06533:4:1:1",
    ]
    assert zhv.stand == "2026-11-11"


def test_windows_1252(tmp_path: Path) -> None:
    pfad = tmp_path / "zhv.csv"
    pfad.write_bytes(ZHV.replace('""Süd""', "Süd").encode("cp1252"))
    zhv = lies_zhv(pfad, {"de:06533:1:1:1"})
    assert zhv.eintraege["de:06533:1"].name == "Ort; Süd 50% & 'x'"


def test_tag_des_betriebs_selbst_ist_noch_in_betrieb(tmp_path: Path) -> None:
    inhalt = ZHV.replace("2025-12-13T00:00:00", f"{TAG}T00:00:00")
    analyse = pruefe(tmp_path, zhv_datei(tmp_path, inhalt))
    assert not [b for b in analyse.befunde if b.regel == "H2"]


def test_oberflaeche_nutzt_zhv_aus_appdata(tmp_path: Path) -> None:
    from fastapi.testclient import TestClient

    from vdv_view.app import erstelle_app
    from vdv_view.konfiguration import lade_konfiguration

    ordner = tmp_path / "appdata" / "VDV-View"
    ordner.mkdir(parents=True)
    zhv_datei(ordner, name="zhv.csv")
    daten = csv_zeile("08:55", ist_fahrt(fahrt="1#L1", halte=HALTE)).encode("utf-8")
    client = TestClient(erstelle_app(lade_konfiguration()))
    antwort = client.post(
        "/pruefen", files=[("dateien", ("m.csv", daten, "text/csv"))], follow_redirects=False
    )
    assert antwort.status_code == 303
    seite = client.get(antwort.headers["location"]).text
    assert "Probleme je Objekt" in seite and "de:06533:3:99:99" in seite
    assert "ZHV zhv.csv: 6 DHIDs geprüft – 2 nicht in der ZHV" in seite


def test_ohne_dhids_nicht_geprueft(tmp_path: Path) -> None:
    daten = csv_zeile("08:55", ist_fahrt(halte=halt("3019402", "10:00"))).encode("utf-8")
    analyse = analysiere([("m.csv", daten)], SchemaVerzeichnis(tmp_path), zhv=zhv_datei(tmp_path))
    assert analyse.zhv_info == (
        "ZHV (Stand 2026-11-11): keine DHIDs im Mitschnitt (HaltIDs in anderem Format) – "
        "nicht geprüft"
    )
