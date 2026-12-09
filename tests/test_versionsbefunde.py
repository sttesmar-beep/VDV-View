"""A2-Befunde, die nur an der gewählten VDV-Version liegen, und Versionsangabe im Mängelbericht."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vdv_view.analyse import analysiere
from vdv_view.app import erstelle_app
from vdv_view.einlesen import lies_eingabe, nummeriere
from vdv_view.konfiguration import UMGEBUNG_QUELLEN, lade_konfiguration
from vdv_view.pruefung import WARNUNG, Befund, vermutete_version
from vdv_view.schemas import SchemaVerzeichnis, VersionsErgebnis, erkenne_version

KOPF = '<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">'
ANFRAGE = '<xs:element name="StatusAnfrage"/><xs:element name="AboAnfrage"/>'
ALT = (
    KOPF + ANFRAGE + '<xs:element name="StatusAntwort"><xs:complexType><xs:sequence>'
    '<xs:element name="Status" type="xs:string"/>'
    "</xs:sequence></xs:complexType></xs:element></xs:schema>"
)
NEU = (
    KOPF + ANFRAGE + '<xs:element name="StatusAntwort"><xs:complexType><xs:sequence>'
    '<xs:element name="Status" type="xs:string"/>'
    '<xs:element name="DatenVersionID" type="xs:string"/>'
    "</xs:sequence></xs:complexType></xs:element></xs:schema>"
)
# gültig nach NEU; nach ALT ist DatenVersionID unbekannt, <Fremd> ist in keiner Version erlaubt
TELEGRAMM = (
    "<StatusAntwort><Status>ok</Status><DatenVersionID>V 'x' &amp; 50%</DatenVersionID>"
    "</StatusAntwort>"
)
FREMD = "<StatusAntwort><Status>ok</Status><Fremd/></StatusAntwort>"


def quellen(ordner: Path) -> Path:
    (ordner / "xsd").mkdir(parents=True)
    (ordner / "xsd" / "alt.xsd").write_text(ALT, encoding="utf-8")
    (ordner / "xsd" / "neu.xsd").write_text(NEU, encoding="utf-8")
    verzeichnis = {
        "2.3.2b": {"haupt_xsd": "xsd/alt.xsd", "schriften": "", "hinweis": ""},
        "2015a": {"haupt_xsd": "xsd/neu.xsd", "schriften": "", "hinweis": ""},
    }
    (ordner / "verzeichnis.json").write_text(json.dumps(verzeichnis), encoding="utf-8")
    return ordner


def test_a2_versionsbefund_gekennzeichnet(tmp_path: Path) -> None:
    daten = (TELEGRAMM + FREMD).encode()
    analyse = analysiere([("x.xml", daten)], SchemaVerzeichnis(quellen(tmp_path / "q")), "2.3.2b")
    texte = sorted(b.text for b in analyse.befunde if b.regel == "A2")
    assert len(texte) == 2
    assert texte[0].startswith("„DatenVersionID“ ist an dieser Stelle nicht erlaubt.")
    assert texte[0].endswith(
        " – „DatenVersionID“ gibt es in 2.3.2b nicht, erst ab 2015a: VDV-Version prüfen"
    )
    assert "VDV-Version prüfen" not in texte[1]  # Fremd gibt es in keiner Version
    # Gegenprobe: mit 2015a gibt es den Befund gar nicht
    neu = analysiere([("x.xml", daten)], SchemaVerzeichnis(quellen(tmp_path / "r")), "2015a")
    (fremd,) = [b.text for b in neu.befunde if b.regel == "A2"]
    assert fremd.startswith("„Fremd“ ist an dieser Stelle nicht erlaubt.")


def test_bericht_nennt_version_grund_und_warnung(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(UMGEBUNG_QUELLEN, str(quellen(tmp_path / "q")))
    client = TestClient(erstelle_app(lade_konfiguration()))
    antwort = client.post(
        "/pruefen",
        data={"text": TELEGRAMM * 3, "version": "2.3.2b"},
        follow_redirects=False,
    )
    ort = antwort.headers["location"]
    bericht = client.get(f"{ort}/bericht", params={"r": "A2"}).text
    assert "2.3.2b (von Hand gewählt)" in bericht
    assert 'class="versionswarnung"' in bericht
    assert "2015a" in bericht and "0 %" in bericht and "100 %" in bericht


def test_probe_je_telegrammart_sieht_die_antworten(tmp_path: Path) -> None:
    """Nachgestellt (Mitschnitt 9.12.): Anfrage/Antwort im Wechsel, jedes 4. Telegramm wäre immer
    eine Anfrage – die Probe muss trotzdem die Antworten sehen."""
    xml = "<StatusAnfrage/>" + TELEGRAMM
    telegramme = nummeriere([lies_eingabe("m.xml", (xml * 475).encode())])
    ergebnis = erkenne_version(telegramme, SchemaVerzeichnis(quellen(tmp_path / "q")))
    assert ergebnis.version == "2015a"
    assert ergebnis.quote["2.3.2b"] == 0.5 and ergebnis.quote["2015a"] == 1.0
    assert "aus 2 Telegrammarten" in ergebnis.grund


def test_gleichstand_entscheidet_die_fehlerzahl(tmp_path: Path) -> None:
    # in beiden Versionen ungültig (fremdes Attribut), in 2.3.2b zusätzlich DatenVersionID
    xml = TELEGRAMM.replace("<StatusAntwort>", '<StatusAntwort Fremd="1">')
    telegramme = nummeriere([lies_eingabe("m.xml", (xml * 3).encode())])
    ergebnis = erkenne_version(telegramme, SchemaVerzeichnis(quellen(tmp_path / "q")))
    assert ergebnis.quote == {"2.3.2b": 0.0, "2015a": 0.0}
    assert ergebnis.fehler["2.3.2b"] > ergebnis.fehler["2015a"]
    assert ergebnis.version == "2015a"


def test_xsdversionid_hat_vorrang(tmp_path: Path) -> None:
    xml = '<AboAnfrage XSDVersionID="V2015.a"/>' + "<StatusAnfrage/>" * 3
    telegramme = nummeriere([lies_eingabe("m.xml", xml.encode())])
    verzeichnis = SchemaVerzeichnis(quellen(tmp_path / "q"))
    ergebnis = erkenne_version(telegramme, verzeichnis)
    assert (ergebnis.version, ergebnis.grund) == ("2015a", "aus XSDVersionID der Abo-Telegramme")
    assert erkenne_version(telegramme, verzeichnis, "2.3.2b").version == "2.3.2b"  # Hand geht vor
    unbekannt = nummeriere([lies_eingabe("m.xml", b'<AboAnfrage XSDVersionID="9.9"/>')])
    assert erkenne_version(unbekannt, verzeichnis).grund.startswith("erkannt durch Probe")


def test_vermutete_version_aus_gekennzeichneten_befunden() -> None:
    def a2(text: str) -> Befund:
        return Befund("A2", WARNUNG, text, 1, 1)

    markiert = a2(
        "„X“ nicht erlaubt – „X“ gibt es in 2.3.2b nicht, erst ab 2015a: VDV-Version prüfen"
    )
    sonst = a2("„Y“ ist an dieser Stelle nicht erlaubt.")
    assert vermutete_version([markiert] * 5 + [sonst] * 5) == "2015a"
    assert vermutete_version([markiert] * 4) == ""  # zu wenige
    assert vermutete_version([markiert] * 5 + [sonst] * 6) == ""  # nicht die Mehrheit


def test_empfehlung_aus_nachkontrolle_ohne_probenunterschied() -> None:
    """Probe sieht keinen Unterschied (alle Versionen gleich), die volle Prüfung aber schon."""
    quote = {"2.3.2b": 1.0, "2015a": 1.0}
    ergebnis = VersionsErgebnis("2.3.2b", "erkannt", ["2.3.2b", "2015a"], quote, 200, {})
    assert (ergebnis.besser, ergebnis.empfehlung) == ("", "")
    ergebnis.verdacht = "2015a"
    assert (ergebnis.besser, ergebnis.empfehlung) == ("", "2015a")
    ergebnis.verdacht = "2.3.2b"  # Verdacht auf die geprüfte Version selbst: keine Warnung
    assert ergebnis.empfehlung == ""
    # Verdacht schneidet in der Probe schlechter ab (Sender mischt Versionen): keine Empfehlung
    ergebnis.verdacht = "2015a"
    ergebnis.quote = {"2.3.2b": 0.99, "2015a": 0.83}
    assert ergebnis.empfehlung == ""
