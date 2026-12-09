"""Zeitleiste: Abschnitte, Spuren, Befunde, Neustarts; Seite und Anzeiger-Streifen."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from tests.test_dfi import antwort, lage
from tests.test_kommunikation import (
    mitschnitt,
    ortszeit_berlin,
    status_anfrage,
    status_antwort,
    zst,
)
from vdv_view.app import erstelle_app
from vdv_view.konfiguration import lade_konfiguration
from vdv_view.pruefung import FEHLER, HINWEIS, WARNUNG, Befund
from vdv_view.zeitleiste import ABSCHNITTE_MAX, Ereignis, baue_zeitleiste

__all__ = ["ortszeit_berlin"]
T0 = datetime(2026, 1, 15, 8, 0, 30, tzinfo=UTC)


def test_abschnitte_spuren_und_befunde() -> None:
    ereignisse = [
        Ereignis(T0, "AUS", 1),
        Ereignis(T0 + timedelta(seconds=20), "AUS", 2),
        Ereignis(T0 + timedelta(minutes=3), "DFI", 3),
    ]
    befunde = [
        (T0, Befund("C2", HINWEIS, "h", 1)),
        (T0 + timedelta(seconds=10), Befund("C3", FEHLER, "f", 2)),
        (T0 + timedelta(minutes=3), Befund("E6", WARNUNG, "w", 3)),
    ]
    z = baue_zeitleiste(ereignisse, befunde, [(T0 + timedelta(minutes=2), "Neustart DFI")])
    assert z is not None
    assert z.beginn == datetime(2026, 1, 15, 8, 0, tzinfo=UTC) and z.minuten == 1
    assert z.abschnitte == 4
    assert [(s.name, s.anzahl, s.erstes) for s in z.spuren] == [
        ("AUS", [2, 0, 0, 0], [1, 0, 0, 0]),
        ("DFI", [0, 0, 0, 1], [0, 0, 0, 3]),
    ]
    erste, *_, letzte = z.befunde
    assert erste is not None and (erste.schwere, erste.anzahl, erste.telegramm) == (FEHLER, 2, 1)
    assert letzte is not None and letzte.schwere == WARNUNG and z.befunde[1] is None
    assert z.neustarts == [(2, "Neustart DFI")]


def test_schritt_waechst_mit_der_dauer() -> None:
    lang = [Ereignis(T0, "A", 1), Ereignis(T0 + timedelta(hours=10), "A", 2)]
    z = baue_zeitleiste(lang, [])
    assert z is not None and z.minuten == 5 and z.abschnitte <= ABSCHNITTE_MAX
    assert z.achse()[:2] == [0, 16] and len(z.achse()) <= 8


def test_ohne_zeiten_keine_zeitleiste() -> None:
    assert baue_zeitleiste([], []) is None
    ohne_zone = [Ereignis(datetime(2026, 1, 15, 8, 0), "A", 1)]  # noqa: DTZ001
    assert baue_zeitleiste(ohne_zone, []) is None


def _dfi_mitschnitt() -> list[tuple[float, str]]:
    return [
        (0, status_anfrage()),
        (0.1, status_antwort()),
        (60, antwort(lage(zst="09:01", ab=("10:00", "10:10")))),
        (180, antwort(lage(zst="09:03", ab=("10:00", "10:04")))),  # E4 (Prognose zurück)
        (240, status_anfrage()),
        (240.1, status_antwort("2026-01-15T08:04:00Z")),  # Neustart
    ]


def test_seite_zeigt_zeitleiste_mit_links() -> None:
    analyse = mitschnitt(*_dfi_mitschnitt(), dienst="DFI")
    assert analyse.zeitleiste is not None and analyse.zeitleiste.neustarts == [
        (4, "Neustart DFI um 09:04:00")
    ]
    client = TestClient(erstelle_app(lade_konfiguration()))
    text = "".join(
        f'{zst(s)},DATA,S,DFI,IN,1,"{xml.replace(chr(34), chr(34) * 2)}"\n'
        for s, xml in _dfi_mitschnitt()
    )
    ort = client.post(
        "/pruefen", files={"dateien": ("m.csv", text.encode())}, follow_redirects=False
    ).headers["location"]
    seite = client.get(ort).text
    assert '<svg class="zeitleiste"' in seite and 'id="zeitleiste"' in seite
    assert f'href="{ort}/telegramm/3"' in seite  # erste Telegramme des Abschnitts
    assert "Neustart DFI um 09:04:00" in seite and 'class="saeule hinweis"' in seite
    anzeiger = client.get(f"{ort}/anzeiger/11").text
    assert 'class="streifen"' in anzeiger and anzeiger.count("data-zeit=") >= 2


def test_kurzer_mitschnitt_wird_nicht_aufgeblasen() -> None:
    """Wenige Säulen: Grafik bleibt mindestens 1100 Einheiten breit, sonst wächst die Schrift."""
    client = TestClient(erstelle_app(lade_konfiguration()))
    text = "".join(
        f'{zst(s)},DATA,S,DFI,IN,1,"{xml.replace(chr(34), chr(34) * 2)}"\n'
        for s, xml in _dfi_mitschnitt()
    )
    ort = client.post(
        "/pruefen", files={"dateien": ("m.csv", text.encode())}, follow_redirects=False
    ).headers["location"]
    seite = client.get(ort).text
    breite = float(seite.split('viewBox="0 0 ')[1].split(" ")[0])
    assert breite >= 1100
