"""W2: Abo-Erneuerung erkennen (VDV-Abo-Antworten ok, danach Daten) und VDV-Antworten nennen."""

from __future__ import annotations

from pathlib import Path

from tests.test_kommunikation import ortszeit_berlin
from tests.test_werkzeug import TAG, werkzeug_zeile
from vdv_view.analyse import Analyse, analysiere
from vdv_view.pruefung import HINWEIS, WARNUNG
from vdv_view.schemas import SchemaVerzeichnis

__all__ = ["ortszeit_berlin"]


def telegramm(zeit: str, xml: str, dienst: str = "AUS") -> str:
    """Eine Zeile des CSV-Exports mit beliebigem Telegramm; Zeit hh:mm:ss in UTC."""
    inhalt = xml.replace('"', '""')
    return f'{TAG}T{zeit}.0Z,DATA,System A,{dienst},IN,{len(inhalt)},"{inhalt}"\n'


NEU = '<AboAnfrage Sender="C"><AboAUS AboID="1" VerfallZst="2026-01-16T09:04:00Z"/></AboAnfrage>'
LOESCHEN = '<AboAnfrage Sender="C"><AboLoeschen>1</AboLoeschen></AboAnfrage>'
ALLE = '<AboAnfrage Sender="C"><AboLoeschenAlle>true</AboLoeschenAlle></AboAnfrage>'
OK = '<AboAntwort><Bestaetigung Zst="x" Ergebnis="ok" Fehlernummer="0"/></AboAntwort>'
NOTOK = (
    '<AboAntwort><Bestaetigung Zst="x" Ergebnis="notok" Fehlernummer="200">'
    "<Fehlertext>Unbekannte AboID &amp; 'x'</Fehlertext></Bestaetigung></AboAntwort>"
)
DATEN = '<DatenAbrufenAntwort><Bestaetigung Zst="x" Ergebnis="ok"/></DatenAbrufenAntwort>'
WERKZEUG = (
    werkzeug_zeile("09:04", "SUBSCRIPTION_STATUS_MSG")
    + werkzeug_zeile("09:04", "SUBSCRIPTION_FAILURE")
    + werkzeug_zeile("09:04", "SYSTEM_LOG")
)
KERN = "Werkzeug: Abo-Status 1×, Abo-Fehler 1×, Systemprotokoll 1×"


def pruefe(*zeilen: str) -> Analyse:
    daten = "".join(zeilen).encode("utf-8")
    return analysiere([("m.csv", daten)], SchemaVerzeichnis(Path("/nicht/da")))


def w2(analyse: Analyse) -> list[tuple[str, str]]:
    return [(b.schwere, b.text) for b in analyse.befunde if b.regel == "W2"]


def abo_zeilen(analyse: Analyse) -> list[tuple[str, bool, str]]:
    return [(z.art, z.fehler, z.text) for z in analyse.werkzeug_gruppen[0].zeilen]


def test_erneuerung_ist_hinweis() -> None:
    analyse = pruefe(
        telegramm("09:03:58", ALLE),
        telegramm("09:03:59", OK),
        WERKZEUG,
        telegramm("09:04:00", NEU),
        telegramm("09:04:01", OK),
        telegramm("09:04:05", DATEN),
    )
    text = (
        "Abo-Erneuerung AUS um 10:04:00: alle Abos löschen → ok; neues Abo → ok; "
        f"Daten wieder ab 10:04:05 – {KERN}"
    )
    assert w2(analyse) == [(HINWEIS, text)]
    assert abo_zeilen(analyse) == [("Abo-Erneuerung", False, "AUS: " + text.split(": ", 1)[1])]


def test_notok_bleibt_warnung_mit_vdv_antwort() -> None:
    analyse = pruefe(
        telegramm("09:04:00", NEU),
        telegramm("09:04:01", OK),
        telegramm("09:04:02", DATEN),
        WERKZEUG,
        telegramm("09:04:06", LOESCHEN),
        telegramm("09:04:06", NOTOK),
    )
    assert w2(analyse) == [
        (
            WARNUNG,
            "Abo-Störung AUS um 10:04:00: neues Abo → ok; Abo 1 löschen → notok 200 "
            f"„Unbekannte AboID & 'x'“; Daten wieder ab 10:04:02 – {KERN}",
        )
    ]
    assert abo_zeilen(analyse)[0][:2] == ("Abo-Störung", True)


def test_ohne_daten_danach_bleibt_warnung() -> None:
    analyse = pruefe(WERKZEUG, telegramm("09:04:00", NEU), telegramm("09:04:01", OK))
    assert w2(analyse) == [
        (WARNUNG, f"Abo-Störung AUS um 10:04:00: neues Abo → ok; danach keine Daten – {KERN}")
    ]


def test_anfrage_ohne_antwort_bleibt_warnung() -> None:
    analyse = pruefe(WERKZEUG, telegramm("09:04:00", NEU), telegramm("09:04:05", DATEN))
    assert w2(analyse) == [
        (
            WARNUNG,
            "Abo-Störung AUS um 10:04:00: neues Abo → keine Antwort; Daten wieder ab 10:04:05 – "
            f"{KERN}",
        )
    ]


def test_nur_loeschen_ist_keine_erneuerung() -> None:
    analyse = pruefe(
        WERKZEUG,
        telegramm("09:04:00", ALLE),
        telegramm("09:04:01", OK),
        telegramm("09:04:05", DATEN),
    )
    assert [s for s, _ in w2(analyse)] == [WARNUNG]


def test_anderer_dienst_zaehlt_nicht() -> None:
    analyse = pruefe(
        WERKZEUG,
        telegramm("09:04:00", NEU, dienst="AUSREF"),
        telegramm("09:04:01", OK, dienst="AUSREF"),
        telegramm("09:04:05", DATEN, dienst="AUSREF"),
    )
    assert w2(analyse) == [(WARNUNG, f"Abo-Störung AUS um 10:04:00: {KERN[10:]}")]


def test_neustart_des_partners_bleibt_warnung() -> None:
    analyse = pruefe(
        WERKZEUG,
        werkzeug_zeile("09:04", "SERVICE_START_STOP_MSG"),
        telegramm("09:04:00", NEU),
        telegramm("09:04:01", OK),
        telegramm("09:04:05", DATEN),
    )
    ((schwere, text),) = w2(analyse)
    assert schwere == WARNUNG
    assert text.startswith("Abo-Störung AUS um 10:04:00: neues Abo → ok; Daten wieder ab 10:04:05")


def test_gleiche_antworten_mit_anzahl() -> None:
    zeilen = [WERKZEUG]
    for nummer in range(5):
        fehler = NOTOK.replace("Unbekannte AboID", f"Abo {nummer} unbekannt")
        zeilen += [telegramm(f"09:04:0{nummer}", NEU), telegramm(f"09:04:0{nummer}", fehler)]
    zeilen += [telegramm("09:04:06", LOESCHEN), telegramm("09:04:06", OK)]
    ((_, text),) = w2(pruefe(*zeilen))
    assert text == (
        "Abo-Störung AUS um 10:04:00: neues Abo → notok 200 „Abo 0 unbekannt & 'x'“ (5×); "
        f"Abo 1 löschen → ok; danach keine Daten – {KERN}"
    )
