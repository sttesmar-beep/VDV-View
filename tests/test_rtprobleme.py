"""RMV „Nicht gefundene Fahrten“ (HAFAS Realtime Statistik, staType=trouble) lesen und abgleichen.

Nur künstliche Seiten im Aufbau der echten: Tabelle `troubleTrain`, je Fahrt eine Zeile `ROW_n` und
eine Detailzeile `ROW_n_details` mit den Rohzeilen; die Problemzeile ist rot (`color:#ff0000`).
"""

from __future__ import annotations

import html
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.test_kommunikation import ortszeit_berlin
from tests.test_rtstatistik import DATUM, SEITE, TAG_RMV, lade_hoch, mitschnitt
from vdv_view.analyse import Analyse, analysiere
from vdv_view.app import erstelle_app
from vdv_view.konfiguration import lade_konfiguration
from vdv_view.pruefung import HINWEIS, WARNUNG
from vdv_view.rtprobleme import PROBLEME_ADRESSE, lies_probleme
from vdv_view.rtstatistik import ADRESSE, RtFehler, RtStatistik, lies_statistik
from vdv_view.schemas import SchemaVerzeichnis

__all__ = ["ortszeit_berlin"]

KONVERT = "Nichts zugewiesen: Rohdaten nicht konvertierbar."
PASST = "Nichts zugewiesen: Daten passen nicht zu Fahrt."
QUELLE = "Gäßler & Söhne (rms) 9"


def roh(text: str, rot: bool = False, anmerkung: str = "") -> str:
    farbe = "color:#ff0000;" if rot else ""
    hinweis = anmerkung or "&nbsp;"
    return (
        f'<div class="datarow_border"><pre style="margin:0px;{farbe}float:left;width:500px;">'
        f"{html.escape(text, quote=False)}          \n</pre>"
        f'<span style="float:left;{farbe}width:200px;">{hinweis}</span></div>\n'
    )


def problem(
    n: int,
    kennung: str,
    zeilen: list[str],
    quelle: str = QUELLE,
    gematcht: bool = False,
    zeit: str = "10:04",
    meldung: str = KONVERT,
) -> str:
    return (
        f'<tr class="color2" id="ROW_{n}">\n<td>\n</td>\n'
        f'<td class="trainId">\n<div title="{TAG_RMV}-{kennung}">\n'
        f"{TAG_RMV}-{kennung}\n</div>\n</td>\n"
        f'<td class="sourceId">\n<div title="{html.escape(quelle)}">\n'
        f"{html.escape(quelle)}\n</div>\n"
        f'</td>\n<td class="status">\n<span class="matchIcon{int(gematcht)}">'
        f"{'i' if gematcht else 'x'}</span>\n</td>\n<td>\n{zeit} {DATUM}\n</td>\n"
        f"<td>\n{html.escape(meldung)}\n</td>\n<td>\n{DATUM}\n</td>\n"
        f'<td style="min-width:70px;">\n<a id="ROW_{n}_show">Details</a>\n</td>\n</tr>\n'
        f'<tr class="color2 troubledetails hide" id="ROW_{n}_details">\n<td colspan="8">\n'
        + "".join(zeilen)
        + "</td>\n</tr>\n"
    )


def probleme_seite(*zeilen: str, stand: str = f"10:06 {DATUM}") -> str:
    return (
        "<html><body><div>Anzahl der Fahrten mit &quot;Matching&quot;-Problem: "
        f'<span id="trouble_cm"><strong>{len(zeilen)}</strong></span></div>'
        "<div>Anzahl der Fahrten, die trotz Problem(en) gematcht wurden: "
        '<span id="trouble_cmj"><strong>1</strong> ( 25.00 %)</span></div>'
        f"<div><strong>Zeitpunkt der Aufbereitung:</strong> {stand}</div>"
        '<table class="troubleTrain statoverview stat_delaylist" cellspacing="0"><tbody><tr>'
        "<th>Fahrt</th><th>ID</th><th>Quelle</th><th>Status</th></tr>\n"
        + "".join(zeilen)
        + "</tbody></table></body></html>"
    )


def kopf(kennung: str) -> list[str]:
    return [roh('*ZC "L1"'), roh(f"*ID {TAG_RMV}-{kennung}"), roh('*G "Bus"'), roh('*L "L1"')]


PROBLEME = probleme_seite(
    problem(  # nicht zugeordnet, Halt 17519 Gleis 2 rot → R3 Warnung, R4
        0,
        "1#L1#SRC",
        kopf("1#L1#SRC")
        + [
            roh("003017518  01000  01000  01001  01001"),
            roh("*GL 003017518 1        1         01000  01000"),
            roh("003017519  01010  01010  01011  01011", rot=True),
            roh("*GL 003017519 2        2         01010  01010", rot=True),
        ],
    ),
    problem(  # zugeordnet trotz Problem, Gattung rot → R3 Hinweis, kein R4
        1,
        "2#L1#SRC",
        [roh('*ZC "L1"'), roh('*G "TD"', rot=True, anmerkung="Daten nicht konvertierbar")]
        + [roh("003017518  01000  01000")],
        gematcht=True,
        meldung=PASST,
    ),
    problem(  # Quelle des Mitschnitts, Fahrt fehlt dort: nur Übersicht
        2,
        "4#L1#SRC",
        kopf("4#L1#SRC") + [roh("003017519  01030  01030", rot=True)],
    ),
    problem(3, "99#X#FREMD", kopf("99#X#FREMD"), quelle="Fremd 12"),  # fremde Quelle
)


def pruefe(
    tmp_path: Path, probleme: str = PROBLEME, statistik: RtStatistik | None = None
) -> Analyse:
    return analysiere(
        [("m.csv", mitschnitt())],
        SchemaVerzeichnis(tmp_path),
        rt=statistik,
        rt_probleme=lies_probleme(probleme, PROBLEME_ADRESSE),
    )


def r_befunde(analyse: Analyse) -> list[tuple[str, str, str]]:
    return sorted((b.regel, b.schwere, b.text) for b in analyse.befunde if b.regel in ("R3", "R4"))


R3_NICHT = (
    "RMV ordnet die Fahrt nicht zu: 1#L1 – „Nichts zugewiesen: Rohdaten nicht konvertierbar.“ "
    "(letztes Problem 10:04)"
)
R3_TROTZDEM = (
    "RMV-Zuordnungsproblem, Fahrt inzwischen zugeordnet: 2#L1 – „Nichts zugewiesen: Daten "
    "passen nicht zu Fahrt.“ (letztes Problem 10:04)"
)
R4 = "RMV kann Halt 003017519 (Gleis 2) nicht umschlüsseln: de:06533:17519:1:1"


def test_lies_probleme() -> None:
    seite = lies_probleme(PROBLEME, PROBLEME_ADRESSE)
    assert (seite.anzahl, seite.trotzdem) == (4, 1)
    assert seite.stand == datetime(2026, 1, 15, 10, 6).astimezone()
    erstes = seite.probleme[0]
    assert (erstes.tag, erstes.rest, erstes.quelle, erstes.gematcht) == (
        TAG_RMV,
        "1#L1#SRC",
        QUELLE,
        False,
    )
    assert erstes.zeit == datetime(2026, 1, 15, 10, 4).astimezone()
    assert (erstes.meldung, erstes.linie) == (KONVERT, "L1")
    assert [(h.halt_nr, h.gleis, h.zeit) for h in erstes.halte] == [
        ("003017519", "2", datetime(2026, 1, 15, 10, 10).astimezone())
    ]
    zweites = seite.probleme[1]
    assert zweites.gematcht and zweites.halte == []
    assert [(z.text, z.anmerkung) for z in zweites.zeilen if z.markiert] == [
        ('*G "TD"', "Daten nicht konvertierbar")
    ]


def test_seite_ohne_tabelle() -> None:
    with pytest.raises(RtFehler, match="keine Liste der nicht gefundenen Fahrten"):
        lies_probleme("<html>Wartung</html>", PROBLEME_ADRESSE)


def test_r3_r4_und_uebersicht(tmp_path: Path) -> None:
    analyse = pruefe(tmp_path)
    assert r_befunde(analyse) == [
        ("R3", HINWEIS, R3_TROTZDEM),
        ("R3", WARNUNG, R3_NICHT),
        ("R4", WARNUNG, R4),
    ]
    r4 = next(b for b in analyse.befunde if b.regel == "R4")
    assert (r4.objekt_typ, r4.objekt) == ("Halt", "de:06533:17519:1:1")
    assert r4 in analyse.fahrten[0].befunde
    assert any(z.regel == "R4" and z.fahrten == 1 for z in analyse.objekt_probleme)
    p = analyse.rt_probleme
    assert p is not None
    # nicht zugeordnete zuerst
    assert [e.problem.rest for e in p.eigene_eintraege] == ["1#L1#SRC", "4#L1#SRC", "2#L1#SRC"]
    assert [e.fahrt_seite for e in p.eigene_eintraege] == [1, None, 2]
    # alle Probleme bleiben sichtbar, fremde Quellen zuletzt
    assert [(e.problem.rest, e.eigen, e.quelle_id) for e in p.eintraege][-1] == (
        "99#X#FREMD",
        False,
        "FREMD",
    )
    assert p.quellen_auswahl == [("FREMD", "Fremd 12"), ("SRC", QUELLE)]
    assert [(h.halt_nr, h.gleise, h.fahrten, h.halt_id, h.quellen) for h in p.halte] == [
        ("003017519", ("2",), 2, "de:06533:17519:1:1", ("SRC",))
    ]
    assert p.info == (
        "Stand 15.01.2026 10:06: 4 Fahrten mit Zuordnungsproblem, davon 3 der Quelle SRC "
        "(2 nicht zugeordnet), 2 im Mitschnitt"
    )


def test_quelle_aus_der_verspaetungsseite(tmp_path: Path) -> None:
    """Mit der Verspätungsseite gelten deren Quellen, auch ohne Treffer bei den Problemen."""
    nur_fehlende = probleme_seite(problem(0, "4#L1#SRC", kopf("4#L1#SRC")))
    analyse = pruefe(tmp_path, nur_fehlende, lies_statistik(SEITE, ADRESSE))
    assert analyse.rt_probleme is not None
    assert [e.problem.rest for e in analyse.rt_probleme.eigene_eintraege] == ["4#L1#SRC"]
    assert r_befunde(analyse) == []


def test_ohne_treffer(tmp_path: Path) -> None:
    analyse = pruefe(tmp_path, probleme_seite(problem(0, "99#X#FREMD", [], quelle="Fremd")))
    assert analyse.rt_probleme is not None and analyse.rt_probleme.eigene_eintraege == []
    assert len(analyse.rt_probleme.eintraege) == 1  # trotzdem sichtbar
    assert analyse.rt_probleme.info.endswith("keine davon betrifft den Mitschnitt")


def test_oberflaeche_holt_beide_seiten(tmp_path: Path) -> None:
    client = TestClient(
        erstelle_app(
            lade_konfiguration(),
            rt_holen=lambda: lies_statistik(SEITE, ADRESSE),
            rt_probleme_holen=lambda: lies_probleme(PROBLEME, PROBLEME_ADRESSE),
        )
    )
    alt = lade_hoch(client)
    ziel = client.post(alt + "/rtstatistik", follow_redirects=False).headers["location"]
    seite = client.get(ziel.split("#")[0]).text
    assert "Bei der RMV nicht zugeordnet" in seite
    assert "Gäßler &amp; Söhne (rms) 9" in seite
    assert '<span class="rot">003017519  01010  01010  01011  01011</span>' in seite
    assert "RMV kann Halt 003017519 (Gleis 2) nicht umschlüsseln" in seite


def test_oberflaeche_eine_seite_fehlt(tmp_path: Path) -> None:
    def kaputt() -> RtStatistik:
        raise RtFehler("RMV-Echtzeitstatistik nicht erreichbar: Zeitüberschreitung")

    client = TestClient(
        erstelle_app(
            lade_konfiguration(),
            rt_holen=kaputt,
            rt_probleme_holen=lambda: lies_probleme(PROBLEME, PROBLEME_ADRESSE),
        )
    )
    alt = lade_hoch(client)
    ziel = client.post(alt + "/rtstatistik", follow_redirects=False).headers["location"]
    seite = client.get(ziel.split("#")[0]).text
    assert "Zeitüberschreitung" in seite
    assert "Bei der RMV nicht zugeordnet" in seite
