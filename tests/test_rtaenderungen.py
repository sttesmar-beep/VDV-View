"""RMV „Ausfälle/Zusatzfahrten“ (HAFAS Realtime Statistik, staType=canrt) lesen und abgleichen.

Nur künstliche Seiten im Aufbau der echten: `<div id="new">` mit Tabelle Datum/Fahrt/ID/Typ (Typ als
Code im title, 1 = Zusatzfahrt, 2 = Umleitung, 4/5 ohne Bezeichnung), `<div id="canceled">` mit
Tabelle Datum/Fahrt/ID/Provider. Mehrere IDs einer Zeile sind mit | getrennt.
"""

from __future__ import annotations

import html
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.test_fahrtregeln import csv_zeile, ist_fahrt
from tests.test_kommunikation import ortszeit_berlin
from tests.test_rtstatistik import DATUM, HALTE, SEITE, TAG_RMV, lade_hoch
from vdv_view.analyse import Analyse, analysiere
from vdv_view.app import erstelle_app
from vdv_view.konfiguration import lade_konfiguration
from vdv_view.pruefung import HINWEIS, WARNUNG
from vdv_view.rtaenderungen import AENDERUNGEN_ADRESSE, lies_aenderungen
from vdv_view.rtprobleme import RtProbleme
from vdv_view.rtstatistik import ADRESSE, RtFehler, lies_statistik
from vdv_view.schemas import SchemaVerzeichnis

__all__ = ["ortszeit_berlin"]


def neu(n: int, linie: str, kennungen: str, code: int, typ: str) -> str:
    ids = "|".join(f"{TAG_RMV}-{k}" for k in kennungen.split("|")) if kennungen else ""
    return (
        f'<tr class="color{n % 2 + 1}">\n<td class="first">{DATUM}</td>\n<td>\n'
        f'<a target="_blank" href="#" title="Nr. {n}">{html.escape(linie)}</a>\n</td>\n'
        f'<td class="sourceId">\n<div style="width:800px;" title="{ids}">\n{ids}\n</div>\n</td>\n'
        f'<td title="{code}">{typ}</td>\n</tr>\n'
    )


def ausfall(n: int, linie: str, kennung: str, provider: str = "Quelle & Co (rms)") -> str:
    return (
        f'<tr class="color{n % 2 + 1}">\n<td class="first">{DATUM}</td>\n<td>\n'
        f'<a target="_blank" href="#" title="Nr. {n}">{linie}</a>\n</td>\n'
        f'<td class="sourceId">\n<div style="width:800px;" title="{TAG_RMV}-{kennung}">\n'
        f"{TAG_RMV}-{kennung}\n</div>\n</td>\n<td>{html.escape(provider)}</td>\n</tr>\n"
    )


def aenderungen_seite(neue: list[str], ausfaelle: list[str], stand: str = f"10:05 {DATUM}") -> str:
    kopf = '<tbody><tr>\n<th class="firstCol">Datum</th>\n<th>Fahrt</th>\n<th>ID</th>\n'
    return (
        "<html><body><div>Anzahl der Meldungen (gesamt): <strong>1000</strong></div>"
        "<div>Anzahl der ungematchten Meldungen: <strong>3</strong> (0.30%)</div>"
        f"<div><strong>Zeitpunkt der Aufbereitung:</strong> {stand}</div>"
        '<div id="new" style="display:block;"><div class="tableCaption">Zusatzfahrten</div>'
        f'<table cellspacing="0" class="statoverview">{kopf}<th>Typ</th>\n</tr>\n'
        + "".join(neue)
        + "</tbody></table></div>"
        '<div id="canceled" style="display:block;"><div class="tableCaption">Ausfälle</div>'
        f'<table cellspacing="0" class="statoverview">{kopf}<th>Provider</th>\n</tr>\n'
        + "".join(ausfaelle)
        + "</tbody></table></div></body></html>"
    )


AENDERUNGEN = aenderungen_seite(
    [
        neu(0, "Bus L1", "1#L1#SRC", 2, "Umleitung"),
        neu(1, "Bus L1", "3#L1#SRC", 1, "Zusatzfahrt"),
        neu(2, "Bus L1", "7#L1#SRC|2#L1#SRC", 4, ""),  # zwei IDs, Typ ohne Bezeichnung
        neu(3, "Bus H", "", 2, "Umleitung"),  # ohne ID
    ],
    [ausfall(0, "Bus L1", "1#L1#SRC"), ausfall(1, "Bus X", "99#X#FREMD", "Fremd")],
)


def mitschnitt() -> bytes:
    """1#L1 normal, 2#L1 Zusatzfahrt, 3#L1 fällt aus (erst nicht, dann doch)."""
    zeilen = [
        csv_zeile("09:01", ist_fahrt(fahrt="1#L1", halte=HALTE)),
        csv_zeile(
            "09:02", ist_fahrt(fahrt="2#L1", halte=HALTE, extra="<Zusatzfahrt>true</Zusatzfahrt>")
        ),
        csv_zeile(
            "09:02", ist_fahrt(fahrt="3#L1", halte=HALTE, extra="<FaelltAus>false</FaelltAus>")
        ),
        csv_zeile(
            "09:03", ist_fahrt(fahrt="3#L1", halte=HALTE, extra="<FaelltAus>true</FaelltAus>")
        ),
    ]
    return "".join(zeilen).encode("utf-8")


def pruefe(tmp_path: Path, seite: str = AENDERUNGEN, daten: bytes | None = None) -> Analyse:
    return analysiere(
        [("m.csv", daten or mitschnitt())],
        SchemaVerzeichnis(tmp_path),
        rt_aenderungen=lies_aenderungen(seite, AENDERUNGEN_ADRESSE),
    )


def r_befunde(analyse: Analyse) -> list[tuple[str, str, str]]:
    return sorted((b.regel, b.schwere, b.text) for b in analyse.befunde if b.regel in ("R5", "R6"))


def test_lies_aenderungen() -> None:
    seite = lies_aenderungen(AENDERUNGEN, AENDERUNGEN_ADRESSE)
    assert seite.stand == datetime(2026, 1, 15, 10, 5).astimezone()
    assert (seite.meldungen, seite.ungematcht) == (1000, 3)
    assert [(a.art, a.linie, [k[1] for k in a.kennungen]) for a in seite.neu] == [
        ("Umleitung", "Bus L1", ["1#L1#SRC"]),
        ("Zusatzfahrt", "Bus L1", ["3#L1#SRC"]),
        ("Typ 4 (ohne Bezeichnung)", "Bus L1", ["7#L1#SRC", "2#L1#SRC"]),
        ("Umleitung", "Bus H", []),
    ]
    assert [(a.art, a.provider) for a in seite.ausfaelle] == [
        ("Ausfall", "Quelle & Co (rms)"),
        ("Ausfall", "Fremd"),
    ]


def test_seite_ohne_tabellen() -> None:
    with pytest.raises(RtFehler, match="keine Ausfälle/Zusatzfahrten"):
        lies_aenderungen("<html>Wartung</html>", AENDERUNGEN_ADRESSE)


def test_r5_r6_und_kennzeichen(tmp_path: Path) -> None:
    analyse = pruefe(tmp_path)
    assert r_befunde(analyse) == [
        ("R5", WARNUNG, "Fahrt fällt laut Mitschnitt aus, bei der RMV aber nicht: 3#L1"),
        (
            "R5",
            WARNUNG,
            "RMV meldet die Fahrt als Ausfall, im Mitschnitt fällt sie nicht aus: 1#L1",
        ),
        ("R6", HINWEIS, "RMV führt die Fahrt als Zusatzfahrt, im Mitschnitt ist sie keine: 3#L1"),
        ("R6", HINWEIS, "Zusatzfahrt laut Mitschnitt, bei der RMV aber nicht: 2#L1"),
    ]
    a = analyse.rt_aenderungen
    assert a is not None
    kennzeichen = {f.fahrt: a.je_fahrt.get(f.schluessel, ()) for f in analyse.fahrten}
    assert kennzeichen == {
        "1#L1": ("Ausfall", "Umleitung"),
        "2#L1": ("Typ 4 (ohne Bezeichnung)",),
        "3#L1": ("Zusatzfahrt",),
    }
    assert a.info == (
        "Stand 15.01.2026 10:05: 2 Ausfälle, 4 neue Fahrten (2 Umleitungen, 1 Zusatzfahrt, "
        "1 Typ 4 (ohne Bezeichnung)); Quelle SRC: 1 Ausfall, 3 neue Fahrten; 3 Fahrten im "
        "Mitschnitt betroffen – 2 Abweichungen beim Ausfall, 2 bei Zusatzfahrten"
    )
    r5 = next(b for b in analyse.befunde if b.text.endswith("3#L1") and b.regel == "R5")
    assert r5 in analyse.fahrten[2].befunde and r5.telegramm == 4  # letzte Meldung vor dem Stand


def test_stand_ausserhalb_des_mitschnitts(tmp_path: Path) -> None:
    analyse = pruefe(
        tmp_path,
        aenderungen_seite(
            [neu(0, "Bus L1", "1#L1#SRC", 2, "Umleitung")],
            [ausfall(0, "Bus L1", "1#L1#SRC")],
            stand=f"13:00 {DATUM}",
        ),
    )
    assert r_befunde(analyse) == []
    assert analyse.rt_aenderungen is not None
    assert analyse.rt_aenderungen.info.endswith(
        "Stand liegt außerhalb des Mitschnitts – Ausfall und Zusatzfahrt nicht bewertet"
    )
    assert analyse.rt_aenderungen.je_fahrt  # Kennzeichen trotzdem


def test_ohne_treffer(tmp_path: Path) -> None:
    analyse = pruefe(tmp_path, aenderungen_seite([], [ausfall(0, "Bus X", "99#X#FREMD")]))
    assert r_befunde(analyse) == []
    assert analyse.rt_aenderungen is not None
    assert analyse.rt_aenderungen.info.endswith("keine Fahrt des Mitschnitts betroffen")


def test_oberflaeche_zeigt_kennzeichen(tmp_path: Path) -> None:
    def ohne_probleme() -> RtProbleme:
        raise RtFehler("nicht abgerufen")

    client = TestClient(
        erstelle_app(
            lade_konfiguration(),
            rt_holen=lambda: lies_statistik(SEITE, ADRESSE),
            rt_probleme_holen=ohne_probleme,
            rt_aenderungen_holen=lambda: lies_aenderungen(AENDERUNGEN, AENDERUNGEN_ADRESSE),
        )
    )
    alt = lade_hoch(client)
    ziel = client.post(alt + "/rtstatistik", follow_redirects=False).headers["location"]
    seite = client.get(ziel.split("#")[0]).text
    kachel = seite.split('<span class="name">Ausfälle/Zusatzfahrten</span>')[1].split("</div>")[0]
    assert '<p class="info">Stand 15.01.2026 10:05: 2 Ausfälle' in kachel
    assert '<span class="marke-schwere warnung">RMV: Ausfall</span>' in seite
    assert '<span class="marke-schwere hinweis">RMV: Umleitung</span>' in seite
    fahrt = client.get(ziel.split("#")[0] + "/fahrt/1").text
    assert "RMV: Umleitung" in fahrt


def test_gleicher_bezeichner_bei_fremder_quelle(tmp_path: Path) -> None:
    """RMS-Bezeichner gibt es bei mehreren Lieferanten: Quelle mit wenigen Treffern zählt nicht."""
    seite = aenderungen_seite(
        [neu(i, "Bus L1", f"{i}#L1#SRC", 2, "Umleitung") for i in (1, 2, 3)],
        [ausfall(0, "Bus L1", "1#L1#ANDERE", "Andere")],
    )
    analyse = pruefe(tmp_path, seite)
    assert analyse.rt_aenderungen is not None
    assert analyse.rt_aenderungen.quellen == ["SRC"]
    assert all(k == ("Umleitung",) for k in analyse.rt_aenderungen.je_fahrt.values())
    assert not [b for b in analyse.befunde if "als Ausfall" in b.text]
