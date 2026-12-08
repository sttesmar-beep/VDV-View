"""C13: Steig in AUS – Wechsel zwischen Meldungen, Steig fehlt plötzlich, Abweichung vom Soll-Steig
(REF-AUS); Anzeige in Perlenschnur und Excel."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from tests.test_fahrtregeln import csv_zeile, halt, ist_fahrt
from tests.test_kommunikation import ortszeit_berlin
from tests.test_sollfahrten import NAME, ref, soll_fahrt, soll_halt
from vdv_view.analyse import Analyse, analysiere
from vdv_view.app import erstelle_app
from vdv_view.excel import erzeuge_excel
from vdv_view.konfiguration import lade_konfiguration
from vdv_view.perlenschnur import baue_perlenschnur
from vdv_view.pruefung import HINWEIS, WARNUNG
from vdv_view.schemas import SchemaVerzeichnis

__all__ = ["ortszeit_berlin"]
pytestmark = pytest.mark.usefixtures("ortszeit_berlin")


def mit_steig(xml: str, steig: str | None) -> str:
    if steig is None:
        return xml
    return xml.replace("</IstHalt>", f"<AbfahrtssteigText>{steig}</AbfahrtssteigText></IstHalt>")


def meldung(steig_b: str | None, komplett: bool = False) -> str:
    halte = halt("A", "10:00") + mit_steig(halt("B", "10:05"), steig_b)
    return ist_fahrt(halte=halte, komplett=komplett)


def daten(*zeilen: tuple[str, str]) -> bytes:
    return "".join(csv_zeile(zeit, xml) for zeit, xml in zeilen).encode("utf-8")


def pruefe(*zeilen: tuple[str, str]) -> Analyse:
    return analysiere([("m.csv", daten(*zeilen))], SchemaVerzeichnis(Path("/nicht/da")))


def c13(analyse: Analyse) -> list[tuple[str, str, int]]:
    return [(b.schwere, b.text, b.telegramm) for b in analyse.befunde if b.regel == "C13"]


def test_c13_wechsel_und_fehlt() -> None:
    analyse = pruefe(
        ("08:50", meldung("1")),
        ("08:51", meldung("1")),
        ("08:52", meldung("B 2 'x'")),
        ("08:53", meldung(None, komplett=True)),
    )
    assert c13(analyse) == [
        (HINWEIS, "Steigwechsel B: 1 → B 2 'x' (gemeldet 09:52:00) – Fahrt 1#L1", 3),
        (WARNUNG, "Steig fehlt plötzlich: B, zuvor B 2 'x' (gemeldet 09:53:00) – Fahrt 1#L1", 4),
    ]
    (fahrt,) = analyse.fahrten
    b = baue_perlenschnur(fahrt, analyse.telegramme).halte[1]
    assert (b.steig, b.steig_alt) == ("", "B 2 'x'")


def test_c13_teilmeldung_ohne_steig_laesst_ihn_gelten() -> None:
    """Teilmeldungen (Komplettfahrt=false) lassen den unveränderten Steig oft weg (echter
    Mitschnitt: Steig nur in Komplettfahrten) – kein Befund, der alte Steig gilt weiter."""
    analyse = pruefe(("08:50", meldung("1", komplett=True)), ("08:51", meldung(None)))
    assert c13(analyse) == []
    (fahrt,) = analyse.fahrten
    b = baue_perlenschnur(fahrt, analyse.telegramme).halte[1]
    assert (b.steig, b.steig_alt) == ("1", "")
    danach = pruefe(
        ("08:50", meldung("1", komplett=True)), ("08:51", meldung(None)), ("08:52", meldung("2"))
    )
    assert [t for _, t, _ in c13(danach)] == [
        "Steigwechsel B: 1 → 2 (gemeldet 09:52:00) – Fahrt 1#L1"
    ]


def test_c13_gegenproben() -> None:
    assert c13(pruefe(("08:50", meldung("1")), ("08:51", meldung("1")))) == []
    assert c13(pruefe(("08:50", meldung(None)), ("08:51", meldung("3")))) == []  # nachgereicht


def test_c13_ist_steig_weicht_vom_soll_ab() -> None:
    soll = soll_fahrt(halte=soll_halt("A", "10:00") + soll_halt("B", "10:05", "1"))
    analyse = pruefe(("02:00", ref(soll)), ("08:50", meldung("4")), ("08:51", meldung("4")))
    assert c13(analyse) == [
        (HINWEIS, f"Steig weicht vom Soll (REF-AUS) ab: {NAME} Soll 1, gemeldet 4 – Fahrt 1#L1", 2)
    ]  # Name aus REF-AUS
    gleich = pruefe(("02:00", ref(soll)), ("08:50", meldung("1")))
    assert c13(gleich) == []
    ohne = pruefe(("02:00", ref(soll)), ("08:50", meldung(None)))  # kein Ist-Steig: nichts
    assert c13(ohne) == []


def test_steig_in_perlenschnur_und_excel() -> None:
    soll = soll_fahrt(halte=soll_halt("A", "10:00") + soll_halt("B", "10:05", "1"))
    zeilen = (("02:00", ref(soll)), ("08:50", meldung("1")), ("08:51", meldung("4")))
    analyse = pruefe(*zeilen)
    mappe = load_workbook(BytesIO(erzeuge_excel(analyse)))
    tabelle = list(mappe["Halte"].iter_rows(values_only=True))
    kopf = list(tabelle[0])
    b = next(z for z in tabelle[1:] if z[kopf.index("HaltID")] == "B")
    assert (b[kopf.index("Steig")], b[kopf.index("Steig Soll")]) == ("4", "1")
    client = TestClient(erstelle_app(lade_konfiguration()))
    ort = client.post(
        "/pruefen", files={"dateien": ("m.csv", daten(*zeilen), "text/csv")}, follow_redirects=False
    ).headers["location"]
    seite = client.get(f"{ort}/fahrt/1").text
    assert '<del title="Steig vorher">1</del> <ins title="Steig neu">4</ins>' in seite
    assert '<span class="gedaempft" title="Soll-Steig laut REF-AUS">(Soll 1)</span>' in seite
