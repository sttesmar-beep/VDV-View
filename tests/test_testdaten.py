"""Der Testdaten-Generator ist deterministisch, gemein und gültiges ISO-8859-1-XML."""

from __future__ import annotations

import re

from lxml import etree

from tests.snapshot import pruefe_snapshot
from tests.testdaten import erzeuge_event_liste


def test_deterministisch() -> None:
    assert erzeuge_event_liste() == erzeuge_event_liste()
    assert erzeuge_event_liste(startwert=1) != erzeuge_event_liste(startwert=2)


def test_enthaelt_sonderfaelle() -> None:
    text = erzeuge_event_liste().decode("iso-8859-1")
    for zeichen in ("Ü", "ß", "&apos;", "&quot;", "%", "_", ";", "&amp;"):
        assert zeichen in text or zeichen.replace("&apos;", "'").replace("&quot;", '"') in text
    assert "<RichtungsText></RichtungsText>" in text  # leeres Feld
    assert re.search(r"<Startzeit>[^<]*Z</Startzeit>", text)  # Zeitzone Z
    assert "+01:00" in text
    assert "VDVVersion: V2015a" in text  # Prüfvermerk
    assert "\r\n" in text  # gemischte Zeilenenden wie im Original


def test_mitternachtsgrenze() -> None:
    text = erzeuge_event_liste().decode("iso-8859-1")
    tage = set(re.findall(r"<Abfahrtszeit>(\d{4}-\d\d-\d\d)", text))
    assert len(tage) >= 2, tage


def test_alle_xml_bloecke_wohlgeformt() -> None:
    text = erzeuge_event_liste().decode("iso-8859-1").replace("\r\n", "\n")
    bloecke = [
        block[block.index("<?xml") :]
        for block in re.split(r"\n(?= [A-Z_]+=)", text)
        if "<?xml" in block
    ]
    assert len(bloecke) == (6 + 3) * 4 + 3  # je Abruf 4 Nachrichten + Status, Antwort, Vermerk
    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    for xml in bloecke:
        etree.fromstring(xml.strip().encode("iso-8859-1"), parser)


def test_neueste_zuerst() -> None:
    zeiten = re.findall(r"^ TIME=(\S+)$", erzeuge_event_liste().decode("iso-8859-1"), re.M)
    assert zeiten == sorted(zeiten, reverse=True)


def test_snapshot_der_testdaten() -> None:
    pruefe_snapshot("event_liste_standard.txt", erzeuge_event_liste().decode("iso-8859-1"))
