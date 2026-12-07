"""Stufe b: Regeln B1–B5 – jeweils Verstoß, Grenzfall und Gegenprobe."""

from __future__ import annotations

from vdv_view.einlesen import lies_eingabe, nummeriere
from vdv_view.pruefung import FEHLER, HINWEIS, WARNUNG, Befund, pruefe_fachregeln


def befunde(xml: str) -> list[Befund]:
    return pruefe_fachregeln(nummeriere([lies_eingabe("t.xml", xml.encode("utf-8"))]))


def fahrt_ref(inhalt: str) -> str:
    return f"<IstFahrt><LinienID>1</LinienID>\n<FahrtRef>{inhalt}</FahrtRef>\n</IstFahrt>"


ID = "<FahrtID><FahrtBezeichner>1</FahrtBezeichner><Betriebstag>2026-01-15</Betriebstag></FahrtID>"
START_ENDE = "<FahrtStartEnde><StartHaltID>1</StartHaltID></FahrtStartEnde>"


def test_b1_fahrtref_ohne_beides() -> None:
    ergebnis = befunde(fahrt_ref(""))
    assert [(b.regel, b.schwere, b.zeile) for b in ergebnis] == [("B1", FEHLER, 2)]


def test_b2_nur_eine_angabe() -> None:
    nur_id = befunde(fahrt_ref(ID))
    nur_start = befunde(fahrt_ref(START_ENDE))
    assert [(b.regel, b.schwere) for b in nur_id + nur_start] == [("B2", HINWEIS)] * 2
    assert "ohne FahrtStartEnde" in nur_id[0].text
    assert "ohne FahrtID" in nur_start[0].text
    assert befunde(fahrt_ref(ID + START_ENDE)) == []


def ist_halt(inhalt: str) -> str:
    return f"<IstFahrt>\n<IstHalt>\n<HaltID>1</HaltID>\n{inhalt}\n</IstHalt>\n</IstFahrt>"


def test_b3_unbekannt_mit_prognose() -> None:
    xml = ist_halt(
        "<IstAbfahrtPrognose>2026-01-15T10:00:00Z</IstAbfahrtPrognose>\n"
        "<IstAnkunftPrognose>2026-01-15T10:00:00Z</IstAnkunftPrognose>\n"
        "<IstAbfahrtPrognoseStatus>Unbekannt</IstAbfahrtPrognoseStatus>\n"
        "<IstAnkunftPrognoseStatus>Unbekannt</IstAnkunftPrognoseStatus>"
    )
    ergebnis = befunde(xml)
    assert [(b.regel, b.schwere, b.zeile) for b in ergebnis] == [
        ("B3", FEHLER, 4),
        ("B3", FEHLER, 5),
    ]
    assert "IstAbfahrtPrognose" in ergebnis[0].text


def test_b3_gegenproben() -> None:
    # Unbekannt ohne Prognose ist richtig; Prognose mit anderem Status auch
    assert befunde(ist_halt("<IstAbfahrtPrognoseStatus>Unbekannt</IstAbfahrtPrognoseStatus>")) == []
    xml = ist_halt(
        "<IstAbfahrtPrognose>2026-01-15T10:00:00Z</IstAbfahrtPrognose>"
        "<IstAbfahrtPrognoseStatus>Real</IstAbfahrtPrognoseStatus>"
    )
    assert befunde(xml) == []


def test_b4_zeit_ohne_zeitzone() -> None:
    xml = (
        '<DatenAbrufenAnfrage Sender="X" Zst="2026-01-15T10:00:00">\n'
        "<A>2026-01-15T10:00:00.123</A>\n<B>2026-01-15T10:00</B>\n"
        "<C>2026-01-15T10:00:00Z</C>\n<D>2026-01-15T10:00:00+01:00</D>\n"
        "<E>2026-01-15</E>\n<F>kein 2026-01-15T10:00:00 Datum</F>\n</DatenAbrufenAnfrage>"
    )
    ergebnis = befunde(xml)
    assert [(b.regel, b.schwere, b.zeile) for b in ergebnis] == [
        ("B4", HINWEIS, 1),
        ("B4", HINWEIS, 2),
        ("B4", HINWEIS, 3),
    ]
    assert "DatenAbrufenAnfrage@Zst" in ergebnis[0].text


def test_b5_notok() -> None:
    xml = (
        "<DatenBereitAntwort>\n"
        '<Bestaetigung Zst="2026-01-15T10:00:00Z" Ergebnis="notok" Fehlernummer="4">'
        "<Fehlertext> Ölstand &amp; 'x' </Fehlertext></Bestaetigung>\n</DatenBereitAntwort>"
    )
    ergebnis = befunde(xml)
    assert [(b.regel, b.schwere, b.zeile) for b in ergebnis] == [("B5", WARNUNG, 2)]
    assert ergebnis[0].text == "Bestaetigung mit Ergebnis=notok, Fehlernummer 4: Ölstand & 'x'"
    status = befunde(
        '<StatusAntwort><Status Zst="2026-01-15T10:00:00Z" Ergebnis="notok"/></StatusAntwort>'
    )
    assert [b.text for b in status] == ["Status mit Ergebnis=notok"]
    ok = '<X><Bestaetigung Zst="2026-01-15T10:00:00Z" Ergebnis="ok" Fehlernummer="0"/></X>'
    assert befunde(ok) == []


def test_mit_namensraum_und_kaputtem_telegramm() -> None:
    xml = f'<X xmlns="urn:vdv">{fahrt_ref("")}</X><kaputt>'
    ergebnis = befunde(xml)
    assert [b.regel for b in ergebnis] == ["B1"]
