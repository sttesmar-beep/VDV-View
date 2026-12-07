"""Übersetzung der Schemameldungen – mit echten Meldungen von lxml/libxml2."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from lxml import etree

from vdv_view.analyse import analysiere
from vdv_view.meldungen import uebersetze, vermerk_lesbar
from vdv_view.schemas import SchemaVerzeichnis

XSD = """<?xml version="1.0"?>
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">
  <xs:simpleType name="Status"><xs:restriction base="xs:string">
    <xs:enumeration value="Prognose"/><xs:enumeration value="Real"/>
  </xs:restriction></xs:simpleType>
  <xs:element name="A"><xs:complexType><xs:sequence>
    <xs:element name="Zeit" type="xs:dateTime"/>
    <xs:element name="Status" type="Status" minOccurs="0"/>
    <xs:element name="Kurz" minOccurs="0"><xs:simpleType><xs:restriction base="xs:string">
      <xs:maxLength value="3"/></xs:restriction></xs:simpleType></xs:element>
    <xs:element name="Kennung" minOccurs="0"><xs:simpleType><xs:restriction base="xs:string">
      <xs:pattern value="[0-9]+"/></xs:restriction></xs:simpleType></xs:element>
    <xs:element name="Anzahl" minOccurs="0"><xs:simpleType><xs:restriction base="xs:integer">
      <xs:minInclusive value="1"/></xs:restriction></xs:simpleType></xs:element>
    <xs:element name="Halt" minOccurs="0"><xs:complexType><xs:sequence>
      <xs:element name="ID" type="xs:string"/></xs:sequence></xs:complexType></xs:element>
    <xs:element name="Text" type="xs:string" minOccurs="0"/>
    <xs:element name="Ja" type="xs:boolean" minOccurs="0"/>
  </xs:sequence>
  <xs:attribute name="Zst" type="xs:dateTime" use="required"/>
  </xs:complexType></xs:element>
</xs:schema>
"""
GUELTIG_KOPF = '<A Zst="2026-01-15T10:00:00Z"><Zeit>2026-01-15T10:00:00Z</Zeit>'


def echte_meldungen(xml: str) -> list[str]:
    schema = etree.XMLSchema(etree.XML(XSD.encode()))
    schema.validate(etree.XML(xml.encode()))
    return [f.message for f in schema.error_log]  # type: ignore[attr-defined]


FAELLE = [
    (
        GUELTIG_KOPF + "<Text>x</Text><Status>Real</Status></A>",
        "„Status“ ist an dieser Stelle nicht erlaubt. Erwartet wird hier: Ja.",
    ),
    (
        GUELTIG_KOPF + "<Unbekannt/></A>",
        "„Unbekannt“ ist an dieser Stelle nicht erlaubt. Erwartet wird hier eines von: "
        "Status, Kurz, Kennung, Anzahl, Halt, Text, Ja.",
    ),
    ('<A Zst="2026-01-15T10:00:00Z"></A>', "In „A“ fehlt das Pflicht-Unterelement Zeit."),
    (
        GUELTIG_KOPF + "<Halt>de:06439:18249:1:1</Halt></A>",
        "„Halt“ darf laut Schema keinen Text enthalten, nur Unterelemente.",
    ),
    (
        GUELTIG_KOPF + "<Text><B/></Text></A>",
        "„Text“ darf laut Schema nur Text enthalten, keine Unterelemente.",
    ),
    (
        GUELTIG_KOPF + "<Status>Geschätzt</Status></A>",
        "Wert „Geschätzt“ in „Status“ ist nicht erlaubt. Erlaubt sind: Prognose, Real.",
    ),
    (
        GUELTIG_KOPF + "<Kurz>Ölmühle</Kurz></A>",
        "Wert in „Kurz“ ist zu lang: 7 Zeichen, erlaubt sind höchstens 3.",
    ),
    (
        GUELTIG_KOPF + "<Kennung>12a</Kennung></A>",
        "Wert „12a“ in „Kennung“ hat nicht das vorgeschriebene Format (Muster [0-9]+).",
    ),
    (
        GUELTIG_KOPF + "<Anzahl>0</Anzahl></A>",
        "Wert „0“ in „Anzahl“ ist zu klein (Grenze 1).",
    ),
    (
        GUELTIG_KOPF + "<Ja>ja</Ja></A>",
        "Wert „ja“ in „Ja“ ist ungültig. Erwartet: true oder false.",
    ),
    (
        '<A Zst="2026-01-15T10:00:00Z"><Zeit>15.01.2026 10:00</Zeit></A>',
        "Wert „15.01.2026 10:00“ in „Zeit“ ist ungültig. "
        "Erwartet: Datum und Uhrzeit nach ISO 8601, z. B. 2026-12-07T09:46:21+01:00.",
    ),
    (
        '<A Zst="gestern"><Zeit>2026-01-15T10:00:00Z</Zeit></A>',
        "Wert „gestern“ in Attribut „Zst“ von „A“ ist ungültig. "
        "Erwartet: Datum und Uhrzeit nach ISO 8601, z. B. 2026-12-07T09:46:21+01:00.",
    ),
    ("<A><Zeit>2026-01-15T10:00:00Z</Zeit></A>", "An „A“ fehlt das Pflicht-Attribut „Zst“."),
    (
        '<A Zst="2026-01-15T10:00:00Z" Neu="1"><Zeit>2026-01-15T10:00:00Z</Zeit></A>',
        "Attribut „Neu“ ist an „A“ nicht erlaubt.",
    ),
    ("<Fremd/>", "„Fremd“ ist als Telegramm in dieser VDV-Version unbekannt."),
]


@pytest.mark.parametrize(("xml", "erwartet"), FAELLE)
def test_echte_meldungen_werden_uebersetzt(xml: str, erwartet: str) -> None:
    meldungen = echte_meldungen(xml)
    assert meldungen, "Testfall erzeugt keinen Schemafehler"
    assert uebersetze(meldungen[0]) == erwartet


def test_namensraeume_werden_entfernt() -> None:
    meldung = (
        "Element '{http://www.vdv.de/x}IstHalt': Missing child element(s). Expected is one of "
        "( {http://www.vdv.de/x}AbfahrtssteigText, {http://www.vdv.de/x}RichtungsText )."
    )
    assert uebersetze(meldung) == (
        "In „IstHalt“ fehlt ein Pflicht-Unterelement. "
        "Erwartet wird eines von: AbfahrtssteigText, RichtungsText."
    )


def test_unbekannte_meldung_bleibt_erhalten() -> None:
    assert uebersetze("Element 'A': Etwas ganz Neues.") == "Element 'A': Etwas ganz Neues."
    assert uebersetze("kein Muster {urn:x}B") == "kein Muster B"


def test_befund_traegt_uebersetzung_und_original(test_schemas: Path) -> None:
    analyse = analysiere([("t", b"<A><X/></A>")], SchemaVerzeichnis(test_schemas), "2015a")
    befund = next(b for b in analyse.befunde if b.regel == "A2")
    assert befund.text.startswith("„X“ ist an dieser Stelle nicht erlaubt")
    assert befund.original.startswith("Element 'X': This element is not expected")


def test_vdv_meldungen_aus_dem_bild_des_auftraggebers(echte_schemas: Path) -> None:
    """2.x-Daten gegen 3.1.0 geprüft: Alle Meldungen müssen deutsch sein."""
    xml = (
        "<DatenAbrufenAntwort><Bestaetigung Zst='2026-12-07T10:00:00Z' Ergebnis='ok' "
        "Fehlernummer='0'/><WeitereDaten>false</WeitereDaten><AUSNachricht AboID='1'>"
        "<IstFahrt><LinienID>275</LinienID><RichtungsID>1</RichtungsID><FahrtRef><FahrtID>"
        "<FahrtBezeichner>F</FahrtBezeichner><Betriebstag>2026-12-07</Betriebstag></FahrtID>"
        "<FahrtStartEnde><StartHaltID>de:1</StartHaltID><Startzeit>2026-12-07T09:00:00Z"
        "</Startzeit><EndHaltID>de:2</EndHaltID><Endzeit>2026-12-07T10:00:00Z</Endzeit>"
        "</FahrtStartEnde></FahrtRef><Komplettfahrt>false</Komplettfahrt><IstHalt>"
        "<HaltID>de:06439:18249:1:1</HaltID><Abfahrtszeit>2026-12-07T09:22:00Z</Abfahrtszeit>"
        "<Ankunftszeit>2026-12-07T09:22:00Z</Ankunftszeit></IstHalt><PrognoseMoeglich>true"
        "</PrognoseMoeglich></IstFahrt></AUSNachricht></DatenAbrufenAntwort>"
    )
    analyse = analysiere([("t", xml.encode())], SchemaVerzeichnis(echte_schemas), "3.1.0")
    texte = [b.text for b in analyse.befunde if b.regel == "A2"]
    assert len(texte) >= 3
    englisch = re.compile(r"\b(Expected|not allowed|is not|Missing|Character content)\b")
    assert [t for t in texte if englisch.search(t)] == []
    assert "„HaltID“ darf laut Schema keinen Text enthalten, nur Unterelemente." in texte


@pytest.mark.parametrize(
    ("vermerk", "erwartet"),
    [
        (  # so steht er in den echten Event-Listen
            "VDVVersion: V2015a Line 6: cvc-complex-type.2.4.b: Content des Elements "
            "'StatusAntwort' ist nicht vollständig. '{DatenVersionID}' wird erwartet.",
            (
                "V2015a",
                "Zeile 6: In „StatusAntwort“ fehlt das Pflicht-Unterelement DatenVersionID.",
            ),
        ),
        (
            "VDVVersion: V2017b Line 3: cvc-complex-type.2.4.a: Ungültiger Content wurde "
            "beginnend mit Element 'Ankunftszeit' gefunden. '{\"urn:vdv\":IstAbfahrtPrognose, "
            '"urn:vdv":RichtungsText}\' wird erwartet. Line 9: cvc-complex-type.2.4.d: Ungültiger '
            "Content wurde beginnend mit Element 'X' gefunden. An dieser Stelle wird kein "
            "untergeordnetes Element erwartet.",
            (
                "V2017b",
                "Zeile 3: „Ankunftszeit“ ist an dieser Stelle nicht erlaubt. Erwartet wird hier: "
                "IstAbfahrtPrognose, RichtungsText. · Zeile 9: „X“ ist an dieser Stelle nicht "
                "erlaubt.",
            ),
        ),
        (
            "Line 2: cvc-complex-type.2.4.b: The content of element 'IstHalt' is not complete. "
            "One of '{HaltID, Abfahrtszeit}' is expected.",
            (
                "",
                "Zeile 2: In „IstHalt“ fehlt ein Pflicht-Unterelement. "
                "Erwartet wird eines von: HaltID, Abfahrtszeit.",
            ),
        ),
        (
            "Line 4: cvc-complex-type.2.4.a: Invalid content was found starting with element "
            "'Y'. One of '{Z}' is expected.",
            ("", "Zeile 4: „Y“ ist an dieser Stelle nicht erlaubt. Erwartet wird hier: Z."),
        ),
        (
            "VDVVersion: V2015a Line 5: cvc-datatype-valid.1.2.1: '15.01.2026' ist kein gültiger "
            "Wert für 'dateTime'.",
            (
                "V2015a",
                "Zeile 5: Wert „15.01.2026“ ist ungültig. "
                "Erwartet: Datum und Uhrzeit nach ISO 8601, z. B. 2026-12-07T09:46:21+01:00.",
            ),
        ),
        (  # Unbekanntes bleibt (ohne Fehlercode) erhalten
            "VDVVersion: V2015a Line 7: cvc-xyz.1: Etwas Neues.",
            ("V2015a", "Zeile 7: Etwas Neues."),
        ),
        ("VDVVersion: V2015a", ("V2015a", "")),
    ],
)
def test_vermerk_lesbar(vermerk: str, erwartet: tuple[str, str]) -> None:
    assert vermerk_lesbar(vermerk) == erwartet
