"""Werkzeug-Ereignisse nach Linie gruppieren, Gleiches zusammenfassen, Abo-Störungen bündeln."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from tests.test_fahrtregeln import csv_zeile, halt, ist_fahrt
from tests.test_kommunikation import ortszeit_berlin
from tests.test_werkzeug import TAG, werkzeug_zeile
from vdv_view.analyse import Analyse, analysiere
from vdv_view.perlenschnur import baue_perlenschnur
from vdv_view.pruefung import HINWEIS, WARNUNG
from vdv_view.schemas import SchemaVerzeichnis

__all__ = ["ortszeit_berlin"]
NAME = "Groß-Gerau \"Süd\" 50% & Co; 'x'"


def halt_fehler(*verweise: str) -> str:
    return (
        "=== ERROR SUMMARY ===STOP_POINT: 1 unique error=== STOP_POINT ERRORS ===Missing "
        "stop_point: 'compoundStopId: {'stopId':H9, 'areaId':null}' (referenced by: "
        f"{', '.join(verweise)})"
    )


LINIE_FEHLER = (
    "=== ERROR SUMMARY ===PUBLISHED_LINE_NAME: 1 unique error=== PUBLISHED_LINE_NAME ERRORS ==="
    "Missing published_line_name: 'L7' (referenced by: 2026-01-15-9#9#X_#1)"
)


def inhalt(zeile: int) -> str:
    return f'VDVVersion: V2.3fLine {zeile}: cvc-x: Ungültiger Content.<?xml version="1.0"?><A/>'


def fahrt(nummer: str, linie: str) -> str:
    h9 = halt("H9", "10:05").replace(
        "</HaltID>", f"</HaltID><HaltestellenName>{NAME.replace('&', '&amp;')}</HaltestellenName>"
    )
    return ist_fahrt(fahrt=nummer, linie=linie, halte=halt("A", "10:00") + h9)


def mitschnitt() -> bytes:
    zeilen = [
        csv_zeile("07:59", fahrt("1#L1", "L1")),  # Telegramm 1
        csv_zeile("08:00", fahrt("2#L2", "L2")),  # Telegramm 2
        werkzeug_zeile("08:01", "MAPPING_ERROR", halt_fehler(f"1#L1-{TAG}")),
        werkzeug_zeile("08:02", "MAPPING_ERROR", halt_fehler(f"1#L1-{TAG}")),
        werkzeug_zeile("08:03", "MAPPING_ERROR", halt_fehler(f"1#L1-{TAG}", f"2#L2-{TAG}")),
        werkzeug_zeile("08:04", "MAPPING_ERROR", halt_fehler(f"9#L9-{TAG}")),  # Fahrt unbekannt
        werkzeug_zeile("08:05", "MAPPING_ERROR", LINIE_FEHLER),
        werkzeug_zeile("08:06", "CONTENT_ERROR", inhalt(176)),
        werkzeug_zeile("08:07", "CONTENT_ERROR", inhalt(158)),
        # Störung 1: Abo-Fehler, Neustart des Partners, Neuanmeldung 15 s später
        werkzeug_zeile("09:00", "SUBSCRIPTION_FAILURE"),
        werkzeug_zeile(
            "09:00",
            "SUBSCRIPTION_STATUS_MSG",
            "<#*#*><###T>K<(((>'''<###V>all_subscriptions_cancelled'''<)))>",
        ),
        werkzeug_zeile(
            "09:00",
            "SYSTEM_LOG",
            "Bisheriger StartDienstZst: 15.01.2026 06:38+01:00Neuer StartDienstZst: 15.01.2026 "
            "10:00+01:00",
        ),
        werkzeug_zeile("09:01", "SUBSCRIPTION_STATUS_MSG"),
        # Störung 2 (nach > 2 min Pause): nur Dienst-Neustart
        werkzeug_zeile("09:30", "SERVICE_START_STOP_MSG"),
        # Abo-Ereignis ohne Fehler
        werkzeug_zeile("10:00", "SYSTEM_LOG", "Akzeptiere Anfrage ohne DatenGueltigBis."),
        csv_zeile("10:10", fahrt("1#L1", "L1")),
    ]
    return "".join(zeilen).encode("utf-8")


def uhr(zeit: datetime | None, muster: str = "%H:%M") -> str:
    assert zeit is not None
    return zeit.astimezone().strftime(muster)


def pruefe() -> Analyse:
    return analysiere([("m.csv", mitschnitt())], SchemaVerzeichnis(Path("/nicht/da")))


def test_gruppen_nach_linie_und_abo() -> None:
    gruppen = pruefe().werkzeug_gruppen
    assert [(g.titel, g.anzahl) for g in gruppen] == [
        ("Abo und Verbindung", 6),
        ("Linie L1", 3),
        ("Linie L2", 1),
        ("Linie L7", 1),
        ("Linie unbekannt", 1),
        ("Inhaltsfehler (Schemaprüfung des Werkzeugs)", 2),
    ]


def test_gleiche_zuordnungsfehler_eine_zeile() -> None:
    gruppen = {g.titel: g for g in pruefe().werkzeug_gruppen}
    (zeile,) = gruppen["Linie L1"].zeilen
    assert zeile.text == f"Halt H9 ({NAME}) nicht zugeordnet"
    assert (zeile.art, zeile.fehler, zeile.anzahl) == ("Zuordnungsfehler", True, 3)
    assert [uhr(zeile.erste), uhr(zeile.letzte)] == [
        "09:01",
        "09:03",
    ]
    assert zeile.fahrten == [("1#L1", 1)]  # (Fahrt, Nummer der Fahrtseite)
    assert gruppen["Linie L2"].zeilen[0].fahrten == [("2#L2", 2)]
    (l7,) = gruppen["Linie L7"].zeilen
    assert (l7.text, l7.fahrten) == ("Linienname L7 nicht zugeordnet", [("2026-01-15-9#9#X_#1", 0)])
    assert gruppen["Linie unbekannt"].zeilen[0].fahrten == [(f"9#L9-{TAG}", 0)]
    (schema,) = gruppen["Inhaltsfehler (Schemaprüfung des Werkzeugs)"].zeilen
    assert schema.text == "Schemafehler laut Werkzeug (V2.3f): Ungültiger Content."
    assert schema.anzahl == 2


def test_abo_stoerungen_gebuendelt() -> None:
    zeilen = {g.titel: g for g in pruefe().werkzeug_gruppen}["Abo und Verbindung"].zeilen
    assert [(z.art, z.fehler, z.anzahl) for z in zeilen] == [
        ("Abo-Störung", True, 4),
        ("Abo-Störung", True, 1),
        ("Abo-Ereignis", False, 1),
    ]
    assert zeilen[0].text == (
        "AUS: Abo-Fehler 1×, Abo-Status 2×, Systemprotokoll 1× – alle Abos gekündigt; "
        "Partner neu gestartet: StartDienstZst 15.01.2026 06:38 → 15.01.2026 10:00"
    )
    assert [uhr(zeilen[0].erste, "%H:%M:%S"), uhr(zeilen[0].letzte, "%H:%M:%S")] == [
        "10:00:00",
        "10:01:00",
    ]
    assert zeilen[1].text == "AUS: Dienst gestoppt/gestartet 1×"
    assert zeilen[2].text == "AUS: Systemprotokoll 1× – Akzeptiere Anfrage ohne DatenGueltigBis."


def test_stoerungen_als_linien_in_der_zeitleiste() -> None:
    z = pruefe().zeitleiste
    assert z is not None
    texte = [text for _, text in z.neustarts]
    assert [t.split(":")[0] for t in texte] == ["Abo-Störung AUS um 10", "Abo-Störung AUS um 10"]
    assert texte[0].startswith("Abo-Störung AUS um 10:00:00 (bis 10:01:00): Abo-Fehler 1×")
    assert texte[1] == "Abo-Störung AUS um 10:30:00: Dienst gestoppt/gestartet 1×"


def befunde(analyse: Analyse, regel: str) -> list[tuple[str, str, int]]:
    return [(b.schwere, b.text, b.telegramm) for b in analyse.befunde if b.regel == regel]


def test_w1_zuordnungsfehler_je_fahrt_am_halt() -> None:
    analyse = pruefe()
    ursache = "Stammdaten der Drehscheibe ergänzen oder Lieferung prüfen"
    halt_text = f"Halt H9 ({NAME}) in der Datendrehscheibe nicht zugeordnet – {ursache}"
    w1 = befunde(analyse, "W1")
    assert w1 == [
        (WARNUNG, halt_text, 1),  # Fahrt 1#L1: Telegramm 1, einmal trotz drei Meldungen
        (WARNUNG, halt_text, 2),  # Fahrt 2#L2
        (WARNUNG, halt_text, 2),  # Fahrt unbekannt: letztes Telegramm davor
        (WARNUNG, f"Linienname L7 in der Datendrehscheibe nicht zugeordnet – {ursache}", 2),
    ]
    eins, zwei = analyse.fahrten
    assert [b.regel for b in eins.befunde if b.regel == "W1"] == ["W1"]
    h9 = baue_perlenschnur(eins, analyse.telegramme, analyse.namen).halte[1]
    assert h9.halt_id == "H9" and [b.regel for b in h9.befunde] == ["W1"]  # am Halt
    gruppe = next(g for g in analyse.gruppen if g.text == halt_text)
    assert gruppe.anzahl == 3


def test_w2_abo_stoerungen() -> None:
    w2 = befunde(pruefe(), "W2")
    assert [(s, t.split(":")[0], n) for s, t, n in w2] == [
        (WARNUNG, "Abo-Störung AUS um 10", 2),
        (WARNUNG, "Abo-Störung AUS um 10", 2),
    ]
    assert w2[0][1].startswith("Abo-Störung AUS um 10:00:00 (bis 10:01:00): Abo-Fehler 1×")
    assert w2[1][1] == "Abo-Störung AUS um 10:30:00: Dienst gestoppt/gestartet 1×"


def test_w3_inhaltsfehler_je_meldung() -> None:
    w3 = befunde(pruefe(), "W3")
    assert w3 == [(HINWEIS, "Schemafehler laut Werkzeug (V2.3f): Ungültiger Content.", 2)] * 2


def test_ohne_werkzeug_keine_w_befunde() -> None:
    xml = fahrt("1#L1", "L1")
    analyse = analysiere(
        [("m.csv", csv_zeile("08:00", xml).encode("utf-8"))], SchemaVerzeichnis(Path("/nicht/da"))
    )
    assert not [b for b in analyse.befunde if b.regel.startswith("W")]


def test_stoerungen_je_dienst_getrennt() -> None:
    inhalt = (
        csv_zeile("08:00", fahrt("1#L1", "L1"))
        + werkzeug_zeile("09:00", "SUBSCRIPTION_FAILURE", dienst="AUSREF")
        + werkzeug_zeile("09:00", "SUBSCRIPTION_FAILURE")
        + werkzeug_zeile("09:01", "SYSTEM_LOG", dienst="AUSREF")
    ).encode("utf-8")
    analyse = analysiere([("m.csv", inhalt)], SchemaVerzeichnis(Path("/nicht/da")))
    assert [t.split(" um ")[0] for _, t, _ in befunde(analyse, "W2")] == [
        "Abo-Störung AUS",
        "Abo-Störung AUSREF",
    ]
    assert [(z.text, z.anzahl) for z in analyse.werkzeug_gruppen[0].zeilen] == [
        ("AUS: Abo-Fehler 1×", 1),
        ("AUSREF: Abo-Fehler 1×, Systemprotokoll 1×", 2),
    ]
