"""Mängelbericht: Auswahl nach Regel oder Befundgruppe, Belege mit XML-Ausschnitt, Regelkatalog."""

from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient

from tests.test_dfi import antwort, lage
from tests.test_kommunikation import mitschnitt
from vdv_view.app import erstelle_app
from vdv_view.bericht import BEISPIELE, erstelle_bericht
from vdv_view.konfiguration import lade_konfiguration
from vdv_view.regelkatalog import katalog, lies_katalog

QUELLEN = Path(__file__).resolve().parent.parent / "src" / "vdv_view"


def test_jede_regel_im_code_steht_im_katalog() -> None:
    im_code = set()
    for datei in QUELLEN.glob("*.py"):
        im_code |= set(re.findall(r'"([A-EW][0-9]{1,2})"', datei.read_text(encoding="utf-8")))
    assert im_code, "keine Regelnummern gefunden"
    assert sorted(im_code - set(katalog())) == []


def test_katalog_liest_kapitel_und_schrift() -> None:
    regeln = lies_katalog(
        "## Stufe c – je Fahrt\n| Nr | Regel | Kapitel | Schwere | Ab | Status |\n"
        "|---|---|---|---|---|---|\n"
        "| C2 | Prognosen `ohne` Sprung | 6.1.13 | Fehler | 2.x | umgesetzt |\n"
        "## Stufe c (DFI) – je Abfahrt\n| Nr | Regel | Kapitel | Schwere | Ab | Status |\n"
        "| E6 | Doppelt | 6.3.8.3.1 | Warnung | 2.x | umgesetzt |\n"
        "| E7 | Neustart | 453 5.1.8 | Hinweis | 2.x | umgesetzt |\n"
        "## Stufe a – Schema\n| Nr | Regel | Schwere | Ab | Status |\n"
        "| A1 | Lesbar | Fehler | alle | x |\n"
    )
    assert [(r.nummer, r.text, r.kapitel, r.schwere) for r in regeln.values()] == [
        ("C2", "Prognosen ohne Sprung", "VDV 454, Kap. 6.1.13", "Fehler"),
        ("E6", "Doppelt", "VDV 453, Kap. 6.3.8.3.1", "Warnung"),
        ("E7", "Neustart", "VDV 453, Kap. 5.1.8", "Hinweis"),
        ("A1", "Lesbar", "", "Fehler"),
    ]


def _doppelte(anzahl: int) -> list[tuple[float, str]]:
    zeilen = []
    for i in range(anzahl):
        alt = lage(azb=f"1{i}", fahrt=f"9#X#80066{i}", zst="09:01", ab=("10:00", "10:01"))
        neu = lage(azb=f"1{i}", fahrt=f"9#X#80077{i}", zst="09:15", ab=("10:00", "10:02"))
        zeilen += [(60 + i, antwort(alt)), (900 + i, antwort(neu))]
    return sorted(zeilen)


def test_bericht_je_regel_mit_belegen() -> None:
    analyse = mitschnitt(*_doppelte(BEISPIELE + 2), dienst="DFI")
    bericht = erstelle_bericht(analyse, regeln=["E6"], gruppen=[])
    (abschnitt,) = bericht.abschnitte
    assert abschnitt.nummer == "E6" and abschnitt.regel is not None
    assert abschnitt.regel.kapitel == "VDV 453, Kap. 6.3.8.3.1"
    assert len(abschnitt.befunde) == BEISPIELE + 2 and len(abschnitt.belege) == BEISPIELE
    beleg = abschnitt.belege[0]
    markiert = [z for z in beleg.zeilen if z.markiert]
    assert len(markiert) == 1 and "<AZBFahrplanlage" in markiert[0].text
    # Ausschnitt = genau das Element des Befunds (beginnt mit ihm, endet mit seinem Schluss-Tag)
    assert beleg.zeilen[0].markiert and beleg.zeilen[-1].text.strip() == "</AZBFahrplanlage>"
    telegramm = analyse.telegramm(beleg.befund.telegramm)
    assert telegramm is not None
    assert all(telegramm.xml.splitlines()[z.nr - 1] == z.text for z in beleg.zeilen)


def test_bericht_aus_gruppen_ohne_doppelte() -> None:
    analyse = mitschnitt(*_doppelte(2), dienst="DFI")
    nummern = [i for i, g in enumerate(analyse.gruppen) if g.regel == "E6"]
    bericht = erstelle_bericht(analyse, regeln=["E6"], gruppen=[*nummern, 999, -1])
    assert [len(a.befunde) for a in bericht.abschnitte] == [2]  # doppelt gewählt: einmal
    assert erstelle_bericht(analyse, regeln=["X9"], gruppen=[]).abschnitte == []


def test_berichtseite_und_download() -> None:
    client = TestClient(erstelle_app(lade_konfiguration()))
    xml = "\n".join(x for _, x in _doppelte(3))
    ort = client.post("/pruefen", data={"text": xml}, follow_redirects=False).headers["location"]
    ergebnis = client.get(ort).text
    assert 'id="berichtsform"' in ergebnis and 'name="r" value="E6"' in ergebnis
    seite = client.get(
        f"{ort}/bericht", params={"r": "E6", "anmerkung": "Bitte prüfen <b>dringend</b>"}
    )
    assert seite.status_code == 200
    assert "Mängelbericht" in seite.text and "VDV 453, Kap. 6.3.8.3.1" in seite.text
    assert "Bitte prüfen &lt;b&gt;dringend&lt;/b&gt;" in seite.text
    assert 'class="markiert"' in seite.text and "&lt;AZBFahrplanlage" in seite.text
    assert "/static/" not in seite.text and "<style>" in seite.text  # eigenständige Datei
    datei = client.get(f"{ort}/bericht", params={"r": "E6", "datei": "1"})
    assert datei.headers["content-disposition"].startswith('attachment; filename="maengelbericht_')
    leer = client.get(f"{ort}/bericht")
    assert leer.status_code == 400


def test_ausschnitt_mit_selbstschliessendem_letzten_kind() -> None:
    from vdv_view.bericht import _ende
    from vdv_view.einlesen import lies_eingabe, nummeriere

    xml = "<A>\n  <B>\n    <C>1</C>\n    <D/>\n  </B>\n  <E/>\n</A>"
    (t,) = nummeriere([lies_eingabe("x.xml", xml.encode())])
    assert t.wurzel is not None
    b, e = t.wurzel[0], t.wurzel[1]
    zeilen = t.xml.splitlines()
    assert _ende(b, zeilen) == 5 and _ende(e, zeilen) == 6 and _ende(t.wurzel, zeilen) == 7


def test_kapitel_ohne_vdv_bezug_bleibt_wie_es_ist() -> None:
    regeln = katalog()
    assert regeln["H1"].kapitel == "ZHV"
    assert regeln["W1"].kapitel == "Werkzeug"
    assert regeln["W2"].kapitel == "Werkzeug, 5.1"
