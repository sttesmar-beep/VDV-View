"""Excel-Export eines Prüfergebnisses: Übersicht, Befunde, Linien, Fahrten, Halte (Perlenschnur).

Zeiten stehen in Ortszeit des Rechners (wie in der Oberfläche), weil Excel keine Zeitzonen kennt.
Texte aus den Telegrammen werden nie als Formel gespeichert (Schutz vor Formel-Einschleusung).
"""

from __future__ import annotations

from datetime import datetime
from io import BytesIO

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE, Cell
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from vdv_view import __version__
from vdv_view.analyse import Analyse
from vdv_view.fahrten import Fahrt
from vdv_view.perlenschnur import ZUSTAENDE, baue_perlenschnur

ZEITFORMAT = "DD.MM.YYYY HH:MM:SS"
PERLENNAMEN = {
    "real": "Ist-Zeit (Real)",
    "prognose": "Prognose",
    "soll": "nur Soll",
    "hinweis": "Hinweis",
    "warnung": "Warnung",
    "fehler": "Fehler",
}
Wert = str | int | float | datetime | None


def _ortszeit(wert: datetime | None) -> datetime | None:
    """Zeit in Ortszeit ohne Zeitzone (Excel kann keine Zeitzonen speichern)."""
    if wert is None:
        return None
    return wert.astimezone().replace(tzinfo=None)


def _zeile(blatt: Worksheet, werte: list[Wert]) -> None:
    """Zeile anhängen; Texte bleiben Texte (auch mit „=“ am Anfang), Steuerzeichen raus."""
    zellen = []
    for wert in werte:
        zelle = Cell(
            blatt, value=ILLEGAL_CHARACTERS_RE.sub("", wert) if isinstance(wert, str) else wert
        )
        if isinstance(zelle.value, str):
            zelle.data_type = "s"
        elif isinstance(zelle.value, datetime):
            zelle.number_format = ZEITFORMAT
        zellen.append(zelle)
    blatt.append(zellen)


def _tabelle(blatt: Worksheet, kopf: list[str], breiten: list[int]) -> None:
    """Kopfzeile fett, fixiert, mit Autofilter über alle Spalten."""
    _zeile(blatt, list(kopf))
    for zelle in blatt[1]:
        zelle.font = Font(bold=True)
    blatt.freeze_panes = "A2"
    for spalte, breite in enumerate(breiten, start=1):
        blatt.column_dimensions[get_column_letter(spalte)].width = breite


def _filter(blatt: Worksheet) -> None:
    blatt.auto_filter.ref = blatt.dimensions


def _uebersicht(blatt: Worksheet, analyse: Analyse) -> None:
    blatt.title = "Übersicht"
    zeitraum = analyse.zeitraum
    zeilen: list[list[Wert]] = [
        ["VDV-View", __version__],
        [
            "Eingaben",
            ", ".join(f"{e.name} ({e.format}, {e.zeichensatz})" for e in analyse.eingaben),
        ],
        ["Zeitraum von", _ortszeit(zeitraum[0]) if zeitraum else None],
        ["Zeitraum bis", _ortszeit(zeitraum[1]) if zeitraum else None],
        ["VDV-Version", analyse.version.version or "–"],
        ["Version erkannt aus", analyse.version.grund],
        ["Telegramme", len(analyse.telegramme)],
        ["davon schemagültig", analyse.gueltige_telegramme],
        ["Fahrten", len(analyse.fahrten)],
    ]
    zeilen += [[f"Befunde {schwere}", n] for schwere, n in analyse.zaehler_schwere.items()]
    if analyse.fahrten:
        gesamt = analyse.gesamt_quote
        zeilen.append(["Halte mit Echtzeit", round(gesamt.quote, 4)])
        zeilen.append(["Fahrten ohne Echtzeit", gesamt.ohne_echtzeit])
    if analyse.version.besser:
        zeilen.append(["Versionswarnung", f"besser passt {analyse.version.besser}"])
    zeilen += [["Hinweis", hinweis] for hinweis in analyse.hinweise]
    for zeile in zeilen:
        _zeile(blatt, zeile)
    for zelle in blatt["A"]:
        zelle.font = Font(bold=True)
        if zelle.value == "Halte mit Echtzeit":
            blatt.cell(zelle.row, 2).number_format = "0%"
    blatt.column_dimensions["A"].width = 22
    blatt.column_dimensions["B"].width = 90


def _fahrt_je_befund(analyse: Analyse) -> dict[int, Fahrt]:
    return {id(b): f for f in analyse.fahrten for b in f.befunde}


def _befunde(blatt: Worksheet, analyse: Analyse) -> None:
    blatt.title = "Befunde"
    _tabelle(
        blatt,
        [
            "Schwere",
            "Regel",
            "Meldung",
            "Telegramm",
            "Empfangen",
            "Zeile",
            "Linie",
            "Fahrt",
            "Betriebstag",
            "Original",
        ],
        [10, 7, 90, 11, 20, 7, 8, 22, 12, 60],
    )
    fahrt_von = _fahrt_je_befund(analyse)
    for befund in analyse.befunde:
        telegramm = analyse.telegramm(befund.telegramm)
        fahrt = fahrt_von.get(id(befund))
        _zeile(
            blatt,
            [
                befund.schwere,
                befund.regel,
                befund.text,
                befund.telegramm,
                _ortszeit(telegramm.zeit) if telegramm else None,
                befund.zeile or None,
                fahrt.linie if fahrt else None,
                fahrt.fahrt if fahrt else None,
                fahrt.betriebstag if fahrt else None,
                befund.original or None,
            ],
        )
    _filter(blatt)


def _linien(blatt: Worksheet, analyse: Analyse) -> None:
    blatt.title = "Linien"
    _tabelle(
        blatt,
        [
            "Linie",
            "Fahrten",
            "ohne Echtzeit",
            "Halte",
            "Halte Ist-Zeit (Real)",
            "Halte Prognose",
            "Halte nur Soll",
            "Echtzeit",
        ],
        [10, 9, 13, 8, 20, 15, 14, 10],
    )
    for quote in analyse.linien:
        _zeile(
            blatt,
            [
                quote.linie,
                quote.fahrten,
                quote.ohne_echtzeit,
                quote.halte,
                quote.real,
                quote.prognose,
                quote.soll,
                round(quote.quote, 4),
            ],
        )
        blatt.cell(blatt.max_row, 8).number_format = "0%"
    _filter(blatt)


def _fahrten(blatt: Worksheet, analyse: Analyse) -> None:
    blatt.title = "Fahrten"
    _tabelle(
        blatt,
        [
            "Nr",
            "Linie",
            "Richtung",
            "Fahrt",
            "Betriebstag",
            "Meldungen",
            "Komplettfahrten",
            "Halte",
            *[f"Halte {PERLENNAMEN[z]}" for z in ZUSTAENDE],
            "Erste Meldung",
            "Letzte Meldung",
            "Fehler",
            "Warnungen",
            "Hinweise",
            "fällt aus",
            "Zusatzfahrt",
        ],
        [5, 8, 10, 22, 12, 10, 10, 7, *[10] * len(ZUSTAENDE), 20, 20, 8, 10, 9, 9, 11],
    )
    for nr, fahrt in enumerate(analyse.fahrten, start=1):
        zaehler = fahrt.zaehler_schwere
        _zeile(
            blatt,
            [
                nr,
                fahrt.linie,
                fahrt.richtung,
                fahrt.fahrt,
                fahrt.betriebstag,
                len(fahrt.meldungen),
                fahrt.komplettfahrten,
                sum(fahrt.zustaende.values()),
                *[fahrt.zustaende.get(z, 0) for z in ZUSTAENDE],
                _ortszeit(fahrt.erste),
                _ortszeit(fahrt.letzte),
                zaehler["Fehler"],
                zaehler["Warnung"],
                zaehler["Hinweis"],
                "ja" if fahrt.faellt_aus else "",
                "ja" if fahrt.zusatzfahrt else "",
            ],
        )
    _filter(blatt)


def _halte(blatt: Worksheet, analyse: Analyse) -> None:
    blatt.title = "Halte"
    _tabelle(
        blatt,
        [
            "Nr",
            "Linie",
            "Fahrt",
            "Betriebstag",
            "Pos",
            "HaltID",
            "Haltestelle",
            "Soll an",
            "Soll ab",
            "Prognose an",
            "Prognose ab",
            "Status an",
            "Status ab",
            "Abweichung min",
            "Perle",
            "Merkmale",
            "Meldungen",
            "Befunde",
        ],
        [5, 8, 22, 12, 5, 22, 30, 20, 20, 20, 20, 10, 10, 10, 15, 20, 10, 80],
    )
    for nr, fahrt in enumerate(analyse.fahrten, start=1):
        for position, halt in enumerate(baue_perlenschnur(fahrt, analyse.telegramme).halte, 1):
            letzte = halt.letzte
            _zeile(
                blatt,
                [
                    nr,
                    fahrt.linie,
                    fahrt.fahrt,
                    fahrt.betriebstag,
                    position,
                    halt.halt_id,
                    halt.name or None,
                    _ortszeit(halt.soll_an),
                    _ortszeit(halt.soll_ab),
                    _ortszeit(letzte.prognose_an),
                    _ortszeit(letzte.prognose_ab),
                    letzte.status_an or None,
                    letzte.status_ab or None,
                    halt.abweichung_minuten,
                    PERLENNAMEN[halt.zustand],
                    ", ".join(letzte.merkmale) or None,
                    len(halt.meldungen),
                    " | ".join(f"{b.schwere} {b.regel}: {b.text}" for b in halt.befunde) or None,
                ],
            )
    _filter(blatt)


def erzeuge_excel(analyse: Analyse) -> bytes:
    """Arbeitsmappe als Bytes (xlsx)."""
    mappe = Workbook()
    for blatt in list(mappe.worksheets):
        mappe.remove(blatt)
    _uebersicht(mappe.create_sheet(), analyse)
    _befunde(mappe.create_sheet(), analyse)
    _linien(mappe.create_sheet(), analyse)
    _fahrten(mappe.create_sheet(), analyse)
    _halte(mappe.create_sheet(), analyse)
    puffer = BytesIO()
    mappe.save(puffer)
    return puffer.getvalue()


def dateiname(analyse: Analyse) -> str:
    """z. B. vdv-view_2026-12-07_0946.xlsx (Beginn des Zeitraums, sonst nur Kennung)."""
    zeitraum = analyse.zeitraum
    if zeitraum is None:
        return f"vdv-view_{analyse.kennung}.xlsx"
    return f"vdv-view_{zeitraum[0].astimezone().strftime('%Y-%m-%d_%H%M')}.xlsx"
