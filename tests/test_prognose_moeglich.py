"""C14: IstFahrt mit PrognoseMoeglich=false, aber mit Prognosezeiten (Hinweis, je Fahrt einmal)."""

from __future__ import annotations

from pathlib import Path

from tests.test_fahrtregeln import halt, ist_fahrt, pruefe
from vdv_view.analyse import Analyse
from vdv_view.pruefung import HINWEIS


def meldung(
    moeglich: str | None, prognose: str = "10:02", fahrt: str = "1#L1", status: str = ""
) -> str:
    halte = halt("A", "10:00", prognose, status) + halt("B", "10:05")
    if moeglich is not None:
        halte += f"<PrognoseMoeglich>{moeglich}</PrognoseMoeglich>"
    return ist_fahrt(fahrt=fahrt, halte=halte)


def c14(analyse: Analyse) -> list[tuple[str, str, int]]:
    return [(b.schwere, b.text, b.telegramm) for b in analyse.befunde if b.regel == "C14"]


def test_c14_je_fahrt_einmal_mit_anzahl(tmp_path: Path) -> None:
    analyse = pruefe(
        ("08:50", meldung("true")),
        ("08:51", meldung("false")),
        ("08:52", meldung("false", "10:03")),
        ("08:53", meldung("false", fahrt="2#L1")),
        tmp_path=tmp_path,
    )
    assert c14(analyse) == [
        (HINWEIS, "PrognoseMoeglich=false, aber Prognose gesendet (2 Meldungen) – Fahrt 1#L1", 2),
        (HINWEIS, "PrognoseMoeglich=false, aber Prognose gesendet (1 Meldung) – Fahrt 2#L1", 4),
    ]


def test_c14_gegenproben(tmp_path: Path) -> None:
    assert c14(pruefe(("08:50", meldung("false", prognose="")), tmp_path=tmp_path)) == []
    assert c14(pruefe(("08:50", meldung("true")), tmp_path=tmp_path)) == []
    assert c14(pruefe(("08:50", meldung(None)), tmp_path=tmp_path)) == []
    assert c14(pruefe(("08:50", meldung(" false ")), tmp_path=tmp_path)) != []  # Leerraum egal
    assert c14(pruefe(("08:50", meldung("false", status="Prognose")), tmp_path=tmp_path)) != []


def test_c14_erfolgte_zeiten_sind_erlaubt(tmp_path: Path) -> None:
    """PrognoseMoeglich betrifft nur noch nicht erreichte Halte (454 Kap. 5.2.2.1, 6.1.8): Real- und
    Geschaetzt-Zeiten passierter Halte sind kein Widerspruch (echter Mitschnitt: alle so)."""
    for status in ("Real", "Geschaetzt"):
        analyse = pruefe(("08:50", meldung("false", status=status)), tmp_path=tmp_path)
        assert c14(analyse) == []
