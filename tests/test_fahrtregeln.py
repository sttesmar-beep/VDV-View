"""Regeln C4–C9 über alle Meldungen einer Fahrt – Verstoß, Grenzfall, Gegenprobe."""

from __future__ import annotations

import time
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import pytest

from vdv_view.analyse import Analyse, analysiere
from vdv_view.fahrtregeln import C8_NACHLAUF, C8_STILLE, C15_SPIELRAUM
from vdv_view.pruefung import FEHLER, HINWEIS, WARNUNG, Befund
from vdv_view.schemas import SchemaVerzeichnis

TAG = "2026-01-15"


def ist_fahrt(
    fahrt: str = "1#L1",
    linie: str = "L1",
    start: tuple[str, str, str, str] | None = ("A", "10:00", "C", "10:20"),
    komplett: bool = False,
    extra: str = "",
    halte: str = "",
) -> str:
    start_ende = ""
    if start is not None:
        s, sz, e, ez = start
        start_ende = (
            f"<FahrtStartEnde><StartHaltID>{s}</StartHaltID>"
            f"<Startzeit>{TAG}T{sz}:00+01:00</Startzeit><EndHaltID>{e}</EndHaltID>"
            f"<Endzeit>{TAG}T{ez}:00+01:00</Endzeit></FahrtStartEnde>"
        )
    return (
        f"<IstFahrt><LinienID>{linie}</LinienID><FahrtRef><FahrtID>"
        f"<FahrtBezeichner>{fahrt}</FahrtBezeichner><Betriebstag>{TAG}</Betriebstag></FahrtID>"
        f"{start_ende}</FahrtRef><Komplettfahrt>{'true' if komplett else 'false'}</Komplettfahrt>"
        f"{extra}{halte}</IstFahrt>"
    )


def halt(halt_id: str, ab: str, prognose: str = "", status: str = "") -> str:
    zeilen = f"<IstHalt><HaltID>{halt_id}</HaltID><Abfahrtszeit>{TAG}T{ab}:00+01:00</Abfahrtszeit>"
    if prognose:
        zeilen += f"<IstAbfahrtPrognose>{TAG}T{prognose}:00+01:00</IstAbfahrtPrognose>"
    if status:
        zeilen += f"<IstAbfahrtPrognoseStatus>{status}</IstAbfahrtPrognoseStatus>"
    return zeilen + "</IstHalt>"


def csv_zeile(uhrzeit: str, xml: str) -> str:
    """Eine Zeile des CSV-Exports; Uhrzeit in UTC (Ortszeit − 1 h)."""
    inhalt = f"<AUSNachricht>{xml}</AUSNachricht>".replace('"', '""')
    return f'{TAG}T{uhrzeit}:00.0Z,DATA,System,AUS,IN,{len(inhalt)},"{inhalt}"\n'


def pruefe(*zeilen: tuple[str, str], tmp_path: Path) -> Analyse:
    daten = "".join(csv_zeile(zeit, xml) for zeit, xml in zeilen).encode("utf-8")
    return analysiere([("m.csv", daten)], SchemaVerzeichnis(tmp_path))


def c_befunde(analyse: Analyse) -> list[Befund]:
    regeln = {"C4", "C5", "C6", "C7", "C8", "C9"}
    return [b for b in analyse.befunde if b.regel in regeln]


def kurz(analyse: Analyse) -> list[tuple[str, str]]:
    return [(b.regel, b.schwere) for b in c_befunde(analyse)]


def test_c4_start_ende_aendert_sich(tmp_path: Path) -> None:
    analyse = pruefe(
        ("09:00", ist_fahrt()),
        ("09:01", ist_fahrt()),  # gleich: nichts
        ("09:02", ist_fahrt(start=("A", "10:05", "C", "10:20"))),
        ("09:03", ist_fahrt(start=("A", "10:05", "C", "10:20"))),  # bleibt geändert: nicht doppelt
        ("09:04", ist_fahrt(start=None)),  # ohne FahrtStartEnde: nicht vergleichbar
        tmp_path=tmp_path,
    )
    assert kurz(analyse) == [("C4", FEHLER)]
    befund = c_befunde(analyse)[0]
    assert befund.text == (
        "FahrtStartEnde geändert: Startzeit 2026-01-15T10:00:00+01:00 → 2026-01-15T10:05:00+01:00"
    )
    assert befund.telegramm == 3
    # Befund landet bei der Fahrt (Zeile innerhalb der IstFahrt)
    assert [b for b in analyse.fahrten[0].befunde if b.regel == "C4"] == [befund]


def test_c5_ausfall_nur_per_komplettfahrt_zuruecknehmen(tmp_path: Path) -> None:
    aus = "<FaelltAus>true</FaelltAus>"
    zurueck = "<FaelltAus>false</FaelltAus>"
    analyse = pruefe(
        ("09:00", ist_fahrt(extra=aus)),
        ("09:01", ist_fahrt(extra=zurueck)),  # Teilmeldung nimmt zurück: Warnung
        ("09:02", ist_fahrt(extra=aus)),
        ("09:03", ist_fahrt()),  # fehlt: keine Rücknahme
        ("09:04", ist_fahrt(extra=zurueck, komplett=True)),  # Komplettfahrt: erlaubt
        tmp_path=tmp_path,
    )
    assert kurz(analyse) == [("C5", WARNUNG)]
    assert c_befunde(analyse)[0].telegramm == 2


def test_c6_zusatzfahrt_bleibt_gleich(tmp_path: Path) -> None:
    analyse = pruefe(
        ("09:00", ist_fahrt(extra="<Zusatzfahrt>false</Zusatzfahrt>")),
        ("09:01", ist_fahrt()),  # fehlt: keine Änderung
        ("09:02", ist_fahrt(extra="<Zusatzfahrt>true</Zusatzfahrt>")),
        tmp_path=tmp_path,
    )
    assert kurz(analyse) == [("C6", WARNUNG)]
    assert c_befunde(analyse)[0].text == "Zusatzfahrt nach der Erstmeldung geändert: false → true"


def test_c7_real_zeit_aendert_sich_nicht(tmp_path: Path) -> None:
    halte_real = halt("A", "10:00", "10:02", "Real") + halt("B", "10:10", "10:12", "Prognose")
    analyse = pruefe(
        ("09:00", ist_fahrt(halte=halte_real)),
        ("09:01", ist_fahrt(halte=halt("A", "10:00", "10:02", "Real"))),  # gleich: nichts
        ("09:02", ist_fahrt(halte=halt("A", "10:00", "10:03", "Real"))),  # geändert: Warnung
        ("09:03", ist_fahrt(halte=halt("A", "10:00", "10:04", "Real"), komplett=True)),  # Hinweis
        ("09:04", ist_fahrt(halte=halt("B", "10:10", "10:15", "Prognose"))),  # nie Real: nichts
        tmp_path=tmp_path,
    )
    assert kurz(analyse) == [("C7", WARNUNG), ("C7", HINWEIS)]
    assert c_befunde(analyse)[0].text == (
        "Ist-Zeit (Real) nachträglich geändert: Abfahrt A 10:02:00+01:00 → 10:03:00+01:00"
    )
    # am Halt in der Perlenschnur
    assert {b.telegramm for b in analyse.fahrten[0].befunde} == {3, 4}


@pytest.fixture
def ortszeit_berlin(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """C8 zeigt Ortszeit; der Test läuft unabhängig von der Zone des Rechners."""
    if not hasattr(time, "tzset"):
        pytest.skip("Zeitzone lässt sich auf diesem System nicht umstellen")
    monkeypatch.setenv("TZ", "Europe/Berlin")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


@pytest.mark.usefixtures("ortszeit_berlin")
def test_c8_fahrt_verstummt(tmp_path: Path) -> None:
    halte = halt("A", "10:00", "10:00") + halt("C", "10:30", "10:30")
    # UTC: 08:50 = 09:50 Ortszeit; Ende 10:30; Mitschnitt bis 10:45 (= Ende + 15 min)
    analyse = pruefe(
        ("08:50", ist_fahrt(halte=halte)),
        ("09:45", ist_fahrt(fahrt="9#L9", linie="L9", start=None)),
        tmp_path=tmp_path,
    )
    assert C8_STILLE.total_seconds() == 600 and C8_NACHLAUF.total_seconds() == 900
    assert kurz(analyse) == [("C8", HINWEIS)]
    assert c_befunde(analyse)[0].text == (
        "Fahrt verstummt 40 min vor dem geplanten Ende (C 10:30:00); letzte Meldung "
        "09:50:00, Mitschnitt läuft bis 10:45:00 (Ortszeit)"
    )


def test_c8_grenzfaelle(tmp_path: Path) -> None:
    halte = halt("A", "10:00", "10:00") + halt("C", "10:30", "10:30")
    andere = ist_fahrt(fahrt="9#L9", linie="L9", start=None)
    # Mitschnitt endet nur 14 min nach dem geplanten Ende: Aufzeichnung zu kurz
    zu_kurz = pruefe(("08:50", ist_fahrt(halte=halte)), ("09:44", andere), tmp_path=tmp_path)
    assert kurz(zu_kurz) == []
    # letzte Meldung 9 min vor dem Ende: normal (ITCS meldet nur Änderungen)
    knapp = pruefe(("09:21", ist_fahrt(halte=halte)), ("09:50", andere), tmp_path=tmp_path)
    assert kurz(knapp) == []
    # genau 10 min: Hinweis
    grenze = pruefe(("09:20", ist_fahrt(halte=halte)), ("09:50", andere), tmp_path=tmp_path)
    assert kurz(grenze) == [("C8", HINWEIS)]


def test_c9_zwei_fahrten_mit_gleichem_start(tmp_path: Path) -> None:
    analyse = pruefe(
        ("09:00", ist_fahrt(fahrt="402#50S", linie="50S")),
        ("09:01", ist_fahrt(fahrt="403#50S", linie="50S")),
        ("09:02", ist_fahrt(fahrt="404#51", linie="51")),  # andere Linie: nichts
        ("09:03", ist_fahrt(fahrt="405#50S", linie="50S", start=("A", "10:01", "C", "10:20"))),
        tmp_path=tmp_path,
    )
    assert kurz(analyse) == [("C9", WARNUNG), ("C9", WARNUNG)]
    texte = sorted(b.text for b in c_befunde(analyse))
    assert texte[0].startswith(
        "Gleicher Start und gleiches Ende wie Fahrt 402#50S: Linie 50S ab A um 2026-01-15T10:00:00"
        "+01:00 bis C um 2026-01-15T10:20"
    )
    assert texte[1].startswith("Gleicher Start und gleiches Ende wie Fahrt 403#50S")


def test_ohne_zeiten_und_ohne_fahrten(tmp_path: Path) -> None:
    # Reines XML ohne Empfangszeiten: C8 nicht prüfbar, Rest läuft
    zweite = ist_fahrt(start=("B", "10:00", "C", "10:20"))
    xml = f"<AUSNachricht>{ist_fahrt()}</AUSNachricht><AUSNachricht>{zweite}</AUSNachricht>"
    analyse = analysiere([("x.xml", xml.encode())], SchemaVerzeichnis(tmp_path))
    assert kurz(analyse) == [("C4", FEHLER)]
    leer = analysiere([("s.xml", b"<StatusAnfrage/>")], SchemaVerzeichnis(tmp_path))
    assert c_befunde(leer) == []


def _c11(analyse: Analyse) -> list[tuple[str, str, int]]:
    return [(b.schwere, b.text, b.telegramm) for b in analyse.befunde if b.regel == "C11"]


def test_c11_halt_vorbei_aber_nie_real(tmp_path: Path) -> None:
    durchfahrt = halt("D", "10:03", "10:04", "Prognose").replace(
        "</IstHalt>", "<Durchfahrt>true</Durchfahrt></IstHalt>"
    )
    unbekannt = "<IstHalt><HaltID>U</HaltID><Abfahrtszeit>2026-01-15T10:04:00+01:00</Abfahrtszeit>"
    unbekannt += "<IstAbfahrtPrognoseStatus>Unbekannt</IstAbfahrtPrognoseStatus></IstHalt>"
    analyse = pruefe(
        (
            "09:00",
            ist_fahrt(
                halte=halt("A", "10:00", "10:01", "Prognose")  # bleibt Prognose: Hinweis
                + halt("G", "10:02", "10:03", "Geschaetzt")  # ohne Stopp vorbei: in Ordnung
                + durchfahrt  # Durchfahrt: in Ordnung
                + unbekannt  # zuletzt Unbekannt: Hinweis
                + halt("B", "10:05", "10:06", "Real")
                + halt(
                    "C", "10:10", "10:12", "Prognose"
                )  # nach dem letzten Real: noch nicht vorbei
            ),
        ),
        tmp_path=tmp_path,
    )
    assert _c11(analyse) == [
        (
            HINWEIS,
            "Halt A ist vorbei (später Halt B Real), wurde aber nie als Real oder Geschaetzt "
            "gemeldet – zuletzt Prognose",
            1,
        ),
        (
            HINWEIS,
            "Halt U ist vorbei (später Halt B Real), wurde aber nie als Real oder Geschaetzt "
            "gemeldet – zuletzt Unbekannt",
            1,
        ),
    ]
    assert len([b for b in analyse.fahrten[0].befunde if b.regel == "C11"]) == 2  # am Halt


def test_c11_gegenprobe_frueher_real_und_ohne_real(tmp_path: Path) -> None:
    analyse = pruefe(
        ("09:00", ist_fahrt(halte=halt("A", "10:00", "10:01", "Real"))),
        ("09:01", ist_fahrt(halte=halt("B", "10:05", "10:06", "Real"))),  # A war schon Real
        ("09:02", ist_fahrt(fahrt="2#L1", halte=halt("X", "10:00", "10:01", "Prognose"))),
        tmp_path=tmp_path,
    )
    assert _c11(analyse) == []


def test_c9_je_linie_eine_gruppe(tmp_path: Path) -> None:
    analyse = pruefe(
        ("09:00", ist_fahrt(fahrt="402#50S", linie="50S")),
        ("09:01", ist_fahrt(fahrt="403#50S", linie="50S")),
        ("09:02", ist_fahrt(fahrt="404#50S", linie="50S", start=("A", "11:00", "C", "11:20"))),
        ("09:03", ist_fahrt(fahrt="405#50S", linie="50S", start=("A", "11:00", "C", "11:20"))),
        ("09:04", ist_fahrt(fahrt="9#L9", linie="L9", start=("B", "12:00", "C", "12:20"))),
        tmp_path=tmp_path,
    )
    c9 = [g for g in analyse.gruppen if g.regel == "C9"]
    assert [(g.text, g.anzahl) for g in c9] == [
        (
            "Linie 50S: gleicher Start und gleiches Ende wie eine andere Fahrt – zwei Ist-Fahrten "
            "für eine Soll-Fahrt (oder Verstärker)?",
            4,
        )
    ]
    # die Einzelbefunde behalten ihren Text mit der Fahrt
    assert sorted(b.text.split(":")[0] for b in c9[0].befunde) == [
        "Gleicher Start und gleiches Ende wie Fahrt 402#50S",
        "Gleicher Start und gleiches Ende wie Fahrt 403#50S",
        "Gleicher Start und gleiches Ende wie Fahrt 404#50S",
        "Gleicher Start und gleiches Ende wie Fahrt 405#50S",
    ]


def test_c9_nur_bei_gleichem_ende(tmp_path: Path) -> None:
    analyse = pruefe(
        ("09:00", ist_fahrt(fahrt="1#7", linie="7", start=("A", "10:00", "C", "10:20"))),
        # gleicher Start, anderes Ende (Halt bzw. Zeit): Linienvariante, kein C9
        ("09:01", ist_fahrt(fahrt="2#7", linie="7", start=("A", "10:00", "D", "10:20"))),
        ("09:02", ist_fahrt(fahrt="3#7", linie="7", start=("A", "10:00", "C", "10:25"))),
        tmp_path=tmp_path,
    )
    assert kurz(analyse) == []
    # Gegenprobe: gleiches Ende – C9 für beide
    doppelt = pruefe(
        ("09:00", ist_fahrt(fahrt="1#7", linie="7", start=("A", "10:00", "C", "10:20"))),
        ("09:01", ist_fahrt(fahrt="4#7", linie="7", start=("A", "10:00", "C", "10:20"))),
        tmp_path=tmp_path,
    )
    assert kurz(doppelt) == [("C9", WARNUNG), ("C9", WARNUNG)]
    assert "bis C um 2026-01-15T10:20" in c_befunde(doppelt)[0].text


def halt_an_ab(
    halt_id: str, soll: str, an: str, ab: str, status: str = "Geschaetzt", name: str = ""
) -> str:
    """Ein IstHalt mit Ankunft und Abfahrt (Soll gleich für beide) und Ist-Zeiten."""
    z = f"{TAG}T{{}}:00+01:00"
    return (
        f"<IstHalt><HaltID>{halt_id}</HaltID>"
        + (f"<HaltestellenName>{name}</HaltestellenName>" if name else "")
        + f"<Ankunftszeit>{z.format(soll)}</Ankunftszeit>"
        f"<Abfahrtszeit>{z.format(soll)}</Abfahrtszeit>"
        f"<IstAnkunftPrognose>{z.format(an)}</IstAnkunftPrognose>"
        f"<IstAnkunftPrognoseStatus>{status}</IstAnkunftPrognoseStatus>"
        f"<IstAbfahrtPrognose>{z.format(ab)}</IstAbfahrtPrognose>"
        f"<IstAbfahrtPrognoseStatus>{status}</IstAbfahrtPrognoseStatus></IstHalt>"
    )


def _c15(analyse: Analyse) -> list[Befund]:
    return [b for b in analyse.befunde if b.regel == "C15"]


@pytest.mark.usefixtures("ortszeit_berlin")
def test_c15_bus_vor_gemeldeter_abfahrt_weg(tmp_path: Path) -> None:
    # A: Abfahrt als Planzeit 10:06 gemeldet, Ankunft in B schon 10:04 (Plan 10:08) – 2 min Lücke.
    # C: Abfahrt B 10:08 (Plan), Ankunft C 10:05 (Plan 10:12) – 3 min Lücke, die größte.
    analyse = pruefe(
        ("09:04", ist_fahrt(halte=halt_an_ab("A", "10:06", "10:03", "10:06"))),
        ("09:05", ist_fahrt(halte=halt_an_ab("B", "10:08", "10:04", "10:08", name="Ä'\"%"))),
        ("09:06", ist_fahrt(halte=halt_an_ab("C", "10:12", "10:05", "10:12"))),
        tmp_path=tmp_path,
    )
    befunde = _c15(analyse)
    assert [(b.regel, b.schwere) for b in befunde] == [("C15", WARNUNG)]  # je Fahrt einer
    assert befunde[0].text == (
        "Bus 7:00 min vor Plan an C (10:05:00), Abfahrt Ä'\"% als 10:08:00 (Planzeit) gemeldet – "
        "Fahrgäste nach Plan verpassen den Bus; an 2 Halten"
    )


@pytest.mark.usefixtures("ortszeit_berlin")
def test_c15_grenzen_und_gegenproben(tmp_path: Path) -> None:
    def lauf(an_b: str, status: str = "Geschaetzt") -> list[Befund]:
        return _c15(
            pruefe(
                ("09:04", ist_fahrt(halte=halt_an_ab("A", "10:06", "10:06", "10:06", status))),
                ("09:05", ist_fahrt(halte=halt_an_ab("B", "10:08", an_b, an_b, status))),
                tmp_path=tmp_path,
            )
        )

    assert lauf("10:06") == []  # gleich: in Ordnung
    assert len(lauf("10:05")) == 1  # 60 s: über dem Spielraum von C15_SPIELRAUM
    assert len(lauf("10:05", "Real")) == 1  # Real zählt ebenso
    assert lauf("10:05", "Prognose") == []  # nur erreichte Halte (Real/Geschaetzt)


def test_c15_spielraum() -> None:
    assert timedelta(seconds=30) == C15_SPIELRAUM
