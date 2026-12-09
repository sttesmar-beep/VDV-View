"""Perlenschnur: Haltreihenfolge, Meldungen je Halt, Befunde je Halt, Snapshot."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from tests.snapshot import pruefe_snapshot
from tests.test_fahrtregeln import csv_zeile, ist_fahrt
from tests.test_geschaetzt import halt_an_ab
from tests.testdaten import erzeuge_event_liste
from vdv_view.analyse import Analyse, analysiere
from vdv_view.app import erstelle_app
from vdv_view.konfiguration import lade_konfiguration
from vdv_view.perlenschnur import ZUSTAENDE, Halt, baue_perlenschnur, beschreibe
from vdv_view.schemas import SchemaVerzeichnis


def analyse_aus(tmp_path: Path, *xml: str) -> Analyse:
    daten = "\n".join(xml).encode("utf-8")
    return analysiere([("t.xml", daten)], SchemaVerzeichnis(tmp_path))


def meldung(*halte: tuple[str, str], komplett: bool = False, zst: str = "10:00:00") -> str:
    """Eine DatenAbrufenAntwort mit einer IstFahrt; Halte als (HaltID, Soll-Abfahrt hh:mm)."""
    teile = [
        f'<DatenAbrufenAntwort><Bestaetigung Zst="2026-01-15T{zst}Z" Ergebnis="ok" '
        'Fehlernummer="0"/><AUSNachricht AboID="1"><IstFahrt>',
        "<LinienID>7</LinienID><RichtungsID>H</RichtungsID>",
        "<FahrtRef><FahrtID><FahrtBezeichner>F1</FahrtBezeichner>",
        "<Betriebstag>2026-01-15</Betriebstag></FahrtID></FahrtRef>",
        f"<Komplettfahrt>{'true' if komplett else 'false'}</Komplettfahrt>",
    ]
    for halt_id, soll in halte:
        teile.append(
            f"<IstHalt><HaltID>{halt_id}</HaltID><HaltestellenName>Halt {halt_id}"
            f"</HaltestellenName><Abfahrtszeit>2026-01-15T{soll}:00Z</Abfahrtszeit></IstHalt>"
        )
    teile.append(
        "<RichtungsText>Ziel</RichtungsText></IstFahrt></AUSNachricht></DatenAbrufenAntwort>"
    )
    return "\n".join(teile)


def test_snapshot_standard(tmp_path: Path) -> None:
    analyse = analysiere([("liste.txt", erzeuge_event_liste())], SchemaVerzeichnis(tmp_path))
    text = "".join(
        beschreibe(baue_perlenschnur(f, analyse.telegramme)) + "\n" for f in analyse.fahrten
    )
    pruefe_snapshot("perlenschnur_standard.txt", text)


def test_gegenrechnung_mit_fahrtenliste(tmp_path: Path) -> None:
    analyse = analysiere([("liste.txt", erzeuge_event_liste())], SchemaVerzeichnis(tmp_path))
    for fahrt in analyse.fahrten:
        schnur = baue_perlenschnur(fahrt, analyse.telegramme)
        assert {h.halt_id for h in schnur.halte} == fahrt.halte
        halt_meldungen = sum(len(h.meldungen) for h in schnur.halte)
        ist_halte = sum(len(list(e.iter("IstHalt"))) for _, e in fahrt.ist_fahrten)
        assert halt_meldungen == ist_halte
        befunde = [b for h in schnur.halte for b in h.befunde] + schnur.fahrt_befunde
        assert sorted(befunde, key=repr) == sorted(fahrt.befunde, key=repr)


def test_befund_am_richtigen_halt(tmp_path: Path) -> None:
    analyse = analysiere([("liste.txt", erzeuge_event_liste())], SchemaVerzeichnis(tmp_path))
    fahrt = next(f for f in analyse.fahrten if f.fahrt == "3#L1")
    schnur = baue_perlenschnur(fahrt, analyse.telegramme)
    # B3 am 2. Halt der Erstmeldung
    assert [h.schwere for h in schnur.halte][:3] == ["", "Fehler", ""]
    assert schnur.halte[1].zustand == "fehler"
    assert [b.regel for b in schnur.halte[1].befunde] == ["B3"]
    # B2 (FahrtRef) gehört zur Fahrt, nicht zu einem Halt
    fahrt5 = next(f for f in analyse.fahrten if f.fahrt == "5#L3")
    schnur5 = baue_perlenschnur(fahrt5, analyse.telegramme)
    assert [b.regel for b in schnur5.fahrt_befunde] == ["B2"]


def test_folgemeldung_mit_ist_zeiten(tmp_path: Path) -> None:
    analyse = analysiere([("liste.txt", erzeuge_event_liste())], SchemaVerzeichnis(tmp_path))
    fahrt = next(f for f in analyse.fahrten if f.fahrt == "0#L1")
    schnur = baue_perlenschnur(fahrt, analyse.telegramme)
    zustaende = [h.zustand for h in schnur.halte]
    haelfte = len(schnur.halte) // 2
    assert zustaende == ["real"] * haelfte + ["prognose"] * (len(schnur.halte) - haelfte)
    assert all(len(h.meldungen) == 2 for h in schnur.halte)
    assert schnur.halte[0].name == "Hauptbahnhof"


def test_neue_halte_werden_einsortiert(tmp_path: Path) -> None:
    analyse = analyse_aus(
        tmp_path,
        meldung(("B", "10:05"), ("D", "10:15")),
        meldung(("C", "10:10"), ("D", "10:15"), ("E", "10:20"), zst="10:01:00"),
        meldung(("A", "10:00"), ("B", "10:05"), zst="10:02:00"),
    )
    schnur = baue_perlenschnur(analyse.fahrten[0], analyse.telegramme)
    assert [h.halt_id for h in schnur.halte] == ["A", "B", "C", "D", "E"]
    assert [len(h.meldungen) for h in schnur.halte] == [1, 2, 1, 2, 1]
    assert schnur.halte[0].zustand == "soll"
    assert schnur.richtungstext == "Ziel"


def test_ringlinie_gleiche_haltestelle_zweimal(tmp_path: Path) -> None:
    analyse = analyse_aus(
        tmp_path,
        meldung(("R", "10:00"), ("X", "10:10"), ("R", "10:50"), komplett=True),
        meldung(("X", "10:10"), ("R", "10:50"), zst="10:05:00"),
    )
    schnur = baue_perlenschnur(analyse.fahrten[0], analyse.telegramme)
    assert [h.halt_id for h in schnur.halte] == ["R", "X", "R"]
    assert [len(h.meldungen) for h in schnur.halte] == [1, 2, 2]


def test_abweichung_in_minuten(tmp_path: Path) -> None:
    xml = meldung(("A", "10:00")).replace(
        "</Abfahrtszeit>",
        "</Abfahrtszeit><IstAbfahrtPrognose>2026-01-15T10:03:40+00:00</IstAbfahrtPrognose>"
        "<IstAbfahrtPrognoseStatus>Real</IstAbfahrtPrognoseStatus>",
    )
    analyse = analyse_aus(tmp_path, xml)
    halt = baue_perlenschnur(analyse.fahrten[0], analyse.telegramme).halte[0]
    assert halt.abweichung_minuten == 4
    assert halt.zustand == "real"


def test_ohne_halte_und_ohne_zeitzone(tmp_path: Path) -> None:
    leer = meldung()
    ohne_zone = meldung(("A", "10:00")).replace(":00Z</Abfahrtszeit>", ":00</Abfahrtszeit>")
    analyse = analyse_aus(tmp_path, leer, ohne_zone)
    schnur = baue_perlenschnur(analyse.fahrten[0], analyse.telegramme)
    assert len(schnur.halte) == 1
    soll = schnur.halte[0].soll_ab
    assert soll is not None and soll.utcoffset() is not None  # ohne Zone gilt UTC
    assert [b.regel for b in schnur.halte[0].befunde] == ["B4"]


def test_teilmeldungen_mit_luecken(tmp_path: Path) -> None:
    # Echte Mitschnitte: Teilmeldungen nennen einzelne Halte mit Lücken dazwischen.
    analyse = analyse_aus(
        tmp_path,
        meldung(("A", "10:00"), ("D", "10:15")),
        meldung(("B", "10:05"), ("C", "10:10"), zst="10:01:00"),
        meldung(("E", "10:20"), zst="10:02:00"),
    )
    schnur = baue_perlenschnur(analyse.fahrten[0], analyse.telegramme)
    assert [h.halt_id for h in schnur.halte] == ["A", "B", "C", "D", "E"]


def test_halte_ohne_sollzeit_bleiben_hinter_vorgaenger(tmp_path: Path) -> None:
    ohne = meldung(("A", "10:00"), ("X", "10:02"), ("B", "10:05"))
    ohne = ohne.replace("<Abfahrtszeit>2026-01-15T10:02:00Z</Abfahrtszeit>", "")
    analyse = analyse_aus(tmp_path, ohne, meldung(("C", "10:01"), zst="10:01:00"))
    schnur = baue_perlenschnur(analyse.fahrten[0], analyse.telegramme)
    assert [h.halt_id for h in schnur.halte] == ["A", "X", "C", "B"]  # X direkt hinter A


def test_zaehler_der_fahrtenliste_passen_zur_perlenschnur(tmp_path: Path) -> None:
    analyse = analysiere([("liste.txt", erzeuge_event_liste())], SchemaVerzeichnis(tmp_path))
    gesamt = dict.fromkeys(ZUSTAENDE, 0)
    for fahrt in analyse.fahrten:
        halte = baue_perlenschnur(fahrt, analyse.telegramme).halte
        assert list(fahrt.zustaende) == list(ZUSTAENDE)
        assert sum(fahrt.zustaende.values()) == len(halte)
        for zustand in ZUSTAENDE:
            assert fahrt.zustaende[zustand] == sum(h.zustand == zustand for h in halte)
            gesamt[zustand] += fahrt.zustaende[zustand]
    # Folgemeldungen der Fahrten 0, 2, 4: erste Hälfte erreicht; Fehler: B3 (Fahrt 3), C2 (Fahrt 2)
    assert gesamt == {"real": 7, "prognose": 24, "soll": 0, "hinweis": 0, "warnung": 0, "fehler": 2}


def _planzeit(an: str, ab: str, status: str = "Geschaetzt") -> str:
    """CSV-Zeile, empfangen 10:00 Ortszeit; Halt A mit Soll 10:05 und den Ist-Zeiten an/ab."""
    return csv_zeile("09:00", ist_fahrt(halte=halt_an_ab("A", "10:05", an, ab, status)))


def _halt_aus(tmp_path: Path, zeile: str) -> Halt:
    analyse = analysiere([("m.csv", zeile.encode())], SchemaVerzeichnis(tmp_path))
    return baue_perlenschnur(analyse.fahrten[0], analyse.telegramme).halte[0]


def test_abfahrt_nur_planzeit_abweichung_aus_ankunft(tmp_path: Path) -> None:
    # Empfang 10:00 = Ankunft, Abfahrt = Plan 10:05: Bus 5 min früher dran, nicht +0 min.
    halt = _halt_aus(tmp_path, _planzeit("10:00", "10:05"))
    assert halt.letzte.abfahrt_ist_plan
    assert halt.abweichung_minuten == -5


def test_abfahrt_nur_planzeit_gegenproben(tmp_path: Path) -> None:
    def ergebnis(an: str, ab: str, status: str = "Geschaetzt") -> tuple[bool, int | None]:
        h = _halt_aus(tmp_path, _planzeit(an, ab, status))
        return h.letzte.abfahrt_ist_plan, h.abweichung_minuten

    assert ergebnis("10:00", "10:06") == (False, 1)  # Abfahrt ≠ Plan: aus der Abfahrt
    assert ergebnis("10:02", "10:05") == (False, 0)  # Ankunft ≠ Empfang (2 min)
    assert ergebnis("10:00", "10:05", "Real") == (False, 0)  # gemessen: nicht verdächtig
    assert ergebnis("10:01", "10:05") == (True, -4)  # 60 s nach Empfang: noch „gleich“
    assert ergebnis("10:05", "10:05") == (False, 0)  # Ankunft = Abfahrt: pünktlich


def test_abfahrt_nur_planzeit_auf_der_fahrtseite() -> None:
    client = TestClient(erstelle_app(lade_konfiguration()))
    zeile = _planzeit("10:00", "10:05").encode()
    antwort = client.post("/pruefen", files=[("dateien", ("m.csv", zeile, "text/csv"))])
    seite = client.get(f"{antwort.url.path}/fahrt/1").text
    assert '<span class="plan" title="Abfahrt ist nur die Planzeit' in seite
    assert "(Plan)</span>" in seite
    assert "-5 min" in seite
    assert "vermutlich ohne Halt" in seite
