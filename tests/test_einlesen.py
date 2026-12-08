"""Einlesen: Formate, Zeichensätze, Sonderfälle und kaputte Eingaben."""

from __future__ import annotations

import csv

import pytest

from tests.testdaten import erzeuge_csv, erzeuge_event_liste
from vdv_view.einlesen import (
    FORMAT_CSV,
    FORMAT_EVENTLISTE,
    FORMAT_XML,
    EinleseFehler,
    dekodiere,
    lies_eingabe,
    lies_zeit,
    nummeriere,
    repariere_utf8,
)

# 6 Erstmeldungen + 3 Folgemeldungen (gerade Fahrten) zu je 4 Nachrichten + StatusAnfrage/-Antwort
TELEGRAMME_STANDARD = (6 + 3) * 4 + 2


def test_eventliste() -> None:
    eingabe = lies_eingabe("liste.txt", erzeuge_event_liste())
    assert eingabe.format == FORMAT_EVENTLISTE
    assert eingabe.zeichensatz == "ISO-8859-1"
    assert len(eingabe.telegramme) == TELEGRAMME_STANDARD
    assert all(t.wurzel is not None and t.zeit is not None for t in eingabe.telegramme)
    assert {t.dienst for t in eingabe.telegramme} == {"AUS"}
    # Prüfvermerk ist trotz anderer Schreibweise der StatusAntwort zugeordnet
    mit_vermerk = [t for t in eingabe.telegramme if t.vermerk]
    assert [t.art for t in mit_vermerk] == ["StatusAntwort"]
    assert mit_vermerk[0].vermerk_version == "V2015a"
    assert "DatenVersionID" in mit_vermerk[0].vermerk
    # Prüfvermerk steht als UTF-8 in der ISO-8859-1-Datei: Umlaute müssen richtig ankommen
    assert "ist nicht vollständig" in mit_vermerk[0].vermerk
    assert "Ã" not in mit_vermerk[0].vermerk
    assert eingabe.hinweise == []


def test_csv() -> None:
    eingabe = lies_eingabe("export.csv", erzeuge_csv())
    assert eingabe.format == FORMAT_CSV
    assert eingabe.zeichensatz == "UTF-8"
    assert len(eingabe.telegramme) == TELEGRAMME_STANDARD
    assert eingabe.hinweise == ["9 Zeile(n) ohne XML übersprungen."]
    # einzeiliges XML wird formatiert, Umlaute bleiben erhalten
    antwort = next(t for t in eingabe.telegramme if t.art == "DatenAbrufenAntwort")
    assert antwort.formatiert and antwort.xml.count("\n") > 10


def test_csv_mit_sehr_langem_telegramm() -> None:
    # Echte DFI-Telegramme sind länger als die Feldgrenze des csv-Moduls (128 KB)
    zeilen = "".join(f"<Zeile>Bahnhof &amp; Süd {i:06d}</Zeile>" for i in range(8000))
    xml = f"<AZBNachricht>{zeilen}</AZBNachricht>"
    assert len(xml) > 300_000
    csv_text = (
        f'2026-12-07T15:05:23.1Z,DATA_REPLY,System,DFI,IN,{len(xml)},"{xml}"\n'
        "2026-12-07T15:05:24.1Z,STATUS,System,DFI,IN,0,\n"
    )
    eingabe = lies_eingabe("dfi.csv", csv_text.encode("utf-8"))
    assert eingabe.format == FORMAT_CSV
    assert len(eingabe.telegramme) == 1 and eingabe.telegramme[0].wurzel is not None
    # STATUS ohne Inhalt ist ein Ereignis des Werkzeugs, kein übersprungenes Telegramm
    assert eingabe.hinweise == ["1 Ereignis(se) des Werkzeugs ohne XML (siehe Kommunikation)."]


def test_csv_eigenes_format_des_werkzeugs_ist_kein_xml() -> None:
    # Statusmeldungen des Überwachungswerkzeugs beginnen mit „<#“, sind aber kein XML
    csv_text = (
        "2026-12-07T15:04:29.3Z,SUBSCRIPTION_STATUS_MSG,S,DFI,OUTGOING,20,"
        "<#*#*><###T>S<(((>'9'<)))>\n"
        '2026-12-07T15:04:30.1Z,DATA_REPLY,S,DFI,IN,9,"<?xml version=""1.0""?><a/>"\n'
        "2026-12-07T15:04:31.1Z,DATA_REPLY,S,DFI,IN,9,<!-- k --><b/>\n"
    )
    eingabe = lies_eingabe("status.csv", csv_text.encode("utf-8"))
    assert [t.art for t in eingabe.telegramme] == ["a", "b"]
    assert eingabe.hinweise == ["1 Ereignis(se) des Werkzeugs ohne XML (siehe Kommunikation)."]
    assert [w.art for w in eingabe.werkzeug] == ["SUBSCRIPTION_STATUS_MSG"]


def test_kaputte_csv_wird_verstaendlich_abgelehnt(monkeypatch: pytest.MonkeyPatch) -> None:
    # Das csv-Modul ist nachsichtig; einen Lesefehler (wie die Feldgrenze) nachstellen
    def reader(*args: object, **kwargs: object) -> object:
        raise csv.Error("field larger than field limit (131072)")

    monkeypatch.setattr(csv, "reader", reader)
    with pytest.raises(EinleseFehler, match="kaputt.csv: CSV nicht lesbar"):
        lies_eingabe("kaputt.csv", erzeuge_csv())


def test_csv_und_eventliste_liefern_dieselben_telegramme() -> None:
    aus_liste = nummeriere([lies_eingabe("l", erzeuge_event_liste())])
    aus_csv = nummeriere([lies_eingabe("c", erzeuge_csv())])
    assert [t.art for t in aus_liste] == [t.art for t in aus_csv]
    assert [t.zeit for t in aus_liste] == [t.zeit for t in aus_csv]


@pytest.mark.parametrize(
    ("text", "anzahl"),
    [
        ("<DatenBereitAnfrage Sender='X'/>", 1),
        ('<?xml version="1.0"?><A><B>1</B></A>', 1),
        ('<?xml version="1.0"?>\n<A/>\n<?xml version="1.0"?>\n<B>x</B>\n<C></C>', 3),
        ("<A><A2/></A>  <B/>", 2),
    ],
)
def test_reines_xml_ein_oder_mehrere(text: str, anzahl: int) -> None:
    eingabe = lies_eingabe("t", text.encode("utf-8"))
    assert eingabe.format == FORMAT_XML
    assert len(eingabe.telegramme) == anzahl
    assert all(t.lesefehler == "" for t in eingabe.telegramme)


def test_fremdtext_zwischen_xml_wird_gemeldet() -> None:
    eingabe = lies_eingabe("t", b"<A/>\n12:00 Log-Zeile\n<B/>")
    assert len(eingabe.telegramme) == 2
    assert eingabe.hinweise == ["Text außerhalb von XML an 1 Stelle(n) ignoriert."]


def test_kaputtes_xml_wird_als_lesefehler_gemeldet() -> None:
    eingabe = lies_eingabe("t", b"<A><B></A>")
    assert len(eingabe.telegramme) == 1
    assert eingabe.telegramme[0].wurzel is None
    assert eingabe.telegramme[0].lesefehler


def test_entitaeten_werden_nicht_aufgeloest() -> None:
    boese = b'<?xml version="1.0"?><!DOCTYPE A [<!ENTITY x SYSTEM "file:///etc/passwd">]><A>&x;</A>'
    eingabe = lies_eingabe("t", boese)
    wurzel = eingabe.telegramme[0].wurzel
    assert wurzel is None or "root:" not in (wurzel.text or "")


@pytest.mark.parametrize(
    ("daten", "zeichensatz", "enthaelt"),
    [
        ("<A>RÜCK ß</A>".encode(), "UTF-8", "RÜCK ß"),
        (b"\xef\xbb\xbf<A>\xc3\x84</A>", "UTF-8 (BOM)", "Ä"),
        (
            '<?xml version="1.0" encoding="ISO-8859-15"?><A>€ Ü</A>'.encode("iso-8859-15"),
            "ISO-8859-15",
            "€ Ü",
        ),
        ("<A>Ölmühle</A>".encode("iso-8859-1"), "ISO-8859-1", "Ölmühle"),
    ],
)
def test_zeichensaetze(daten: bytes, zeichensatz: str, enthaelt: str) -> None:
    text, erkannt = dekodiere(daten)
    assert erkannt == zeichensatz
    assert enthaelt in text


@pytest.mark.parametrize("daten", [b"", b"   \n\r\n", b"nur Text ohne XML", b"Zeit;Wert\n1;2"])
def test_leer_oder_unbekannt(daten: bytes) -> None:
    with pytest.raises(EinleseFehler):
        lies_eingabe("t", daten)


@pytest.mark.parametrize(
    ("text", "erwartet"),
    [
        ("2026-12-07T08:46:22.552477013Z", "2026-12-07T08:46:22.552477+00:00"),
        ("2026-12-07T09:46:21+01:00", "2026-12-07T09:46:21+01:00"),
        ("", None),
        ("gestern", None),
    ],
)
def test_zeitstempel(text: str, erwartet: str | None) -> None:
    zeit = lies_zeit(text)
    assert (zeit.isoformat() if zeit else None) == erwartet


def test_nummerierung_chronologisch() -> None:
    telegramme = nummeriere([lies_eingabe("l", erzeuge_event_liste())])
    assert [t.nummer for t in telegramme] == list(range(1, TELEGRAMME_STANDARD + 1))
    zeiten = [t.zeit for t in telegramme]
    assert zeiten == sorted(zeiten)  # type: ignore[type-var]
    assert telegramme[0].art == "DatenBereitAnfrage"


@pytest.mark.parametrize(
    ("text", "erwartet"),
    [
        ("vollstÃ¤ndig", "vollständig"),
        ("Ã\x96lmÃ¼hle ÃŸ", "Ölmühle ÃŸ"),  # ungültige Folge bleibt stehen
        ("Ölmühle – ß", "Ölmühle – ß"),  # echtes ISO-8859-1/Unicode bleibt
        ("", ""),
    ],
)
def test_repariere_utf8(text: str, erwartet: str) -> None:
    assert repariere_utf8(text) == erwartet
