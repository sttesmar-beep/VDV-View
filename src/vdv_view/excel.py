"""Excel-Export eines Prüfergebnisses: Übersicht, Befunde, Linien, Fahrten, Halte (Perlenschnur);
mit DFI-Daten auch Anzeiger und Abfahrten, mit Abo-Ablauf auch Kommunikation.

Zeiten stehen in Ortszeit des Rechners (wie in der Oberfläche), weil Excel keine Zeitzonen kennt.
Texte aus den Telegrammen werden nie als Formel gespeichert (Schutz vor Formel-Einschleusung).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from io import BytesIO

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE, Cell
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from vdv_view import __version__
from vdv_view.analyse import Analyse
from vdv_view.dfi import befunde_je_meldung
from vdv_view.perlenschnur import ZUSTAENDE, baue_perlenschnur
from vdv_view.pruefung import gruppentext
from vdv_view.quittungen import Quittungen
from vdv_view.regelkatalog import regel_name
from vdv_view.werkzeug import art_name, uebersetze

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
    if analyse.anzeiger:
        zeilen.append(["Anzeiger", len(analyse.anzeiger)])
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


def _befunde(blatt: Worksheet, analyse: Analyse, quittungen: Quittungen | None) -> None:
    blatt.title = "Befunde"
    _tabelle(
        blatt,
        [
            "Schwere",
            "Regel",
            "Regelname",
            "Meldung",
            "Telegramm",
            "Empfangen",
            "Zeile",
            "Linie",
            "Fahrt",
            "Betriebstag",
            "Original",
            "Quittiert",
            "Quittiert am",
        ],
        [10, 7, 30, 90, 11, 20, 7, 8, 22, 12, 60, 40, 12],
    )
    fahrt_von = analyse.fahrt_je_befund
    for befund in analyse.befunde:
        telegramm = analyse.telegramm(befund.telegramm)
        fahrt = fahrt_von.get(id(befund))
        gruppe = gruppentext(befund, fahrt.linie if fahrt else None)
        quittung = quittungen.zu(befund, gruppe) if quittungen else None
        _zeile(
            blatt,
            [
                befund.schwere,
                befund.regel,
                regel_name(befund.regel) or None,
                befund.text,
                befund.telegramm,
                _ortszeit(telegramm.zeit) if telegramm else None,
                befund.zeile or None,
                fahrt.linie if fahrt else None,
                fahrt.fahrt if fahrt else None,
                fahrt.betriebstag if fahrt else None,
                befund.original or None,
                quittung.vermerk if quittung else None,
                quittung.datum_lesbar if quittung else None,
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
            "Steig",
            "Steig Soll",
            "Meldungen",
            "Befunde",
        ],
        [5, 8, 22, 12, 5, 22, 30, 20, 20, 20, 20, 10, 10, 10, 15, 20, 8, 8, 10, 80],
    )
    for nr, fahrt in enumerate(analyse.fahrten, start=1):
        soll = analyse.sollfahrten.get(fahrt.schluessel)
        halte = baue_perlenschnur(fahrt, analyse.telegramme, analyse.namen, soll).halte
        for position, halt in enumerate(halte, 1):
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
                    halt.steig or None,
                    halt.soll_steig or None,
                    len(halt.meldungen),
                    " | ".join(f"{b.schwere} {b.regel}: {b.text}" for b in halt.befunde) or None,
                ],
            )
    _filter(blatt)


def _anzeiger(blatt: Worksheet, analyse: Analyse) -> None:
    blatt.title = "Anzeiger"
    _tabelle(
        blatt,
        [
            "AZBID",
            "Haltestelle",
            "Abo",
            "Abfahrten",
            "Meldungen",
            "Ist",
            "Soll",
            "Ist-Anteil",
            "Erste Meldung",
            "Letzte Meldung",
            "Fehler",
            "Warnungen",
            "Hinweise",
        ],
        [16, 30, 6, 10, 10, 7, 7, 10, 20, 20, 8, 10, 9],
    )
    for a in analyse.anzeiger:
        _zeile(
            blatt,
            [
                a.azb_id,
                a.name or None,
                "ja" if a.abo else "",
                a.abfahrten,
                a.meldungen,
                a.ist,
                a.soll,
                round(a.ist_anteil, 4),
                _ortszeit(a.erste),
                _ortszeit(a.letzte),
                a.befunde["Fehler"],
                a.befunde["Warnung"],
                a.befunde["Hinweis"],
            ],
        )
        blatt.cell(blatt.max_row, 8).number_format = "0%"
    _filter(blatt)


def _abfahrten(blatt: Worksheet, analyse: Analyse) -> None:
    blatt.title = "Abfahrten"
    _tabelle(
        blatt,
        [
            "AZBID",
            "Linie",
            "Ziel",
            "Steig",
            "Steig zuletzt",
            "HaltID",
            "Haltestelle",
            "Fahrt",
            "Betriebstag",
            "HstSeqZaehler",
            "Meldungen",
            "Plan",
            "Prognose",
            "Status",
            "fällt aus",
            "Erste Meldung",
            "Letzte Meldung",
            "Befunde",
        ],
        [16, 8, 30, 7, 7, 12, 30, 30, 12, 8, 10, 20, 20, 8, 9, 20, 20, 80],
    )
    je_meldung = befunde_je_meldung(analyse.befunde)
    for a in sorted(analyse.abfahrten, key=lambda a: (a.azb_id, a.betriebstag, a.fahrt, a.hst_seq)):
        letzte = a.meldungen[-1]
        befunde = [b for m in a.meldungen for b in je_meldung.get((m.telegramm, m.zeile), [])]
        _zeile(
            blatt,
            [
                a.azb_id,
                a.linie,
                a.ziel,
                a.steig,
                a.steig_zuletzt,
                a.halt_id,
                analyse.namen.get(a.halt_id),
                a.fahrt,
                a.betriebstag,
                a.hst_seq,
                len(a.meldungen),
                _ortszeit(letzte.plan_ab or letzte.plan_an),
                _ortszeit(letzte.prognose),
                letzte.status or None,
                "ja" if letzte.faellt_aus else "",
                _ortszeit(a.meldungen[0].gueltig_ab),
                _ortszeit(letzte.gueltig_ab),
                " | ".join(f"{b.schwere} {b.regel}: {b.text}" for b in befunde) or None,
            ],
        )
    _filter(blatt)


def _sekunden(dauer: timedelta | None) -> float | None:
    return None if dauer is None else round(dauer.total_seconds(), 3)


def _kommunikation(blatt: Worksheet, analyse: Analyse) -> None:
    blatt.title = "Kommunikation"
    _tabelle(
        blatt,
        [
            "Dienst",
            "Art",
            "Anfragen",
            "Antworten",
            "ohne Antwort",
            "ohne Anfrage",
            "Antwort Median s",
            "Antwort max s",
            "Takt s",
            "Lücken",
            "Neustarts",
        ],
        [10, 16, 10, 10, 12, 12, 16, 14, 8, 8, 10],
    )
    takte = {t.dienst: t for t in analyse.kommunikation.status}
    for z in analyse.kommunikation.zeilen:
        takt = takte.get(z.dienst) if z.art == "Status" else None
        _zeile(
            blatt,
            [
                z.dienst,
                z.art,
                z.anfragen,
                z.antworten,
                z.ohne_antwort,
                z.ohne_anfrage,
                _sekunden(z.median),
                _sekunden(z.maximum),
                _sekunden(takt.takt) if takt else None,
                takt.luecken if takt else None,
                len(takt.neustarts) if takt else None,
            ],
        )
    _filter(blatt)


def _werkzeug_uebersicht(blatt: Worksheet, analyse: Analyse) -> None:
    """Je zusammengefasster Meldung eine Zeile (wie die Tabelle im Prüfergebnis)."""
    blatt.title = "Werkzeug Übersicht"
    _tabelle(
        blatt,
        ["Gruppe", "Art", "Meldung", "Anzahl", "Fehler", "Erste", "Letzte", "Fahrten"],
        [24, 18, 90, 8, 8, 20, 20, 60],
    )
    for gruppe in analyse.werkzeug_gruppen:
        for z in gruppe.zeilen:
            _zeile(
                blatt,
                [
                    gruppe.titel,
                    z.art,
                    z.text,
                    z.anzahl,
                    "ja" if z.fehler else None,
                    _ortszeit(z.erste),
                    _ortszeit(z.letzte),
                    ", ".join(f for f, _ in z.fahrten) or None,
                ],
            )
    _filter(blatt)


def _werkzeug(blatt: Worksheet, analyse: Analyse) -> None:
    """Jede Meldung des Überwachungswerkzeugs, übersetzt, mit Gruppe und Zusammenfassung."""
    blatt.title = "Werkzeug"
    _tabelle(
        blatt,
        [
            "Zeit",
            "Ereignis",
            "Fehler",
            "Gruppe",
            "Zusammenfassung",
            "Meldung",
            "System",
            "Dienst",
            "Richtung",
            "Original",
            "Quelle",
            "Zeile",
            "Zeit im Mitschnitt",
        ],
        [20, 22, 8, 22, 60, 80, 24, 8, 12, 60, 20, 8, 32],
    )
    zugehoerig: dict[int, list[tuple[str, str]]] = {}
    for gruppe in analyse.werkzeug_gruppen:
        for z in gruppe.zeilen:
            for e in z.ereignisse:
                zugehoerig.setdefault(id(e), []).append((gruppe.titel, z.text))
    for w in analyse.werkzeug:
        teile = zugehoerig.get(id(w), [])
        _zeile(
            blatt,
            [
                _ortszeit(w.zeit),
                art_name(w.art),
                "ja" if w.fehler else None,
                " | ".join(dict.fromkeys(g for g, _ in teile)) or None,
                " | ".join(dict.fromkeys(t for _, t in teile)) or None,
                uebersetze(w) or None,
                w.system,
                w.dienst,
                w.richtung,
                w.text or None,
                w.quelle,
                w.position,
                w.zeit_roh,
            ],
        )
    _filter(blatt)


def erzeuge_excel(analyse: Analyse, quittungen: Quittungen | None = None) -> bytes:
    """Arbeitsmappe als Bytes (xlsx)."""
    mappe = Workbook()
    for blatt in list(mappe.worksheets):
        mappe.remove(blatt)
    _uebersicht(mappe.create_sheet(), analyse)
    _befunde(mappe.create_sheet(), analyse, quittungen)
    _linien(mappe.create_sheet(), analyse)
    _fahrten(mappe.create_sheet(), analyse)
    _halte(mappe.create_sheet(), analyse)
    if analyse.anzeiger:
        _anzeiger(mappe.create_sheet(), analyse)
        _abfahrten(mappe.create_sheet(), analyse)
    if analyse.kommunikation.zeilen:
        _kommunikation(mappe.create_sheet(), analyse)
    if analyse.werkzeug:
        _werkzeug_uebersicht(mappe.create_sheet(), analyse)
        _werkzeug(mappe.create_sheet(), analyse)
    puffer = BytesIO()
    mappe.save(puffer)
    return puffer.getvalue()


def dateiname(analyse: Analyse) -> str:
    """z. B. vdv-view_2026-12-07_0946.xlsx (Beginn des Zeitraums, sonst nur Kennung)."""
    zeitraum = analyse.zeitraum
    if zeitraum is None:
        return f"vdv-view_{analyse.kennung}.xlsx"
    return f"vdv-view_{zeitraum[0].astimezone().strftime('%Y-%m-%d_%H%M')}.xlsx"
