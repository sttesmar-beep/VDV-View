"""RMV-Abgleich mit künstlichen Antworten: Schlüssel, Suche, Zuordnung, Fehler, Oberfläche.

Keine echten Abfragen, keine echten Daten. Der Aufbau der Antworten folgt der HAFAS-Schnittstelle
des RMV (location.name, departureBoard, journeyDetail).
"""

from __future__ import annotations

import io
import logging
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from vdv_view import rmv
from vdv_view.analyse import analysiere
from vdv_view.app import erstelle_app
from vdv_view.konfiguration import lade_konfiguration
from vdv_view.perlenschnur import Perlenschnur, baue_perlenschnur
from vdv_view.rmv import (
    Abruf,
    RmvFehler,
    dhid_haltestelle,
    gleiche_ab,
    https_abruf,
    lies_fahrtverlauf,
    lies_zugang,
)
from vdv_view.schemas import SchemaVerzeichnis

SCHLUESSEL = "test-schluessel-0815"  # künstlich


@pytest.fixture(autouse=True)
def ortszeit_berlin(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """RMV-Zeiten sind Ortszeit; Tests laufen unabhängig von der Zone des Rechners."""
    if not hasattr(time, "tzset"):
        pytest.skip("Zeitzone lässt sich auf diesem System nicht umstellen")
    monkeypatch.setenv("TZ", "Europe/Berlin")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def halt(halt_id: str, name: str, ab: str = "", an: str = "", pab: str = "", pan: str = "") -> str:
    def zeit(feld: str, wert: str) -> str:
        return f"<{feld}>2026-12-07T{wert}+01:00</{feld}>" if wert else ""

    return (
        f"<IstHalt><HaltID>{halt_id}</HaltID><HaltestellenName>{name}</HaltestellenName>"
        + zeit("Abfahrtszeit", ab)
        + zeit("Ankunftszeit", an)
        + zeit("IstAbfahrtPrognose", pab)
        + zeit("IstAnkunftPrognose", pan)
        + "</IstHalt>"
    )


def perlenschnur(halte: str, linie: str = "17") -> Perlenschnur:
    xml = (
        "<AUSNachricht><IstFahrt><FahrtRef><FahrtID>"
        "<FahrtBezeichner>071226_17_1</FahrtBezeichner><Betriebstag>2026-12-07</Betriebstag>"
        f"</FahrtID></FahrtRef><Komplettfahrt>true</Komplettfahrt>{halte}"
        f"<LinienText>{linie}</LinienText></IstFahrt></AUSNachricht>"
    )
    analyse = analysiere([("t.xml", xml.encode("utf-8"))], SchemaVerzeichnis(Path("/nicht/da")))
    return baue_perlenschnur(analyse.fahrten[0], analyse.telegramme)


STANDARD_HALTE = (
    halt("de:06434:1001:1:1", "Start", ab="14:44:00", pab="14:44:00")
    + halt(
        "de:06434:1002:2:2", "Mitte", an="14:50:00", ab="14:50:00", pan="15:15:00", pab="15:15:00"
    )
    + halt("9000003", "Ohne DHID", an="14:55:00", ab="14:55:00")
    + halt("de:06434:1004:1:1", "Ende", an="15:00:00", pan="15:25:00")
)


def stop(dhid: str, name: str, **felder: Any) -> dict[str, Any]:
    eintrag: dict[str, Any] = {"name": name, "altId": [dhid], "extId": "3" + dhid[-6:]}
    for feld, wert in felder.items():
        eintrag[feld] = wert
    if "depTime" in felder:
        eintrag["depDate"] = "2026-12-07"
    if "arrTime" in felder:
        eintrag["arrDate"] = "2026-12-07"
    return eintrag


JOURNEY = {
    "Stops": {
        "Stop": [
            stop("de:06434:1001", "Start", depTime="14:44:00", depPrognosisType="PROGNOSED"),
            stop(
                "de:06434:1002",
                "Mitte",
                arrTime="14:50:00",
                depTime="14:50:00",
                rtArrTime="15:15:00",
                rtDepTime="15:15:00",
                arrPrognosisType="PROGNOSED",
                depPrognosisType="PROGNOSED",
                depTrack="Bstg. 8",
                rtDepTrack="Bstg. 9",
            ),
            stop("de:06434:1009", "Nur beim RMV", arrTime="14:57:00", depTime="14:57:00"),
            stop(
                "de:06434:1004",
                "Ende",
                arrTime="15:00:00",
                rtArrTime="15:20:00",
                arrPrognosisType="CORRECTED",
            ),
        ]
    },
    "Product": [{"line": "17", "displayNumber": "17", "operator": "Stadtbus"}],
    "Directions": {"Direction": [{"value": "Ende"}]},
    "planRtTs": "2026-12-07T15:22:45.000+01:00",
}


def abfahrt(linie: str, zeit: str, ref: str) -> dict[str, Any]:
    return {
        "name": f"Bus {linie}",
        "date": "2026-12-07",
        "time": zeit,
        "JourneyDetailRef": {"ref": ref},
        "ProductAtStop": {"line": linie, "displayNumber": linie},
    }


class FalscherRmv:
    """Antwortet wie die RMV-Schnittstelle und merkt sich die Abfragen."""

    def __init__(self) -> None:
        self.abfragen: list[tuple[str, dict[str, str]]] = []
        self.orte: dict[str, Any] = {
            "stopLocationOrCoordLocation": [
                {"StopLocation": {"name": "Anderer Ort", "extId": "3999999", "altId": ["de:1:2"]}},
                {"StopLocation": {"name": "Start", "extId": "3001001", "altId": ["de:06434:1001"]}},
            ]
        }
        self.abfahrten: dict[str, Any] = {
            "Departure": [
                abfahrt("18", "14:44:00", "falsche-linie"),
                abfahrt("17", "14:47:00", "zu-spaet"),
                abfahrt("17", "14:44:00", "richtig"),
            ]
        }
        self.verlauf: dict[str, Any] = JOURNEY

    def __call__(self, methode: str, parameter: dict[str, str]) -> dict[str, Any]:
        self.abfragen.append((methode, parameter))
        return {
            "location.name": self.orte,
            "departureBoard": self.abfahrten,
            "journeyDetail": self.verlauf,
        }[methode]


def test_dhid_haltestelle() -> None:
    assert dhid_haltestelle("de:06434:2349:1:1") == "de:06434:2349"
    assert dhid_haltestelle(" DE:06434:2349 ") == "DE:06434:2349"
    assert dhid_haltestelle("10153401") == ""
    assert dhid_haltestelle("de::1") == ""
    assert dhid_haltestelle("") == ""


def test_schluessel_aus_umgebung_oder_datei(tmp_path: Path) -> None:
    datei = tmp_path / "rmv-zugang.txt"
    umgebung = {rmv.UMGEBUNG_DATEI: str(datei)}
    assert lies_zugang(umgebung) is None  # keine Datei
    datei.write_text("﻿  " + SCHLUESSEL + "\r\n", encoding="utf-8")
    assert lies_zugang(umgebung) == SCHLUESSEL  # BOM, Leerzeichen, Windows-Zeilenende
    assert lies_zugang({**umgebung, rmv.UMGEBUNG_ZUGANG: "aus-umgebung"}) == "aus-umgebung"
    datei.write_text("\n", encoding="utf-8")
    assert lies_zugang(umgebung) is None
    standard = rmv.zugangsdatei({"LOCALAPPDATA": str(tmp_path)})
    assert standard == tmp_path / "VDV-View" / "rmv-zugang.txt"


def test_nur_https() -> None:
    with pytest.raises(ValueError, match="https"):
        https_abruf(SCHLUESSEL, basis="http://beispiel.invalid/hapi")


class Antwort(io.BytesIO):
    def __enter__(self) -> Antwort:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()


def test_abruf_schickt_schluessel_aber_protokolliert_ihn_nie(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    adressen: list[str] = []

    def urlopen(adresse: str, timeout: float, context: object) -> Antwort:
        adressen.append(adresse)
        return Antwort(b'{"ok": 1}')

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    caplog.set_level(logging.DEBUG)
    ergebnis = https_abruf(SCHLUESSEL)("location.name", {"input": "de:06434:1001"})
    assert ergebnis == {"ok": 1}
    assert adressen[0].startswith("https://www.rmv.de/hapi/location.name?")
    assert f"accessId={SCHLUESSEL}" in adressen[0] and "format=json" in adressen[0]
    assert SCHLUESSEL not in caplog.text and "location.name" in caplog.text


@pytest.mark.parametrize(
    ("fehler", "erwartet"),
    [
        (urllib.error.HTTPError("u", 401, "Unauthorized", {}, None), "Schlüssel abgelehnt"),  # type: ignore[arg-type]
        (urllib.error.HTTPError("u", 500, "Server", {}, None), "HTTP 500"),  # type: ignore[arg-type]
        (urllib.error.URLError(f"reset bei accessId={SCHLUESSEL}"), "nicht erreichbar"),
        (TimeoutError("timed out"), "nicht erreichbar"),
    ],
)
def test_abruf_fehler_ohne_schluessel(
    monkeypatch: pytest.MonkeyPatch, fehler: Exception, erwartet: str
) -> None:
    def urlopen(adresse: str, timeout: float, context: object) -> Antwort:
        raise fehler

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    with pytest.raises(RmvFehler, match=erwartet) as info:
        https_abruf(SCHLUESSEL)("departureBoard", {"id": "1"})
    assert SCHLUESSEL not in str(info.value)


@pytest.mark.parametrize(
    ("inhalt", "erwartet"),
    [
        (b"kein json", "kein gültiges JSON"),
        (
            b'{"errorCode": "API_AUTH", "errorText": "falscher Schluessel test-schluessel-0815"}',
            "meldet einen Fehler",
        ),
    ],
)
def test_abruf_kaputte_antworten(
    monkeypatch: pytest.MonkeyPatch, inhalt: bytes, erwartet: str
) -> None:
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: Antwort(inhalt))
    with pytest.raises(RmvFehler, match=erwartet) as info:
        https_abruf(SCHLUESSEL)("journeyDetail", {"id": "x"})
    assert SCHLUESSEL not in str(info.value)


def test_suche_findet_richtige_fahrt_und_ordnet_zu() -> None:
    schnur = perlenschnur(STANDARD_HALTE)
    falsch = FalscherRmv()
    abgleich = gleiche_ab(schnur, falsch)
    assert abgleich.fehler == ""
    # Abfragen: Haltestelle per DHID (ohne Steig), Abfahrten ab Soll − 2 min, richtige Fahrt
    assert [m for m, _ in falsch.abfragen] == ["location.name", "departureBoard", "journeyDetail"]
    assert falsch.abfragen[0][1]["input"] == "de:06434:1001"
    assert falsch.abfragen[1][1] == {
        "id": "3001001",
        "date": "2026-12-07",
        "time": "14:42",
        "duration": "5",
    }
    assert falsch.abfragen[2][1] == {"id": "richtig"}
    assert abgleich.fahrt is not None and abgleich.fahrt.betreiber == "Stadtbus"
    # Zuordnung über die DHID; Halt ohne DHID bleibt frei, „Nur beim RMV“ wird genannt
    assert {i: r.name for i, r in abgleich.je_halt.items()} == {0: "Start", 1: "Mitte", 3: "Ende"}
    assert [r.name for r in abgleich.nur_rmv] == ["Nur beim RMV"]
    assert (abgleich.zugeordnet, abgleich.mit_echtzeit) == (3, 3)
    # Abweichung RMV − ITCS: Start pünktlich (Prognoseart ohne Zeit), Mitte gleich, Ende −5 min
    halte = schnur.halte
    assert [abgleich.abweichung_minuten(i, halte[i]) for i in (0, 1, 2, 3)] == [0, 0, None, -5]
    ende = abgleich.je_halt[3]
    assert ende.art == "CORRECTED" and ende.echt_an == datetime.fromisoformat(
        "2026-12-07T15:20:00+01:00"
    )
    mitte = abgleich.je_halt[1]
    assert (mitte.steig, mitte.echt_steig) == ("Bstg. 8", "Bstg. 9")


def test_fehlerfaelle_werden_verstaendlich() -> None:
    ohne_dhid = perlenschnur(
        halt("9000001", "A", ab="10:00:00") + halt("9000002", "B", an="10:05:00")
    )
    assert "eigene Haltnummern" in gleiche_ab(ohne_dhid, FalscherRmv()).fehler

    schnur = perlenschnur(STANDARD_HALTE)
    unbekannt = FalscherRmv()
    unbekannt.orte = {"stopLocationOrCoordLocation": []}
    assert "beim RMV unbekannt" in gleiche_ab(schnur, unbekannt).fehler

    keine_abfahrt = FalscherRmv()
    keine_abfahrt.abfahrten = {"Departure": [abfahrt("17", "15:44:00", "x")]}
    fehler = gleiche_ab(schnur, keine_abfahrt).fehler
    assert "keine Abfahrt der Linie 17" in fehler and "14:44" in fehler

    leer = FalscherRmv()
    leer.verlauf = {"Stops": {"Stop": []}}
    assert "keine Halte" in gleiche_ab(schnur, leer).fehler

    ohne_linie = perlenschnur(STANDARD_HALTE, linie="")
    assert "keine Linie" in gleiche_ab(ohne_linie, FalscherRmv()).fehler
    assert "Kein RMV-Schlüssel" in gleiche_ab(schnur, None).fehler


def test_einzelner_stop_als_objekt_und_ausfall() -> None:
    fahrt = lies_fahrtverlauf(
        {"Stops": {"Stop": stop("de:06434:1001", "A", depTime="10:00:00", cancelled=True)}}
    )
    assert len(fahrt.halte) == 1 and fahrt.halte[0].faellt_aus
    assert fahrt.halte[0].hat_echtzeit is False


def test_ringlinie_ordnet_in_reihenfolge_zu() -> None:
    ring = perlenschnur(
        halt("de:06434:1001:1:1", "Ring", ab="10:00:00")
        + halt("de:06434:1002:1:1", "B", an="10:10:00", ab="10:10:00")
        + halt("de:06434:1001:1:1", "Ring", an="10:50:00")
    )
    verlauf = lies_fahrtverlauf(
        {
            "Stops": {
                "Stop": [
                    stop("de:06434:1001", "Ring", depTime="10:00:00"),
                    stop("de:06434:1002", "B", arrTime="10:10:00", depTime="10:10:00"),
                    stop("de:06434:1001", "Ring", arrTime="10:50:00"),
                ]
            }
        }
    )
    abgleich = rmv.ordne_zu(ring, verlauf)
    assert [abgleich.je_halt[i].soll_an for i in (0, 2)] == [
        None,
        datetime.fromisoformat("2026-12-07T10:50:00+01:00"),
    ]


def mitschnitt() -> bytes:
    return (
        "<AUSNachricht><IstFahrt><FahrtRef><FahrtID><FahrtBezeichner>071226_17_1</FahrtBezeichner>"
        "<Betriebstag>2026-12-07</Betriebstag></FahrtID></FahrtRef>"
        f"<Komplettfahrt>true</Komplettfahrt>{STANDARD_HALTE}<LinienText>17</LinienText>"
        "</IstFahrt></AUSNachricht>"
    ).encode()


def test_oberflaeche_mit_rmv() -> None:
    falsch = FalscherRmv()
    abruf: Abruf = falsch
    client = TestClient(erstelle_app(lade_konfiguration(), rmv_abruf=lambda: abruf))
    antwort = client.post("/pruefen", files=[("dateien", ("t.xml", mitschnitt(), "text/xml"))])
    kennung = str(antwort.url).rsplit("/", 1)[1]
    seite = client.get(f"/analyse/{kennung}/fahrt/1").text
    assert f'href="/analyse/{kennung}/fahrt/1/rmv">Bei RMV nachsehen' in seite
    assert falsch.abfragen == []  # erst auf Knopfdruck
    mit = client.get(f"/analyse/{kennung}/fahrt/1/rmv").text
    assert "3 von 4 Halten zugeordnet" in mit and "3 mit RMV-Echtzeit" in mit
    assert "vom RMV korrigiert" in mit and "-5 min gegenüber ITCS" in mit
    assert "gleich wie ITCS" in mit and "Steig Bstg. 9" in mit
    assert "Halt nicht im RMV-Fahrtverlauf" in mit and "Nur beim RMV" in mit
    assert client.get(f"/analyse/{kennung}/fahrt/99/rmv").status_code == 404


def test_oberflaeche_ohne_schluessel_und_mit_fehler(tmp_path: Path) -> None:
    def kaputt() -> Abruf | None:
        raise RmvFehler("Schlüsseldatei ist nicht lesbar")

    for fabrik, text in ((lambda: None, "Kein RMV-Schlüssel hinterlegt"), (kaputt, "nicht lesbar")):
        client = TestClient(erstelle_app(lade_konfiguration(), rmv_abruf=fabrik))
        antwort = client.post("/pruefen", files=[("dateien", ("t.xml", mitschnitt(), "text/xml"))])
        kennung = str(antwort.url).rsplit("/", 1)[1]
        seite = client.get(f"/analyse/{kennung}/fahrt/1/rmv").text
        assert "RMV-Abgleich nicht möglich" in seite and text in seite
        assert "Erneut versuchen" in seite
