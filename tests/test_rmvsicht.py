"""Sicht auf die RMV-Seiten: je Fahrt, Filter, Quellen-Auswahl und Seite /rmv ohne Mitschnitt.

Nur künstliche Seiten aus den Testmodulen der drei RMV-Seiten.
"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from tests.test_kommunikation import ortszeit_berlin
from tests.test_rtaenderungen import AENDERUNGEN
from tests.test_rtprobleme import PROBLEME
from tests.test_rtstatistik import SEITE, lade_hoch, mitschnitt
from vdv_view.analyse import Analyse, analysiere
from vdv_view.app import erstelle_app
from vdv_view.konfiguration import lade_konfiguration
from vdv_view.rtaenderungen import AENDERUNGEN_ADRESSE, RtAenderungen, lies_aenderungen
from vdv_view.rtprobleme import PROBLEME_ADRESSE, lies_probleme
from vdv_view.rtstatistik import ADRESSE, RtFehler, RtStatistik, lies_statistik
from vdv_view.schemas import SchemaVerzeichnis

__all__ = ["ortszeit_berlin"]


def pruefe(tmp_path: Path) -> Analyse:
    return analysiere(
        [("m.csv", mitschnitt())],
        SchemaVerzeichnis(tmp_path),
        rt=lies_statistik(SEITE, ADRESSE),
        rt_probleme=lies_probleme(PROBLEME, PROBLEME_ADRESSE),
        rt_aenderungen=lies_aenderungen(AENDERUNGEN, AENDERUNGEN_ADRESSE),
    )


def client_mit(statistik: object = None) -> TestClient:
    return TestClient(
        erstelle_app(
            lade_konfiguration(),
            rt_holen=statistik or (lambda: lies_statistik(SEITE, ADRESSE)),  # type: ignore[arg-type]
            rt_probleme_holen=lambda: lies_probleme(PROBLEME, PROBLEME_ADRESSE),
            rt_aenderungen_holen=lambda: lies_aenderungen(AENDERUNGEN, AENDERUNGEN_ADRESSE),
        )
    )


def test_rmv_je_fahrt(tmp_path: Path) -> None:
    analyse = pruefe(tmp_path)
    zeilen = {z.fahrt.fahrt: z for z in analyse.rmv_fahrten}
    assert sorted(zeilen) == ["1#L1", "2#L1", "3#L1"]
    eins = zeilen["1#L1"]
    assert eins.treffer is not None and eins.treffer.rmv.aktuell == 6
    assert eins.problem is not None and not eins.problem.problem.gematcht
    assert eins.arten == ("Ausfall", "Umleitung")
    assert {b.regel for b in eins.befunde} == {"R1", "R3", "R4", "R5"}
    assert eins.marken == ("auffaellig", "nicht-zugeordnet", "ausfall-umleitung")
    drei = zeilen["3#L1"]  # fehlt bei der RMV (R2), RMV: Zusatzfahrt
    assert "nicht-zugeordnet" in drei.marken and "ausfall-umleitung" not in drei.marken
    assert (
        analyse.rmv_marken[eins.fahrt.schluessel] == "auffaellig nicht-zugeordnet ausfall-umleitung"
    )


def test_ohne_rmv_keine_zeilen(tmp_path: Path) -> None:
    analyse = analysiere([("m.csv", mitschnitt())], SchemaVerzeichnis(tmp_path))
    assert analyse.rmv_fahrten == [] and analyse.rmv_marken == {}


def test_analyseseite_zeigt_je_fahrt_und_filter(tmp_path: Path) -> None:
    client = client_mit()
    alt = lade_hoch(client)
    ziel = client.post(alt + "/rtstatistik", follow_redirects=False).headers["location"]
    seite = client.get(ziel.split("#")[0]).text
    # 1: Infozeilen verlinken auf die Liste je Fahrt
    assert 'id="rtfahrten"' in seite and 'href="#rtfahrten"' in seite
    assert "RMV 6 min" in seite and "Mitschnitt 1 min" in seite
    assert "Verspätung weicht von der RMV-Echtzeitstatistik ab" in seite
    # 2: Filter der Fahrtenliste
    for wert in ("rmv-auffaellig", "rmv-nicht-zugeordnet", "rmv-ausfall-umleitung"):
        assert f'<option value="{wert}">' in seite
    assert 'data-rmv="auffaellig nicht-zugeordnet ausfall-umleitung"' in seite
    # 3: alle nicht gefundenen Fahrten, Auswahl der Quelle, Standard: Quellen des Mitschnitts
    assert 'class="filterleiste rtfilter"' in seite
    assert '<option value="eigen" selected>' in seite
    assert '<option value="q:FREMD">Fremd 12</option>' in seite
    assert 'data-quelle="|FREMD|" data-eigen="0"' in seite
    assert "rtfilter.js" in seite


def test_startseite_verlinkt_rmv() -> None:
    assert 'href="/rmv"' in client_mit().get("/").text


def test_rmv_seite_ohne_mitschnitt() -> None:
    client = client_mit()
    leer = client.get("/rmv").text
    assert "RMV-Seiten holen" in leer and "noch nicht geholt" in leer
    antwort = client.post("/rmv/holen", follow_redirects=False)
    assert antwort.status_code == 303 and antwort.headers["location"] == "/rmv"
    seite = client.get("/rmv").text
    # Nicht gefundene Fahrten: alle, Standard alle Quellen
    assert '<option value="alle" selected>' in seite
    assert "99#X#FREMD" in seite and "Gäßler &amp; Söhne (rms) 9" in seite
    assert '<span class="rot">003017519  01010  01010  01011  01011</span>' in seite
    # Ausfälle und neue Fahrten mit Quelle
    assert 'id="rmvaenderungen"' in seite and 'data-quelle="|FREMD|"' in seite
    # Verspätungen, größte zuerst
    tabelle = seite.split('id="rmvverspaetungen"')[1]
    assert tabelle.index("99#X#FREMD") < tabelle.index("1#L1#ANDERE") < tabelle.index("1#L1#SRC")
    assert (
        '<option value="q:SRC">Quelle (rms) – SRC</option>'
        in seite.split('id="rmvverspaetungen-titel"')[1]
    )


def test_rmv_seite_eine_quelle_scheitert() -> None:
    def kaputt() -> RtStatistik:
        raise RtFehler("RMV-Echtzeitstatistik nicht erreichbar: Zeitüberschreitung")

    client = client_mit(kaputt)
    client.post("/rmv/holen")
    seite = client.get("/rmv").text
    assert "Zeitüberschreitung" in seite
    assert "99#X#FREMD" in seite  # die anderen Seiten trotzdem


def test_rmv_seite_alles_scheitert() -> None:
    def kaputt() -> RtAenderungen:
        raise RtFehler("nicht erreichbar")

    client = TestClient(
        erstelle_app(
            lade_konfiguration(),
            rt_holen=kaputt,  # type: ignore[arg-type]
            rt_probleme_holen=kaputt,  # type: ignore[arg-type]
            rt_aenderungen_holen=kaputt,
        )
    )
    client.post("/rmv/holen")
    seite = client.get("/rmv").text
    assert seite.count("nicht erreichbar") == 3 and "noch nicht geholt" in seite
