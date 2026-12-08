"""Übersetzung der Meldungen des Überwachungswerkzeugs (künstliche Texte in dessen Format)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from vdv_view.einlesen import Werkzeugereignis
from vdv_view.werkzeug import (
    art_name,
    fasse_zusammen,
    inhaltsfehler_kern,
    uebersetze,
    zuordnungsfehler,
)

HALT = (
    "=== ERROR SUMMARY ===STOP_POINT: 1 unique error=== STOP_POINT ERRORS ===Missing stop_point: "
    "'compoundStopId: {'stopId':4711, 'areaId':null, 'trackId':null, 'suggestedTypeForConversion':"
    " HaltestellenID, 'derivedFromClassicVersion':true}' (referenced by: 1#2#3-2026-01-15)"
)
LINIEN = (
    "=== ERROR SUMMARY ===PUBLISHED_LINE_NAME: 2 unique errors=== PUBLISHED_LINE_NAME ERRORS ==="
    "Missing published_line_name: '52' (referenced by: 2026-01-15-18#491#X_#1)"
    "Missing published_line_name: 'S 1' (referenced by: A#1-2026-01-15, B#2-2026-01-15)"
)
STATUS = (
    "<#*#*><###T>S<(((><(((>''''''<)))><,,,><###T>KV<(((><###T>K<(((>'''<###V>"
    "subscription_producer_has_no_subscription'''<)))><,,,><###T>Q<(((>'''Lieferant & Co'''<)))>"
    "<,,,><###T>U<(((>''''''<)))><)))><)))>"
)


def ereignis(art: str, text: str = "") -> Werkzeugereignis:
    zeit = datetime(2026, 1, 15, 9, 0, tzinfo=UTC)
    return Werkzeugereignis("m.csv", 1, zeit, "", art, "System", "AUS", "INCOMING", text)


def test_art_namen_deutsch_unbekannte_bleiben() -> None:
    assert art_name("MAPPING_ERROR") == "Zuordnungsfehler"
    assert art_name("SUBSCRIPTION_FAILURE") == "Abo-Fehler"
    assert art_name("SUBSCRIPTION_STATUS_MSG") == "Abo-Status"
    assert art_name("CONNECTION_ERROR") == "Verbindungsfehler"
    assert art_name("PERFORMANCE_ERROR") == "Zeitüberschreitung"
    assert art_name("SERVICE_START_STOP_MSG") == "Dienst gestoppt/gestartet"
    assert art_name("SYSTEM_LOG") == "Systemprotokoll"
    assert art_name("CONTENT_ERROR") == "Inhaltsfehler"
    assert art_name("NEU_ART") == "NEU_ART"


def test_zuordnungsfehler_zerlegen() -> None:
    assert zuordnungsfehler(HALT) == [("Halt", "4711", ("1#2#3-2026-01-15",))]
    assert zuordnungsfehler(LINIEN) == [
        ("Linie", "52", ("2026-01-15-18#491#X_#1",)),
        ("Linie", "S 1", ("A#1-2026-01-15", "B#2-2026-01-15")),
    ]
    assert zuordnungsfehler("etwas anderes") == []


@pytest.mark.parametrize(
    ("art", "text", "deutsch"),
    [
        ("MAPPING_ERROR", HALT, "Halt 4711 nicht zugeordnet (Fahrt 1#2#3-2026-01-15)"),
        (
            "MAPPING_ERROR",
            LINIEN,
            "Linienname 52 nicht zugeordnet (Fahrt 2026-01-15-18#491#X_#1); Linienname S 1 nicht "
            "zugeordnet (Fahrten A#1-2026-01-15, B#2-2026-01-15)",
        ),
        (
            "SUBSCRIPTION_STATUS_MSG",
            "<#*#*><###T>K<(((>'''<###V>all_subscriptions_cancelled'''<)))>",
            "alle Abos gekündigt",
        ),
        ("SUBSCRIPTION_STATUS_MSG", STATUS, "Lieferant hat kein Abo: Lieferant & Co"),
        (
            "SUBSCRIPTION_STATUS_MSG",
            "<#*#*><###T>K<(((>'''<###V>ganz_neuer_status'''<)))>",
            "ganz neuer status",
        ),
        (
            "SYSTEM_LOG",
            "Bisheriger StartDienstZst: 15.01.2026 06:38+01:00Neuer StartDienstZst: 15.01.2026 "
            "17:05+01:00Zeitpunkt frühester AboAntwort: 15.01.2026 06:40+01:00",
            "Partner neu gestartet: StartDienstZst 15.01.2026 06:38 → 15.01.2026 17:05 "
            "(früheste Abo-Antwort 15.01.2026 06:40)",
        ),
        (
            "CONNECTION_ERROR",
            "A request failed. More information about the request:Request URL: "
            "https://partner.example/aus/datenbereit.xml/Error message: Timeout connecting to "
            "[/partner.example:80]The error signals that an error occurred …",
            "Anfrage fehlgeschlagen: Zeitüberschreitung beim Verbindungsaufbau zu "
            "partner.example:80 (https://partner.example/aus/datenbereit.xml)",
        ),
        ("PERFORMANCE_ERROR", "Status: FAILED", "Status: fehlgeschlagen"),
        (
            "CONTENT_ERROR",
            "VDVVersion: V2.3fLine 176: cvc-complex-type.2.4.a: Ungültiger Content wurde beginnend "
            "mit Element 'X' gefunden.<?xml version=\"1.0\"?><A/>",
            "Schemafehler laut Werkzeug (V2.3f), Zeile 176: Ungültiger Content wurde beginnend "
            "mit Element 'X' gefunden.",
        ),
        (
            "SYSTEM_LOG",
            "Akzeptiere Anfrage ohne DatenGueltigBis.",
            "Akzeptiere Anfrage ohne DatenGueltigBis.",
        ),
        (
            "SYSTEM_LOG",
            'Anfang des Logs für Abo 9:Vorliegende Konfiguration:AbnehmerAZBID "de:1:2"Lieferant '
            '"Gen"AbnehmerAZBID "de:3"Lieferant "Gen"',
            'Protokoll für Abo 9 – Konfiguration: AbnehmerAZBID "de:1:2", Lieferant "Gen", '
            'AbnehmerAZBID "de:3", Lieferant "Gen"',
        ),
        ("SYSTEM_LOG", "", ""),
    ],
)
def test_uebersetze(art: str, text: str, deutsch: str) -> None:
    assert uebersetze(ereignis(art, text)) == deutsch


def test_inhaltsfehler_mit_mehreren_stellen() -> None:
    meldung = "cvc-complex-type.2.4.a: Ungültiger Content bei 'X'. '{A, B}' wird erwartet."
    text = (
        f"VDVVersion: V2.3fLine 176: {meldung}Line 291: {meldung}Line 300: cvc-y: Anderes."
        '<?xml version="1.0"?><A/>'
    )
    assert uebersetze(ereignis("CONTENT_ERROR", text)) == (
        "Schemafehler laut Werkzeug (V2.3f), Zeile 176, 291: Ungültiger Content bei 'X'. "
        "'{A, B}' wird erwartet.; Zeile 300: Anderes."
    )
    assert inhaltsfehler_kern(ereignis("CONTENT_ERROR", text)) == (
        "Schemafehler laut Werkzeug (V2.3f): Ungültiger Content bei 'X'. '{A, B}' wird erwartet.; "
        "Anderes."
    )


def test_unlesbarer_status_leer_original_bleibt() -> None:
    e = ereignis("SUBSCRIPTION_STATUS_MSG", "<#*#*><###T>S<(((>")
    assert uebersetze(e) == ""
    assert e.text == "<#*#*><###T>S<(((>"


def test_unbekannter_zuordnungsfehler_geht_nicht_verloren() -> None:
    fremd = "=SUMME(A1:A2); 'neues' Format – Ümlaut"
    gruppen = fasse_zusammen([ereignis("MAPPING_ERROR", fremd)] * 2, [], {})
    assert [
        (g.titel, [(z.art, z.text, z.anzahl, z.fehler) for z in g.zeilen]) for g in gruppen
    ] == [("Sonstige", [("Zuordnungsfehler", fremd, 2, True)])]
