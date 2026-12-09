"""Befundgruppen je Linie (pruefung.JE_LINIE) – Gruppentext, Gegenprobe, Linie unbekannt."""

from __future__ import annotations

import pytest

from vdv_view.pruefung import FEHLER, HINWEIS, Befund, gruppentext, gruppiere

FALL = [
    (
        "C2",
        "Prognose springt zurück: A 'x' 10:01:00+01:00 → B 10:00:00+01:00 (−60 s)",
        "Linie 363: Prognose springt zurück",
    ),
    (
        "C12",
        "Geschaetzt-Zeit liegt nach dem Empfang des Telegramms: A Abfahrt 10:00 (Plan 10:00)",
        "Linie 363: Geschaetzt-Zeit liegt nach dem Empfang des Telegramms",
    ),
    (
        "C12",
        "Geschaetzt-Zeit liegt nach dem Empfang des Telegramms: A Abfahrt 10:05 (Plan 10:05) – "
        "Abfahrt als Planzeit eingesetzt, Bus früher dran (vermutlich ohne Halt)",
        "Linie 363: Geschaetzt-Zeit liegt nach dem Empfang des Telegramms – Abfahrt als Planzeit "
        "eingesetzt, Bus früher dran (vermutlich ohne Halt)",
    ),
    (
        "C12",
        "Real-Zeit liegt nach dem Empfang des Telegramms: A Ankunft 10:00 (Plan 10:00)",
        "Linie 363: Real-Zeit liegt nach dem Empfang des Telegramms",
    ),
    (
        "C8",
        'Fahrt verstummt 39 min vor dem geplanten Ende (Hanau "Süd" 50% 23:36:00); letzte '
        "Meldung 22:57:09, Mitschnitt läuft bis 12:41:57 (Ortszeit)",
        "Linie 363: Fahrt verstummt vor dem geplanten Ende",
    ),
]


@pytest.mark.parametrize(("regel", "text", "gruppe"), FALL)
def test_gruppentext_je_linie(regel: str, text: str, gruppe: str) -> None:
    befund = Befund(regel, FEHLER, text, 1, 1)
    assert gruppentext(befund, "363") == gruppe
    assert gruppentext(befund, None) == text  # ohne Fahrt: Einzeltext bleibt


def test_sammelhinweis_und_schwere_bleiben_getrennt() -> None:
    sammel = Befund("C12", HINWEIS, "3 von 9 C2-Fehlern betreffen einen Halt mit C12 …", 1, 1)
    assert gruppentext(sammel, "363") == sammel.text
    rund = Befund("C2", HINWEIS, "Prognose springt zurück: A 10:00 → B 09:59:30 (−30 s)", 2, 1)
    fehler = Befund("C2", FEHLER, "Prognose springt zurück: A 10:00 → B 09:58 (−120 s)", 3, 1)
    gruppen = gruppiere([rund, fehler], {id(rund): "363", id(fehler): "363"})
    assert [(g.schwere, g.text, g.anzahl) for g in gruppen] == [
        (FEHLER, "Linie 363: Prognose springt zurück", 1),
        (HINWEIS, "Linie 363: Prognose springt zurück", 1),
    ]
