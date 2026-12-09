"""C10: Abgleich der Ist-Fahrten mit REF-AUS (SollFahrt) – Verstoß, Grenzfall, Gegenprobe."""

from __future__ import annotations

from pathlib import Path

from tests.test_fahrtregeln import TAG, csv_zeile, halt, ist_fahrt
from vdv_view.analyse import Analyse, analysiere
from vdv_view.pruefung import HINWEIS, WARNUNG
from vdv_view.schemas import SchemaVerzeichnis
from vdv_view.sollfahrten import sammle_sollfahrten

NAME = "Groß-Gerau \"Süd\" 50% & Co; 'x'"


def soll_halt(halt_id: str, ab: str, steig: str = "") -> str:
    teile = f"<SollHalt><HaltID>{halt_id}</HaltID><HaltestellenName>{NAME.replace('&', '&amp;')}"
    teile += f"</HaltestellenName><Abfahrtszeit>{TAG}T{ab}:00+01:00</Abfahrtszeit>"
    if steig:
        teile += f"<AbfahrtssteigText>{steig}</AbfahrtssteigText>"
    return teile + "</SollHalt>"


def soll_fahrt(fahrt: str = "1#L1", halte: str = "", tag: str = TAG) -> str:
    return (
        f"<SollFahrt><FahrtID><FahrtBezeichner>{fahrt}</FahrtBezeichner><Betriebstag>{tag}"
        f"</Betriebstag></FahrtID>{halte}</SollFahrt>"
    )


def ref(*fahrten: str, linie: str = "L1") -> str:
    """REF-AUS-Antwort (Inhalt einer AUSNachricht) mit einem Linienfahrplan."""
    return (
        f"<Linienfahrplan><LinienID>{linie}</LinienID><RichtungsID>1</RichtungsID>"
        f"<FahrplanVersionID>V1</FahrplanVersionID>{''.join(fahrten)}</Linienfahrplan>"
    )


STANDARD = soll_halt("A", "10:00", "1") + soll_halt("B", "10:05") + soll_halt("C", "10:10")
IST = halt("A", "10:00", "10:01", "Prognose") + halt("B", "10:05") + halt("C", "10:10")


def pruefe(*zeilen: tuple[str, str], tmp_path: Path) -> Analyse:
    daten = "".join(csv_zeile(zeit, xml) for zeit, xml in zeilen).encode("utf-8")
    return analysiere([("m.csv", daten)], SchemaVerzeichnis(tmp_path))


def c10(analyse: Analyse) -> list[tuple[str, str]]:
    return [(b.schwere, b.text) for b in analyse.befunde if b.regel == "C10"]


def test_sollfahrten_lesen(tmp_path: Path) -> None:
    analyse = pruefe(("02:00", ref(soll_fahrt(halte=STANDARD))), tmp_path=tmp_path)
    (soll,) = sammle_sollfahrten(analyse.telegramme).values()
    assert (soll.fahrt, soll.betriebstag, soll.linie) == ("1#L1", TAG, "L1")
    assert [(h.halt_id, h.name, h.steig) for h in soll.halte][:1] == [("A", NAME, "1")]
    assert soll.start is not None and soll.start.isoformat() == f"{TAG}T10:00:00+01:00"


def test_gegenprobe_alles_passt(tmp_path: Path) -> None:
    analyse = pruefe(
        ("02:00", ref(soll_fahrt(halte=STANDARD))),
        ("08:55", ist_fahrt(halte=IST)),
        ("09:30", ist_fahrt(halte=IST)),
        tmp_path=tmp_path,
    )
    assert c10(analyse) == []


def test_ist_ohne_soll_und_soll_ohne_ist(tmp_path: Path) -> None:
    analyse = pruefe(
        ("02:00", ref(soll_fahrt(halte=STANDARD), soll_fahrt("9#L1", halte=STANDARD))),
        ("08:55", ist_fahrt(fahrt="7#L1", halte=IST)),
        ("08:56", ist_fahrt(fahrt="8#L1", halte=IST, extra="<Zusatzfahrt>true</Zusatzfahrt>")),
        ("09:30", ist_fahrt(fahrt="7#L1", halte=IST)),
        tmp_path=tmp_path,
    )
    assert c10(analyse) == [
        (WARNUNG, "Ist-Fahrt 7#L1 (2026-01-15) fehlt in REF-AUS – keine Soll-Fahrt dazu"),
        (
            WARNUNG,
            "Soll-Fahrt 1#L1 (2026-01-15, Linie L1, ab 10:00) wurde nie als Ist-Fahrt gemeldet",
        ),
        (
            WARNUNG,
            "Soll-Fahrt 9#L1 (2026-01-15, Linie L1, ab 10:00) wurde nie als Ist-Fahrt gemeldet",
        ),
    ]


def test_soll_ohne_ist_nur_wenn_beurteilbar(tmp_path: Path) -> None:
    spaet = soll_halt("A", "10:00") + soll_halt("C", "10:50")
    analyse = pruefe(
        ("02:00", ref(soll_fahrt("1#L1", halte=STANDARD), soll_fahrt("2#L1", halte=spaet))),
        ("08:55", ist_fahrt(halte=IST)),
        ("09:08", ist_fahrt(halte=IST)),  # Mitschnitt endet 10:08 Ortszeit: 2#L1 erst kurz
        tmp_path=tmp_path,  # nach Start – Grenze 10 min, also noch kein Befund
    )
    assert c10(analyse) == []


def test_ohne_ref_fuer_den_betriebstag_nur_hinweis(tmp_path: Path) -> None:
    analyse = pruefe(
        ("02:00", ref(soll_fahrt(halte=STANDARD, tag="2026-01-16"))),
        ("08:55", ist_fahrt(halte=IST)),
        ("08:56", ist_fahrt(fahrt="2#L1", halte=IST)),
        tmp_path=tmp_path,
    )
    assert c10(analyse) == [
        (
            HINWEIS,
            "2 Ist-Fahrten vom Betriebstag 2026-01-15 ohne REF-AUS-Daten (REF-AUS liegt nur für "
            "2026-01-16 vor) – nicht abgleichbar",
        )
    ]


def test_halte_und_sollzeiten(tmp_path: Path) -> None:
    ist = halt("A", "10:00") + halt("X", "10:03") + halt("B", "10:07")  # C fehlt, X extra, B später
    analyse = pruefe(
        ("02:00", ref(soll_fahrt(halte=STANDARD))),
        ("08:55", ist_fahrt(halte=ist)),
        ("08:56", ist_fahrt(halte=ist)),  # Abweichungen nur einmal je Fahrt
        tmp_path=tmp_path,
    )
    assert c10(analyse) == [
        (WARNUNG, "Halt X nicht in der Soll-Fahrt (REF-AUS) – Fahrt 1#L1"),
        (
            WARNUNG,
            "Sollzeit weicht von REF-AUS ab: B Abfahrt 10:07:00+01:00, REF-AUS 10:05:00+01:00 – "
            "Fahrt 1#L1",
        ),
        (HINWEIS, f"Halt C ({NAME}) aus REF-AUS nie gemeldet – Fahrt 1#L1"),
    ]


def test_ohne_ref_aus_kein_befund(tmp_path: Path) -> None:
    analyse = pruefe(("08:55", ist_fahrt(halte=IST)), tmp_path=tmp_path)
    assert c10(analyse) == []


def test_c9_schweigt_wenn_beide_fahrten_eine_soll_fahrt_haben(tmp_path: Path) -> None:
    # gleiche Linie, gleicher Start, gleiche Startzeit – aber jede Ist-Fahrt hat ihre Soll-Fahrt
    beide = ref(soll_fahrt("1#L1", STANDARD), soll_fahrt("2#L1", STANDARD))
    zeilen = [
        ("08:50", ist_fahrt(fahrt="1#L1", halte=IST)),
        ("08:51", ist_fahrt(fahrt="2#L1", halte=IST)),
    ]
    analyse = pruefe(("02:00", beide), *zeilen, tmp_path=tmp_path)
    assert [b for b in analyse.befunde if b.regel == "C9"] == []
    # Gegenprobe: nur eine hat eine Soll-Fahrt – C9 bleibt (dazu C10 für die andere)
    eine = pruefe(("02:00", ref(soll_fahrt("1#L1", STANDARD))), *zeilen, tmp_path=tmp_path)
    assert sorted(b.regel for b in eine.befunde if b.regel in ("C9", "C10")) == ["C10", "C9", "C9"]
