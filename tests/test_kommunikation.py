"""Kommunikation (Abo-Ablauf): Regeln D1–D4 und Übersicht – Verstoß, Grenzfall, Gegenprobe."""

from __future__ import annotations

import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from vdv_view.analyse import Analyse, analysiere
from vdv_view.kommunikation import (
    D1_LANGSAM,
    D1_NACHLAUF,
    D2_HINWEIS,
    D2_WARNUNG,
    D3_FRIST,
    kommunikation,
)
from vdv_view.pruefung import HINWEIS, WARNUNG
from vdv_view.schemas import SchemaVerzeichnis

TAG = datetime(2026, 1, 15, 8, 0, tzinfo=UTC)
OK = 'Zst="2026-01-15T08:00:00Z" Ergebnis="ok" Fehlernummer="0"/>'


@pytest.fixture(autouse=True)
def ortszeit_berlin(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Befundtexte zeigen Ortszeit; Tests laufen unabhängig von der Zone des Rechners."""
    if not hasattr(time, "tzset"):
        pytest.skip("Zeitzone lässt sich auf diesem System nicht umstellen")
    monkeypatch.setenv("TZ", "Europe/Berlin")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def zst(sekunden: float) -> str:
    return (
        (TAG + timedelta(seconds=sekunden))
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def status_anfrage() -> str:
    return '<StatusAnfrage Sender="Leit;stelle \'1\'" Zst="2026-01-15T08:00:00Z"/>'


def status_antwort(start: str = "2026-01-10T03:00:00Z") -> str:
    return (
        '<StatusAntwort><Status Zst="2026-01-15T08:00:00Z" Ergebnis="ok"/>'
        f"<DatenBereit>false</DatenBereit><StartDienstZst>{start}</StartDienstZst></StatusAntwort>"
    )


def bereit() -> str:
    return '<DatenBereitAnfrage Sender="A" Zst="2026-01-15T08:00:00Z"/>'


def bereit_antwort() -> str:
    return f"<DatenBereitAntwort><Bestaetigung {OK}</DatenBereitAntwort>"


def abrufen() -> str:
    return (
        '<DatenAbrufenAnfrage Sender="B" Zst="2026-01-15T08:00:00Z">'
        "<DatensatzAlle>false</DatensatzAlle></DatenAbrufenAnfrage>"
    )


def abrufen_antwort(weitere: bool = False) -> str:
    return (
        f"<DatenAbrufenAntwort><Bestaetigung {OK}"
        f"<WeitereDaten>{'true' if weitere else 'false'}</WeitereDaten></DatenAbrufenAntwort>"
    )


def mitschnitt(*zeilen: tuple[float, str], dienst: str = "AUS") -> Analyse:
    """CSV-Mitschnitt: (Sekunden ab 08:00 UTC, XML) je Zeile."""
    text = "".join(
        f'{zst(s)},DATA,Sys,{dienst},IN,{len(xml)},"{xml.replace(chr(34), chr(34) * 2)}"\n'
        for s, xml in zeilen
    )
    return analysiere([("k.csv", text.encode("utf-8"))], SchemaVerzeichnis(Path("/nicht/da")))


def d_befunde(analyse: Analyse) -> list[tuple[str, str, int]]:
    return [(b.regel, b.schwere, b.telegramm) for b in analyse.befunde if b.regel.startswith("D")]


def sauberer_ablauf(ende: float = 300) -> list[tuple[float, str]]:
    zeilen: list[tuple[float, str]] = []
    for s in range(0, int(ende) + 1, 60):
        zeilen += [(s, status_anfrage()), (s + 0.1, status_antwort())]
        zeilen += [(s + 1, bereit()), (s + 1.1, bereit_antwort())]
        zeilen += [(s + 2, abrufen()), (s + 2.2, abrufen_antwort())]
    return zeilen


def test_schwellen() -> None:
    assert D1_LANGSAM.total_seconds() == 5 and D1_NACHLAUF.total_seconds() == 30
    assert D2_HINWEIS.total_seconds() == 60 and D2_WARNUNG.total_seconds() == 120
    assert D3_FRIST.total_seconds() == 10


def test_gegenprobe_sauberer_ablauf_und_uebersicht() -> None:
    analyse = mitschnitt(*sauberer_ablauf())
    assert d_befunde(analyse) == []
    k = kommunikation(analyse.telegramme)
    zeilen = {(z.dienst, z.art): z for z in k.zeilen}
    assert list(zeilen) == [("AUS", "DatenAbrufen"), ("AUS", "DatenBereit"), ("AUS", "Status")]
    status = zeilen[("AUS", "Status")]
    assert (status.anfragen, status.antworten, status.ohne_antwort) == (6, 6, 0)
    assert status.median is not None and round(status.median.total_seconds(), 3) == 0.1
    assert zeilen[("AUS", "DatenAbrufen")].maximum == timedelta(seconds=0.2)
    (takt,) = k.status
    assert (takt.dienst, takt.anfragen, takt.takt, takt.luecken, takt.neustarts) == (
        "AUS",
        6,
        timedelta(seconds=60),
        0,
        [],
    )


def test_d1_fehlende_und_langsame_antwort() -> None:
    zeilen = sauberer_ablauf()
    zeilen += [(400, status_anfrage())]  # ohne Antwort, Mitschnitt läuft 31 s weiter
    zeilen += [(420, abrufen()), (425, abrufen_antwort())]  # genau 5 s: Hinweis
    zeilen += [(426, abrufen()), (430.9, abrufen_antwort())]  # 4,9 s: in Ordnung
    zeilen += [(431, status_anfrage()), (431.1, status_antwort())]
    zeilen += [(440, status_anfrage())]  # ohne Antwort, aber am Ende (Nachlauf < 30 s)
    analyse = mitschnitt(*zeilen)
    assert sorted(d_befunde(analyse)) == sorted([("D1", WARNUNG, 37), ("D1", HINWEIS, 39)])
    texte = {b.regel + b.schwere: b.text for b in analyse.befunde if b.regel == "D1"}
    assert texte["D1" + WARNUNG] == "Keine Antwort auf StatusAnfrage (AUS) um 09:06:40"
    assert texte["D1" + HINWEIS] == "Antwort auf DatenAbrufenAnfrage (AUS) nach 5,0 s"


def test_d1_art_ganz_ohne_antworten_nur_ein_sammelhinweis() -> None:
    zeilen: list[tuple[float, str]] = [(s, bereit()) for s in (0, 60, 120)]
    zeilen += [(s + 1, abrufen()) for s in (0, 60, 120)]
    zeilen += [(s + 1.1, abrufen_antwort()) for s in (0, 60, 120)] + [(300, status_anfrage())]
    zeilen += [(300.1, status_antwort())]
    analyse = mitschnitt(*zeilen, dienst="DFI")
    d1 = [b for b in analyse.befunde if b.regel == "D1"]
    assert [(b.schwere, b.text) for b in d1] == [
        (
            HINWEIS,
            "Zu allen 3 DatenBereitAnfrage (DFI) fehlt die Antwort – "
            "vermutlich nicht mitgeschnitten",
        )
    ]


def test_d2_abruf_nach_daten_bereit() -> None:
    def verzoegerung(sekunden: float) -> list[tuple[str, str, int]]:
        zeilen = [(0, bereit()), (0.1, bereit_antwort()), (sekunden, abrufen())]
        zeilen += [
            (sekunden + 0.1, abrufen_antwort()),
            (600, status_anfrage()),
            (600.1, status_antwort()),
        ]
        return [d for d in d_befunde(mitschnitt(*zeilen)) if d[0] == "D2"]

    assert verzoegerung(59) == []
    assert verzoegerung(60) == [("D2", HINWEIS, 1)]
    assert verzoegerung(119) == [("D2", HINWEIS, 1)]
    assert verzoegerung(120) == [("D2", WARNUNG, 1)]
    ohne = mitschnitt(
        (0, bereit()), (0.1, bereit_antwort()), (200, status_anfrage()), (200.1, status_antwort())
    )
    assert [(b.schwere, b.text) for b in ohne.befunde if b.regel == "D2"] == [
        (WARNUNG, "Nach DatenBereitAnfrage (AUS) um 09:00:00 folgt kein DatenAbrufen")
    ]
    am_ende = mitschnitt(
        (0, bereit()), (0.1, bereit_antwort()), (100, status_anfrage()), (100.1, status_antwort())
    )
    assert [b for b in am_ende.befunde if b.regel == "D2"] == []  # Nachlauf < 120 s


def test_d3_weitere_daten() -> None:
    def folge(abstand: float | None) -> list[tuple[str, str, int]]:
        zeilen = [(0, abrufen()), (0.1, abrufen_antwort(weitere=True))]
        if abstand is not None:
            zeilen += [(0.1 + abstand, abrufen()), (0.2 + abstand, abrufen_antwort())]
        zeilen += [(100, status_anfrage()), (100.1, status_antwort())]
        return [d for d in d_befunde(mitschnitt(*zeilen)) if d[0] == "D3"]

    assert folge(10) == []
    assert folge(10.5) == [("D3", WARNUNG, 2)]
    assert folge(None) == [("D3", WARNUNG, 2)]


def test_d4_statusluecke_und_neustart() -> None:
    zeilen: list[tuple[float, str]] = []
    for s in (0, 60, 120, 180, 420, 480):  # Lücke 240 s bei Takt 60 s
        zeilen += [(s, status_anfrage()), (s + 0.1, status_antwort())]
    zeilen[-1] = (480.1, status_antwort("2026-01-15T08:07:30Z"))  # Neustart
    analyse = mitschnitt(*zeilen)
    d4 = [(b.schwere, b.text, b.telegramm) for b in analyse.befunde if b.regel == "D4"]
    assert d4 == [
        (
            HINWEIS,
            "Lücke bei StatusAnfrage (AUS): 240 s zwischen 09:03:00 und 09:07:00 (üblich 60 s)",
            9,
        ),
        (
            HINWEIS,
            "Partner neu gestartet (AUS): "
            "StartDienstZst 2026-01-10T03:00:00Z → 2026-01-15T08:07:30Z",
            12,
        ),
    ]
    (takt,) = kommunikation(analyse.telegramme).status
    assert takt.luecken == 1 and [n[2] for n in takt.neustarts] == ["2026-01-15T08:07:30Z"]


def test_d4_alter_wert_nach_neustart_ist_kein_weiterer_neustart() -> None:
    zeilen: list[tuple[float, str]] = []
    for i, start in enumerate(
        ["2026-01-10T03:00:00Z", "2026-01-12T03:00:00Z", "2026-01-10T03:00:00Z"]
    ):
        zeilen += [(i * 60, status_anfrage()), (i * 60 + 0.1, status_antwort(start))]
    assert [d[0] for d in d_befunde(mitschnitt(*zeilen))] == ["D4"]


def test_ohne_zeiten_keine_d_regeln() -> None:
    text = "\n".join([status_anfrage(), bereit(), abrufen_antwort(weitere=True)])
    analyse = analysiere([("x.xml", text.encode("utf-8"))], SchemaVerzeichnis(Path("/nicht/da")))
    assert d_befunde(analyse) == []
    k = kommunikation(analyse.telegramme)
    assert [(z.art, z.anfragen, z.antworten, z.median) for z in k.zeilen] == [
        ("DatenAbrufen", 0, 1, None),  # Antwort ohne Anfrage zählt mit
        ("DatenBereit", 1, 0, None),
        ("Status", 1, 0, None),
    ]
    assert k.status[0].takt is None
