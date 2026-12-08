"""E7: gehäufte E6-Warnungen (doppelte Abfahrten) nach einem Neustart des Partners benennen."""

from __future__ import annotations

from tests.test_dfi import antwort, lage
from tests.test_kommunikation import mitschnitt, ortszeit_berlin, status_anfrage, status_antwort
from vdv_view.pruefung import HINWEIS

__all__ = ["ortszeit_berlin"]  # Fixture: Texte in Ortszeit

ALT = "2026-01-10T03:00:00Z"
NEU = "2026-01-15T08:09:30Z"  # 09:09:30 Ortszeit


def ablauf(
    neustart: float | None, doppelt_ab: float, anzeiger: int = 3, neu: str = NEU
) -> list[tuple[float, str]]:
    """Status jede Minute (ab `neustart` s mit StartDienstZst `neu`), alte Kennungen um 09:01,
    neue Kennungen ab `doppelt_ab` s im Minutenabstand je Anzeiger."""
    zeilen: list[tuple[float, str]] = []
    for s in range(0, 1500, 60):
        start = neu if neustart is not None and s >= neustart else ALT
        zeilen += [(s, status_anfrage()), (s + 0.1, status_antwort(start))]
    for i in range(anzeiger):
        alt = lage(azb=f"1{i}", fahrt=f"9#X#80066{i}", zst="09:01", ab=("10:00", "10:01"))
        doppelt = lage(azb=f"1{i}", fahrt=f"9#X#80077{i}", zst="09:15", ab=("10:00", "10:02"))
        zeilen += [(60.5 + i, antwort(alt)), (doppelt_ab + 0.5 + i * 60, antwort(doppelt))]
    return sorted(zeilen)


def e7(
    neustart: float | None, doppelt_ab: float, anzeiger: int = 3, neu: str = NEU
) -> list[tuple[str, str]]:
    analyse = mitschnitt(*ablauf(neustart, doppelt_ab, anzeiger, neu), dienst="DFI")
    assert sum(b.regel == "E6" for b in analyse.befunde) == anzeiger
    return [(b.schwere, b.text) for b in analyse.befunde if b.regel == "E7"]


def test_e7_nennt_neustart_als_vermutliche_ursache() -> None:
    ((schwere, text),) = e7(neustart=600, doppelt_ab=900)
    assert schwere == HINWEIS
    assert text == (
        "3 von 3 E6-Warnungen (3 Anzeiger) treten nach dem Neustart des Partners (DFI) um "
        "09:09:30 auf, die erste nach 5 min (09:15:00) – vermutlich vergibt das System nach dem "
        "Neustart neue Fahrtkennungen, ohne die alten zu löschen"
    )


def test_e7_braucht_mindestens_drei_doppelte() -> None:
    assert e7(neustart=600, doppelt_ab=900, anzeiger=2) == []


def test_e7_nicht_wenn_doppelte_schon_vor_dem_neustart() -> None:
    # Neustart 09:16:30; Doppelte um 09:15, 09:16, 09:17 – zwei davor: nicht die Ursache
    assert e7(neustart=1020, doppelt_ab=900, neu="2026-01-15T08:16:30Z") == []


def test_e7_gegenprobe_ohne_neustart() -> None:
    assert e7(neustart=None, doppelt_ab=900) == []


def test_e7_mehrere_doppelte_im_selben_telegramm() -> None:
    zeilen = [z for z in ablauf(600, 900) if "80077" not in z[1]]
    doppelte = [
        lage(azb=f"1{i}", fahrt=f"9#X#80077{i}", zst="09:15", ab=("10:00", "10:02"))
        for i in range(3)
    ]
    analyse = mitschnitt(*sorted(zeilen + [(900.5, antwort(*doppelte))]), dienst="DFI")
    assert [b.text[:22] for b in analyse.befunde if b.regel == "E7"] == ["3 von 3 E6-Warnungen ("]
