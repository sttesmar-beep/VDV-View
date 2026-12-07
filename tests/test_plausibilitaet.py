"""Stufe c: Regeln C1–C3 – jeweils Verstoß, Grenzfall und Gegenprobe."""

from __future__ import annotations

from vdv_view.einlesen import lies_eingabe, nummeriere
from vdv_view.pruefung import FEHLER, HINWEIS, Befund, pruefe_plausibilitaet


def befunde(xml: str) -> list[Befund]:
    return pruefe_plausibilitaet(nummeriere([lies_eingabe("t.xml", xml.encode("utf-8"))]))


def halt(halt_id: str, **zeiten: str) -> str:
    """IstHalt; Zeiten als Uhrzeit, z. B. an="10:00:00", ab="10:01:00", pan=…, pab=…"""
    felder = {
        "ab": "Abfahrtszeit",
        "an": "Ankunftszeit",
        "pab": "IstAbfahrtPrognose",
        "pan": "IstAnkunftPrognose",
        "sab": "IstAbfahrtPrognoseStatus",
        "san": "IstAnkunftPrognoseStatus",
    }
    zeilen = [f"<IstHalt>\n<HaltID>{halt_id}</HaltID>"]
    for kurz, feld in felder.items():
        if kurz in zeiten:
            wert = zeiten[kurz]
            if not kurz.startswith("s") and "T" not in wert:
                wert = f"2026-01-15T{wert}+01:00"
            zeilen.append(f"<{feld}>{wert}</{feld}>")
    return "\n".join(zeilen) + "\n</IstHalt>"


def fahrt(*halte: str, komplett: bool = True) -> str:
    kopf = f"<IstFahrt>\n<Komplettfahrt>{'true' if komplett else 'false'}</Komplettfahrt>"
    return "\n".join([kopf, *halte, "</IstFahrt>"])


def kurz(ergebnis: list[Befund]) -> list[tuple[str, str]]:
    return [(b.regel, b.schwere) for b in ergebnis]


def test_c1_sollzeit_sinkt_in_komplettfahrt() -> None:
    xml = fahrt(
        halt("A", ab="10:00:00"),
        halt("B", an="10:05:00", ab="10:05:00"),
        halt("C", an="10:03:00"),
    )
    ergebnis = befunde(xml)
    assert kurz(ergebnis) == [("C1", FEHLER)]
    assert ergebnis[0].text == (
        "Sollzeit springt zurück: B 10:05:00+01:00 → C 10:03:00+01:00 (−120 s)"
    )
    # Zeile des Elements am späteren Halt (Ankunftszeit von C)
    assert (
        ergebnis[0].zeile
        == xml.splitlines().index("<Ankunftszeit>2026-01-15T10:03:00+01:00</Ankunftszeit>") + 1
    )


def test_c1_nur_bei_komplettfahrt_und_gleich_ist_erlaubt() -> None:
    sinkt = (halt("A", ab="10:00:00"), halt("B", an="09:59:00"))
    assert befunde(fahrt(*sinkt, komplett=False)) == []
    gleich = fahrt(halt("A", ab="10:00:00"), halt("B", an="10:00:00", ab="10:00:00"))
    assert befunde(gleich) == []


def test_c1_vergleicht_zeitzonen_richtig() -> None:
    # 09:30Z ist 10:30+01:00 – also später als 10:00+01:00, kein Rücksprung
    xml = fahrt(halt("A", ab="10:00:00"), halt("B", an="2026-01-15T09:30:00Z"))
    assert befunde(xml) == []
    xml = fahrt(halt("A", ab="10:00:00"), halt("B", an="2026-01-15T08:30:00Z"))
    assert kurz(befunde(xml)) == [("C1", FEHLER)]


def test_c2_schwere_nach_grenze() -> None:
    xml = fahrt(
        halt("A", pab="10:00:30"),
        halt("B", pan="10:00:01", pab="10:00:01"),  # −29 s: Hinweis
        halt("C", pan="09:59:01"),  # −60 s: Fehler (Grenze zählt als Fehler)
        komplett=False,
    )
    ergebnis = befunde(xml)
    assert kurz(ergebnis) == [("C2", HINWEIS), ("C2", FEHLER)]
    assert ergebnis[0].text.endswith("(−29 s)")
    assert ergebnis[1].text == (
        "Prognose springt zurück: B 10:00:01+01:00 → C 09:59:01+01:00 (−60 s)"
    )


def test_c2_gegenproben() -> None:
    # steigend oder gleich: nichts; Status Unbekannt wird übergangen (meldet B3)
    steigend = fahrt(
        halt("A", pab="10:00:00"), halt("B", pan="10:00:00"), halt("C", pan="10:02:00")
    )
    assert befunde(steigend) == []
    unbekannt = fahrt(
        halt("A", pab="10:00:00"), halt("B", pan="09:00:00", san="Unbekannt"), komplett=False
    )
    assert befunde(unbekannt) == []


def test_c3_abfahrt_vor_ankunft() -> None:
    xml = fahrt(
        halt("A", ab="10:00:00"),
        halt("B", an="10:05:00", ab="10:04:00", pan="10:06:00", pab="10:05:30"),
        halt("C", an="10:10:00", pan="10:10:00"),
    )
    ergebnis = befunde(xml)
    assert kurz(ergebnis) == [("C3", FEHLER), ("C3", FEHLER)]
    assert ergebnis[0].text == (
        "Soll: Abfahrt vor Ankunft an B – Ankunft 10:05:00+01:00, Abfahrt 10:04:00+01:00 (−60 s)"
    )
    assert ergebnis[1].text.startswith("Prognose: Abfahrt vor Ankunft an B")


def test_haltestellenname_statt_id_und_kaputte_eingaben() -> None:
    xml = (
        '<X xmlns="urn:vdv"><IstFahrt><Komplettfahrt>true</Komplettfahrt>'
        "<IstHalt><HaltID>1</HaltID><HaltestellenName>Bahnhof &amp; Post</HaltestellenName>"
        "<Abfahrtszeit>2026-01-15T10:00:00Z</Abfahrtszeit></IstHalt>"
        "<IstHalt><HaltID>2</HaltID><HaltestellenName></HaltestellenName>"
        "<Ankunftszeit>2026-01-15T09:00:00Z</Ankunftszeit></IstHalt>"
        "<IstHalt><HaltID>3</HaltID><Ankunftszeit>kaputt</Ankunftszeit></IstHalt>"
        "<IstHalt><HaltID>4</HaltID><Ankunftszeit></Ankunftszeit></IstHalt>"
        "</IstFahrt></X><kaputt>"
    )
    ergebnis = befunde(xml)
    assert [b.text for b in ergebnis] == [
        "Sollzeit springt zurück: Bahnhof & Post 10:00:00Z → 2 09:00:00Z (−3600 s)"
    ]
    assert befunde("<X/>") == []
