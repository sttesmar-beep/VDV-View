"""Echtzeit-Quote je Linie: Zählung unabhängig von Befunden, Sortierung, Gegenrechnung."""

from __future__ import annotations

from pathlib import Path

from tests.testdaten import erzeuge_event_liste
from vdv_view.analyse import LinienQuote, analysiere, linien_quoten
from vdv_view.fahrten import Fahrt
from vdv_view.perlenschnur import ECHTZEIT, baue_perlenschnur
from vdv_view.schemas import SchemaVerzeichnis


def fahrt(linie: str, real: int = 0, prognose: int = 0, soll: int = 0) -> Fahrt:
    f = Fahrt(schluessel=linie, linie=linie, richtung="", fahrt="", betriebstag="")
    f.echtzeit = {"real": real, "prognose": prognose, "soll": soll}
    return f


def test_befund_verdeckt_die_echtzeit_nicht(tmp_path: Path) -> None:
    analyse = analysiere([("liste.txt", erzeuge_event_liste())], SchemaVerzeichnis(tmp_path))
    zwei = next(f for f in analyse.fahrten if f.fahrt == "2#L3")
    letzter = baue_perlenschnur(zwei, analyse.telegramme).halte[-1]
    assert (letzter.zustand, letzter.echtzeit) == ("fehler", "prognose")  # C2 am letzten Halt
    assert zwei.echtzeit == {"real": 3, "prognose": 3, "soll": 0}
    assert (zwei.zustaende["prognose"], zwei.zustaende["fehler"]) == (2, 1)
    # Gegenrechnung: je Fahrt Echtzeit-Zählung = Halte der Perlenschnur
    for f in analyse.fahrten:
        halte = baue_perlenschnur(f, analyse.telegramme).halte
        assert list(f.echtzeit) == list(ECHTZEIT)
        assert sum(f.echtzeit.values()) == len(halte) == sum(f.zustaende.values())


def test_quoten_der_testdaten(tmp_path: Path) -> None:
    analyse = analysiere([("liste.txt", erzeuge_event_liste())], SchemaVerzeichnis(tmp_path))
    quoten = analyse.linien
    assert [q.linie for q in quoten] == ["L1", "L2", "L3"]
    assert sum(q.fahrten for q in quoten) == len(analyse.fahrten) == 6
    gesamt = analyse.gesamt_quote
    assert gesamt.halte == sum(sum(f.zustaende.values()) for f in analyse.fahrten)
    assert (gesamt.soll, gesamt.ohne_echtzeit, gesamt.quote) == (0, 0, 1.0)  # alle mit Prognose


def test_quote_sortierung_und_grenzfaelle() -> None:
    fahrten = [
        fahrt("10", soll=4),
        fahrt("2", real=1, prognose=1, soll=2),
        fahrt("X26", prognose=3),
        fahrt("2", soll=1),
        fahrt(""),  # ohne Linie und ohne Halte
        fahrt("2a", real=1),
    ]
    quoten = linien_quoten(fahrten)
    assert [q.linie for q in quoten] == ["2", "2a", "10", "X26", "–"]
    zwei = quoten[0]
    assert (zwei.fahrten, zwei.ohne_echtzeit, zwei.halte) == (2, 1, 5)
    assert zwei.quote == 2 / 5
    assert quoten[2].quote == 0.0 and quoten[2].ohne_echtzeit == 1
    leer = quoten[-1]
    assert (leer.halte, leer.quote, leer.ohne_echtzeit) == (0, 0.0, 1)
    assert LinienQuote("x", 0, 0, 0, 0, 0).quote == 0.0


def test_seite_zeigt_quote(tmp_path: Path) -> None:
    from fastapi.testclient import TestClient

    from vdv_view.app import erstelle_app
    from vdv_view.konfiguration import lade_konfiguration

    client = TestClient(erstelle_app(lade_konfiguration()))
    seite = client.post(
        "/pruefen", files=[("dateien", ("liste.txt", erzeuge_event_liste(), "text/plain"))]
    ).text
    assert 'id="linientabelle"' in seite
    assert seite.count('<td class="zahl quote"') == 3
    assert '100 %</span><span class="name">Halte mit Echtzeit' in seite
    assert 'data-echtzeit="1"' in seite and 'data-echtzeit="0"' not in seite
