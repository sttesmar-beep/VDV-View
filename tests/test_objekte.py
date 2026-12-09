"""Probleme je Objekt: Befunde zu Halten und Linien zusammengefasst (wie ein Problemregister)."""

from __future__ import annotations

from pathlib import Path

from tests.test_kommunikation import ortszeit_berlin
from tests.test_werkzeug_gruppen import pruefe as pruefe_werkzeug
from tests.test_zhv import pruefe, zhv_datei
from vdv_view.analyse import Analyse
from vdv_view.pruefung import HINWEIS, WARNUNG

__all__ = ["ortszeit_berlin"]
ORT = "Ort; \"Süd\" 50% & 'x'"


def zeilen(analyse: Analyse) -> list[tuple[object, ...]]:
    return [
        (z.quelle, z.regel, z.schwere, z.typ, z.objekt, z.name, z.fahrten, z.anzahl, z.linien)
        for z in analyse.objekt_probleme
    ]


def test_zhv_befunde_je_objekt(tmp_path: Path) -> None:
    analyse = pruefe(tmp_path, zhv_datei(tmp_path))
    assert zeilen(analyse) == [
        ("System", "H1", WARNUNG, "Halt", "de:06533:1:1:9", ORT, 2, 2, ("L1",)),
        ("System", "H1", WARNUNG, "Halt", "de:06533:5:1:1", "", 2, 2, ("L1",)),
        ("System", "H2", HINWEIS, "Halt", "de:06533:2:1:1", "Altstadt", 2, 2, ("L1",)),
        (
            "System",
            "H3",
            HINWEIS,
            "Halt",
            "de:06533:3:99:99",
            "Wassergasse (Ersatz)",
            2,
            2,
            ("L1",),
        ),
    ]
    erste = analyse.objekt_probleme[0]
    assert [f.fahrt for f, _ in erste.fahrt_seiten] == ["1#L1", "2#L1"]
    assert erste.erste is not None and erste.letzte is not None
    assert erste.erste.strftime("%H:%M") == "08:55" and erste.letzte.strftime("%H:%M") == "08:56"


def test_w1_je_objekt() -> None:
    analyse = pruefe_werkzeug()
    assert [(z.regel, z.typ, z.objekt, z.fahrten, z.anzahl) for z in analyse.objekt_probleme] == [
        ("W1", "Halt", "H9", 2, 3),
        ("W1", "Linie", "L7", 0, 1),
    ]


def test_ohne_objektbefunde_leer(tmp_path: Path) -> None:
    assert pruefe(tmp_path, None).objekt_probleme == []
