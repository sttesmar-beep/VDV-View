"""A4: doppelt protokollierte Telegramme (gleiche Zeit bis auf die letzte Stelle, Richtung, Inhalt)
werden nur einmal geprüft; Sammelhinweis A4."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from tests.test_dfi import antwort, lage
from vdv_view.analyse import Analyse, analysiere
from vdv_view.app import erstelle_app
from vdv_view.konfiguration import lade_konfiguration
from vdv_view.pruefung import HINWEIS
from vdv_view.schemas import SchemaVerzeichnis

# E3 (Ist ohne Prognose) entsteht je geprüfter Meldung einmal
E3 = antwort(lage(status="Ist", an=("10:00", None), ab=("10:00", None)))


def _maskiert(xml: str) -> str:
    return xml.replace('"', '""')


def csv(*zeilen: tuple[str, str, str]) -> Analyse:
    """(Zeit wie im Export, Richtung, XML) je Zeile, Dienst DFI."""
    text = "".join(
        f'{zeit},EXTERNAL_MSG,Sys "A" 50%,DFI,{richtung},{len(xml)},"{_maskiert(xml)}"\n'
        for zeit, richtung, xml in zeilen
    )
    return analysiere([("d;1.csv", text.encode("utf-8"))], SchemaVerzeichnis(Path("/nicht/da")))


def regeln(analyse: Analyse) -> list[tuple[str, str, int]]:
    return [(b.regel, b.schwere, b.telegramm) for b in analyse.befunde if b.regel in ("A4", "E3")]


ZEIT = "2026-01-15T08:00:00.938550966Z"


def test_doppel_nur_einmal_geprueft() -> None:
    analyse = csv((ZEIT, "INCOMING", E3), (ZEIT, "INCOMING", E3))
    assert len(analyse.telegramme) == 2  # beide bleiben sichtbar
    erstes, zweites = analyse.telegramme
    assert (erstes.doppel_von, zweites.doppel_von) == (0, 1)
    assert regeln(analyse) == [("A4", HINWEIS, 2), ("E3", "Warnung", 1)]
    a4 = next(b for b in analyse.befunde if b.regel == "A4")
    assert a4.text == (
        "1 Telegramm doppelt im Mitschnitt protokolliert (gleiche Empfangszeit bis auf die letzte "
        "Stelle, Richtung und Inhalt), z. B. #2 = #1 – geprüft wird nur das erste"
    )
    assert len(analyse.abfahrten[0].meldungen) == 1


def test_drei_gleiche_und_zwei_paare() -> None:
    andere = antwort(lage(fahrt="2#L1", status="Ist", an=("10:05", None), ab=("10:05", None)))
    zweite_zeit = "2026-01-15T08:00:01.000000001Z"
    analyse = csv(
        (ZEIT, "INCOMING", E3),
        (ZEIT, "INCOMING", E3),
        (ZEIT, "INCOMING", E3),
        (zweite_zeit, "INCOMING", andere),
        (zweite_zeit, "INCOMING", andere),
    )
    assert [t.doppel_von for t in analyse.telegramme] == [0, 1, 1, 0, 4]
    a4 = [b for b in analyse.befunde if b.regel == "A4"]
    assert len(a4) == 1 and a4[0].text.startswith("3 Telegramme doppelt")
    assert [r for r in regeln(analyse) if r[0] == "E3"] == [
        ("E3", "Warnung", 1),
        ("E3", "Warnung", 4),
    ]


def test_gegenproben_kein_doppel() -> None:
    # gleiche Mikrosekunde, aber andere Nanosekunde: zweimal empfangen, zweimal geprüft
    knapp = csv((ZEIT, "INCOMING", E3), ("2026-01-15T08:00:00.938550967Z", "INCOMING", E3))
    assert [t.doppel_von for t in knapp.telegramme] == [0, 0]
    assert [r[0] for r in regeln(knapp)] == ["E3", "E3"]
    richtung = csv((ZEIT, "INCOMING", E3), (ZEIT, "OUTGOING", E3))
    assert [t.doppel_von for t in richtung.telegramme] == [0, 0]
    inhalt = csv((ZEIT, "INCOMING", E3), (ZEIT, "INCOMING", E3.replace("10:00:00", "10:01:00")))
    assert [t.doppel_von for t in inhalt.telegramme] == [0, 0]


def test_reines_xml_ohne_zeit_nie_doppel() -> None:
    text = f"{E3}\n{E3}"
    analyse = analysiere([("x.xml", text.encode())], SchemaVerzeichnis(Path("/nicht/da")))
    assert [t.doppel_von for t in analyse.telegramme] == [0, 0]
    assert not [b for b in analyse.befunde if b.regel == "A4"]


def test_telegrammseite_nennt_original() -> None:
    client = TestClient(erstelle_app(lade_konfiguration()))
    zeile = f'{ZEIT},EXTERNAL_MSG,Sys,DFI,INCOMING,1,"{E3.replace(chr(34), 2 * chr(34))}"\n'
    ort = client.post(
        "/pruefen",
        files={"dateien": ("d.csv", (zeile * 2).encode(), "text/csv")},
        follow_redirects=False,
    ).headers["location"]
    seite = client.get(f"{ort}/telegramm/2").text
    assert "Doppel von" in seite and f'href="{ort}/telegramm/1"' in seite
