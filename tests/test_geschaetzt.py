"""C12: Geschaetzt-/Real-Zeit liegt nach dem Empfang des Telegramms; Sammelhinweis zu C2."""

from __future__ import annotations

from pathlib import Path

from tests.test_fahrtregeln import TAG, halt, ist_fahrt, pruefe
from vdv_view.analyse import Analyse, analysiere
from vdv_view.pruefung import FEHLER, HINWEIS
from vdv_view.schemas import SchemaVerzeichnis

# Telegramme um 09:00 UTC = 10:00+01:00 empfangen (csv_zeile)


def c12(analyse: Analyse) -> list[tuple[str, str, int]]:
    return [(b.schwere, b.text, b.telegramm) for b in analyse.befunde if b.regel == "C12"]


def c2(analyse: Analyse) -> list[str]:
    return [b.schwere for b in analyse.befunde if b.regel == "C2"]


def test_c12_geschaetzt_in_der_zukunft_und_ursache_c2(tmp_path: Path) -> None:
    halte = (
        halt("A", "10:00", "10:00", "Real")
        + halt("B'x", "10:02", "10:30", "Geschaetzt")  # 30 min nach Empfang, Bus aber pünktlich
        + halt("C", "10:04", "10:01", "Real")  # C2: 10:30 → 10:01
    )
    analyse = pruefe(("09:00", ist_fahrt(halte=halte)), tmp_path=tmp_path)
    assert c2(analyse) == [FEHLER]
    assert c12(analyse) == [
        (
            FEHLER,
            "Geschaetzt-Zeit liegt nach dem Empfang des Telegramms: B'x Abfahrt 10:30:00+01:00 "
            "(Plan 10:02:00+01:00)",
            1,
        ),
        (
            HINWEIS,
            "1 von 1 C2-Fehlern betreffen einen Halt mit C12 (Geschaetzt- oder Real-Zeit nach dem "
            "Empfang) – vermutlich Folge davon, kein eigener Rücksprung der Prognose",
            1,
        ),
    ]


def test_c12_real_in_der_zukunft(tmp_path: Path) -> None:
    analyse = pruefe(
        ("09:00", ist_fahrt(halte=halt("A", "10:00", "10:05", "Real"))), tmp_path=tmp_path
    )
    assert [t for _, t, _ in c12(analyse)] == [
        "Real-Zeit liegt nach dem Empfang des Telegramms: A Abfahrt 10:05:00+01:00 "
        "(Plan 10:00:00+01:00)"
    ]


def test_c12_grenzen_und_gegenproben(tmp_path: Path) -> None:
    grenze = halt("A", "10:00", "10:02", "Geschaetzt")  # genau 2 min: Uhren-Toleranz
    prognose = halt("B", "10:05", "10:30", "Prognose")  # Zukunft ist für Prognosen normal
    unbekannt = halt("C", "10:06", "10:40", "Unbekannt")
    analyse = pruefe(("09:00", ist_fahrt(halte=grenze + prognose + unbekannt)), tmp_path=tmp_path)
    assert c12(analyse) == []
    knapp = pruefe(
        ("09:00", ist_fahrt(halte=halt("A", "10:00", "10:03", "Geschaetzt"))), tmp_path=tmp_path
    )
    assert [s for s, _, _ in c12(knapp)] == [FEHLER]


def test_c12_ohne_empfangszeit_nicht_pruefbar() -> None:
    xml = (
        f"<AUSNachricht>{ist_fahrt(halte=halt('A', '10:00', '23:00', 'Geschaetzt'))}</AUSNachricht>"
    )
    analyse = analysiere([("x.xml", xml.encode())], SchemaVerzeichnis(Path("/nicht/da")))
    assert c12(analyse) == []
    assert TAG in xml


def test_c12_je_fahrt_und_halt_nur_einmal(tmp_path: Path) -> None:
    def meldung(prognose: str) -> str:
        halte = halt("A", "10:00", "10:00", "Real") + halt("B", "10:02", prognose, "Geschaetzt")
        return ist_fahrt(halte=halte)

    analyse = pruefe(
        ("09:00", meldung("10:30")),
        ("09:01", meldung("10:31")),  # gleicher Halt, neue Zeit: nicht noch einmal
        ("09:02", ist_fahrt(fahrt="2#L1", halte=halt("B", "10:02", "10:30", "Geschaetzt"))),
        tmp_path=tmp_path,
    )
    assert [(t.split(": ", 1)[1], n) for _, t, n in c12(analyse)] == [
        ("B Abfahrt 10:30:00+01:00 (Plan 10:02:00+01:00)", 1),
        ("B Abfahrt 10:30:00+01:00 (Plan 10:02:00+01:00)", 3),
    ]


def halt_an_ab(halt_id: str, soll: str, an: str, ab: str, status: str = "Geschaetzt") -> str:
    z = f"{TAG}T{{}}:00+01:00"
    return (
        f"<IstHalt><HaltID>{halt_id}</HaltID><Ankunftszeit>{z.format(soll)}</Ankunftszeit>"
        f"<Abfahrtszeit>{z.format(soll)}</Abfahrtszeit>"
        f"<IstAnkunftPrognose>{z.format(an)}</IstAnkunftPrognose>"
        f"<IstAnkunftPrognoseStatus>{status}</IstAnkunftPrognoseStatus>"
        f"<IstAbfahrtPrognose>{z.format(ab)}</IstAbfahrtPrognose>"
        f"<IstAbfahrtPrognoseStatus>{status}</IstAbfahrtPrognoseStatus></IstHalt>"
    )


def test_c12_ursache_abfahrt_als_planzeit(tmp_path: Path) -> None:
    # Empfang 10:00; Ankunft 10:00 = Empfang, Abfahrt = Plan 10:05: Bus 5 min früher dran.
    analyse = pruefe(
        ("09:00", ist_fahrt(halte=halt_an_ab("Ä'%", "10:05", "10:00", "10:05"))),
        tmp_path=tmp_path,
    )
    assert [t for _, t, _ in c12(analyse)] == [
        "Geschaetzt-Zeit liegt nach dem Empfang des Telegramms: Ä'% Abfahrt 10:05:00+01:00 "
        "(Plan 10:05:00+01:00) – Abfahrt als Planzeit eingesetzt, Bus früher dran "
        "(vermutlich ohne Halt)"
    ]


def test_c12_ursache_gegenproben(tmp_path: Path) -> None:
    def text(halte: str) -> str:
        return c12(pruefe(("09:00", ist_fahrt(halte=halte)), tmp_path=tmp_path))[0][1]

    ohne = "Abfahrt als Planzeit"
    assert ohne not in text(halt_an_ab("A", "10:05", "10:00", "10:06"))  # Abfahrt ≠ Plan
    assert ohne not in text(halt_an_ab("A", "10:05", "10:04", "10:05"))  # Ankunft ≠ Empfang
    assert ohne not in text(halt_an_ab("A", "10:05", "10:00", "10:05", "Real"))  # nur Geschaetzt
