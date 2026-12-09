"""RMV-Echtzeitstatistik (HAFAS „Realtime Statistik“) lesen und mit dem Mitschnitt abgleichen.

Nur künstliche Seiten im Aufbau der echten: Datentabelle `rtData[n] = new Array(...)` mit 13
Feldern, Haltestellenname URL-kodiert in ISO-8859-1.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.test_fahrtregeln import TAG, csv_zeile, halt, ist_fahrt
from tests.test_kommunikation import ortszeit_berlin
from vdv_view.analyse import Analyse, analysiere
from vdv_view.app import erstelle_app
from vdv_view.konfiguration import lade_konfiguration
from vdv_view.pruefung import HINWEIS, WARNUNG
from vdv_view.rtprobleme import RtProbleme
from vdv_view.rtstatistik import (
    ADRESSE,
    RtFehler,
    RtStatistik,
    hole_statistik,
    lies_statistik,
)
from vdv_view.schemas import SchemaVerzeichnis

__all__ = ["ortszeit_berlin"]

TAG_RMV = TAG[5:7] + TAG[8:10]  # 0115
DATUM = f"{TAG[8:10]}.{TAG[5:7]}.{TAG[:4]}"  # 15.01.2026


def rt_zeile(
    n: int,
    kennung: str,
    aktuell: int,
    halt_nr: str = "003017519",
    zeit: str = "10:10",
    art: str = "arr",
    name: str = "H%FCnfelden%20Ohren%20%27Mitte%27",
    provider: str = "Quelle (rms)",
    linie: str = "Bus L1",
) -> str:
    kurz = "an" if art == "arr" else "ab"
    return (
        f"rtData[{n}] = new Array('{aktuell}',' {aktuell + 1}','{halt_nr}|{art}|{zeit}|{DATUM}',"
        f"\" {name}\",' {kurz} {zeit}',' {DATUM}','1/2/3/4/80|{DATUM}|{halt_nr}|{art}',"
        f"' {linie}','{linie}',' {provider}',' {TAG_RMV}-{kennung}',' 8200949',' 49880235'); \n"
    )


def seite(*zeilen: str, stand: str = f"10:05 {DATUM}") -> str:
    return (
        '<html><head><meta charset="UTF-8"><title>Realtime Statistik</title></head><body>'
        f"<p><strong>Zeitpunkt der Aufbereitung:</strong> {stand}</p>"
        "<script>var rtData =  new Array(); var cat;\n" + "".join(zeilen) + "var rows = 1;</script>"
        "</body></html>"
    )


SEITE = seite(
    rt_zeile(0, "1#L1#SRC", 6),  # RMV 6 min, Mitschnitt 1 min → R1
    rt_zeile(1, "2#L1#SRC", 2),  # 2 gegen 1 min: unter der Schwelle
    rt_zeile(2, "1#L1#ANDERE", 9, provider="Andere"),  # gleicher Bezeichner, fremde Quelle
    rt_zeile(3, "4#L1#SRC", 3),  # Quelle des Mitschnitts, Fahrt fehlt dort → R3
    rt_zeile(4, "99#X#FREMD", 12, provider="Fremd"),  # fremde Quelle: egal
)

HALTE = halt("de:06533:17518:1:1", "10:00", "10:01") + halt("de:06533:17519:1:1", "10:10", "10:11")


def mitschnitt() -> bytes:
    """Drei Fahrten, alle um 10:05 Ortszeit (Stand der Statistik) unterwegs."""
    zeilen = [csv_zeile(f"09:0{i}", ist_fahrt(fahrt=f"{i}#L1", halte=HALTE)) for i in (1, 2, 3)]
    zeilen += [csv_zeile("09:07", ist_fahrt(fahrt="1#L1", halte=HALTE))]
    return "".join(zeilen).encode("utf-8")


def pruefe(tmp_path: Path, html: str = SEITE, adresse: str = ADRESSE) -> Analyse:
    statistik = lies_statistik(html, adresse)
    return analysiere([("m.csv", mitschnitt())], SchemaVerzeichnis(tmp_path), rt=statistik)


def r_befunde(analyse: Analyse) -> list[tuple[str, str, str]]:
    return sorted((b.regel, b.schwere, b.text) for b in analyse.befunde if b.regel in ("R1", "R2"))


R1 = (
    "Verspätung weicht von der RMV-Echtzeitstatistik ab: Fahrt 1#L1 – RMV 6 min, Mitschnitt "
    "1 min am Halt de:06533:17519:1:1 (an 10:10), Stand 10:05"
)
R2 = (
    "Fahrt fehlt in der RMV-Echtzeitstatistik: 3#L1 ist laut Mitschnitt um 10:05 unterwegs – "
    "Zuordnung bei der RMV prüfen"
)


def test_lies_statistik() -> None:
    statistik = lies_statistik(SEITE, ADRESSE)
    assert statistik.alle
    assert statistik.stand == datetime(2026, 1, 15, 10, 5).astimezone()
    assert len(statistik.fahrten) == 5
    erste = statistik.fahrten[0]
    assert (erste.aktuell, erste.maximal, erste.halt_nr, erste.art) == (6, 7, "003017519", "an")
    assert erste.halt_name == "Hünfelden Ohren 'Mitte'"
    assert (erste.tag, erste.rest, erste.linie, erste.provider) == (
        TAG_RMV,
        "1#L1#SRC",
        "Bus L1",
        "Quelle (rms)",
    )
    assert erste.zeit == datetime(2026, 1, 15, 10, 10).astimezone()


def test_nur_verspaetete_ansicht_erkannt() -> None:
    adresse = ADRESSE.replace("&showAllJourneys=1", "")
    assert not lies_statistik(SEITE, adresse).alle


def test_seite_ohne_daten() -> None:
    with pytest.raises(RtFehler, match="keine Echtzeitstatistik"):
        lies_statistik("<html><body>Wartung</body></html>", ADRESSE)
    leer = lies_statistik(seite(), ADRESSE)  # Tabelle da, aber leer: kein Fehler
    assert leer.fahrten == []


def test_nur_https() -> None:
    with pytest.raises(RtFehler, match="Nur https"):
        hole_statistik("ftp://beispiel.invalid/statistik")


def test_abgleich_r1_r2_und_fehlende(tmp_path: Path) -> None:
    analyse = pruefe(tmp_path)
    assert r_befunde(analyse) == [("R1", HINWEIS, R1), ("R2", WARNUNG, R2)]
    rt = analyse.rt
    assert rt is not None
    assert rt.quellen == [("SRC", 2)]
    assert [f.rest for f in rt.fehlt_im_mitschnitt] == ["4#L1#SRC"]
    treffer = rt.je_fahrt[analyse.fahrten[0].schluessel]
    assert (treffer.rmv.rest, treffer.mitschnitt_min, treffer.halt_id) == (
        "1#L1#SRC",
        1,
        "de:06533:17519:1:1",
    )
    assert rt.info == (
        "Stand 15.01.2026 10:05, alle Fahrten: 5 Fahrten, davon 2 im Mitschnitt gefunden "
        "(Quelle SRC: 2) – 1 Abweichung ab 3 min, 1 Fahrt fehlt bei der RMV, "
        "1 RMV-Fahrt fehlt im Mitschnitt"
    )
    # R1 am Halt, R2 an der Fahrt
    r1 = next(b for b in analyse.befunde if b.regel == "R1")
    assert r1 in analyse.fahrten[0].befunde and r1.telegramm == 1  # letzte Meldung vor dem Stand
    r2 = next(b for b in analyse.befunde if b.regel == "R2")
    assert r2 in analyse.fahrten[2].befunde


def test_r1_nutzt_stand_der_statistik(tmp_path: Path) -> None:
    """Spätere Meldungen im Mitschnitt zählen nicht: verglichen wird zum Stand der Statistik."""
    spaet = halt("de:06533:17518:1:1", "10:00", "10:08") + halt(
        "de:06533:17519:1:1", "10:10", "10:16"
    )
    daten = (
        csv_zeile("09:01", ist_fahrt(fahrt="1#L1", halte=HALTE))
        + csv_zeile("09:09", ist_fahrt(fahrt="1#L1", halte=spaet))
    ).encode("utf-8")
    statistik = lies_statistik(seite(rt_zeile(0, "1#L1#SRC", 6)), ADRESSE)
    analyse = analysiere([("m.csv", daten)], SchemaVerzeichnis(tmp_path), rt=statistik)
    assert [b.regel for b in analyse.befunde if b.regel == "R1"] == ["R1"]


def test_halt_ueber_soll_zeit_wenn_haltnummer_fremd(tmp_path: Path) -> None:
    html = seite(rt_zeile(0, "1#L1#SRC", 6, halt_nr="009332642"))
    analyse = pruefe(tmp_path, html)
    assert analyse.rt is not None
    assert analyse.rt.je_fahrt[analyse.fahrten[0].schluessel].halt_id == "de:06533:17519:1:1"


def test_nur_verspaetete_kein_fehlen(tmp_path: Path) -> None:
    analyse = pruefe(tmp_path, adresse=ADRESSE.replace("&showAllJourneys=1", ""))
    assert r_befunde(analyse) == [("R1", HINWEIS, R1)]
    assert analyse.rt is not None and analyse.rt.fehlt_im_mitschnitt == []
    assert "nur verspätete Fahrten – Fehlen nicht bewertet" in analyse.rt.info


def test_stand_ausserhalb_des_mitschnitts(tmp_path: Path) -> None:
    analyse = pruefe(tmp_path, seite(rt_zeile(0, "1#L1#SRC", 6), stand=f"11:30 {DATUM}"))
    assert r_befunde(analyse) == []
    assert analyse.rt is not None
    assert analyse.rt.info.endswith(
        "Stand liegt außerhalb des Mitschnitts – Abweichungen und Fehlen nicht bewertet"
    )
    assert analyse.rt.je_fahrt  # Werte werden trotzdem angezeigt


def test_ohne_treffer_keine_bewertung(tmp_path: Path) -> None:
    analyse = pruefe(tmp_path, seite(rt_zeile(0, "99#X#FREMD", 12)))
    assert r_befunde(analyse) == []
    assert analyse.rt is not None
    assert analyse.rt.info.endswith(
        "keine Fahrt des Mitschnitts gefunden (FahrtBezeichner und Betriebstag)"
    )


def test_bezeichner_mit_raute(tmp_path: Path) -> None:
    """ALVOH-artige FahrtBezeichner enthalten selbst # – Zuordnung über den Anfang der ID."""
    daten = csv_zeile("09:01", ist_fahrt(fahrt="44#1042#ALVOH_#8006", halte=HALTE)).encode()
    statistik = lies_statistik(seite(rt_zeile(0, "44#1042#ALVOH_#8006#ALV", 1)), ADRESSE)
    analyse = analysiere([("m.csv", daten)], SchemaVerzeichnis(tmp_path), rt=statistik)
    assert analyse.rt is not None and analyse.rt.quellen == [("ALV", 1)]


def ohne_probleme() -> RtProbleme:
    raise RtFehler("„Nicht gefundene Fahrten“ im Test nicht abgerufen")


def app_mit(tmp_path: Path, holen: object) -> TestClient:
    app = erstelle_app(lade_konfiguration(), rt_holen=holen, rt_probleme_holen=ohne_probleme)  # type: ignore[arg-type]
    return TestClient(app)


def lade_hoch(client: TestClient) -> str:
    antwort = client.post(
        "/pruefen",
        files=[("dateien", ("m.csv", mitschnitt(), "text/csv"))],
        follow_redirects=False,
    )
    assert antwort.status_code == 303
    return str(antwort.headers["location"])


def test_oberflaeche_holt_statistik(tmp_path: Path) -> None:
    client = app_mit(tmp_path, lambda: lies_statistik(SEITE, ADRESSE))
    alt = lade_hoch(client)
    seite_vorher = client.get(alt).text
    assert "RMV-Echtzeitstatistik holen" in seite_vorher
    antwort = client.post(alt + "/rtstatistik", follow_redirects=False)
    ziel = antwort.headers["location"]
    assert antwort.status_code == 303 and ziel.endswith("#rtstatistik")
    ziel = ziel.removesuffix("#rtstatistik")
    assert ziel != alt
    neu = client.get(ziel).text
    assert "Stand 15.01.2026 10:05, alle Fahrten: 5 Fahrten" in neu
    assert "1 RMV-Fahrt der Quelle SRC fehlt im Mitschnitt" in neu and "0115-4#L1#SRC" in neu
    assert 'class="rt-wert anders"' in neu  # Fahrtenliste: 6 min gegen 1 min
    assert "R1" in neu and "R2" in neu
    fahrt = client.get(ziel + "/fahrt/1").text
    assert '<span class="rt-wert anders">6 min</span>, max. 7 min' in fahrt
    assert "Mitschnitt dort 1 min" in fahrt


def test_oberflaeche_fehler_beim_holen(tmp_path: Path) -> None:
    def kaputt() -> RtStatistik:
        raise RtFehler("RMV nicht erreichbar: Zeitüberschreitung")

    client = app_mit(tmp_path, kaputt)
    alt = lade_hoch(client)
    antwort = client.post(alt + "/rtstatistik", follow_redirects=False)
    assert antwort.status_code == 303 and antwort.headers["location"].startswith(alt)
    seite_danach = client.get(antwort.headers["location"]).text
    assert "RMV nicht erreichbar: Zeitüberschreitung" in seite_danach


def test_version_neu_pruefen_behaelt_statistik(tmp_path: Path) -> None:
    client = app_mit(tmp_path, lambda: lies_statistik(SEITE, ADRESSE))
    alt = lade_hoch(client)
    mit_rt = client.post(alt + "/rtstatistik", follow_redirects=False).headers["location"]
    mit_rt = mit_rt.removesuffix("#rtstatistik")
    neu = client.post(mit_rt + "/version", data={"version": ""}, follow_redirects=False)
    assert "Stand 15.01.2026 10:05" in client.get(neu.headers["location"]).text
