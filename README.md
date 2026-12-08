# VDV-View

**Zweck:** Lokales Werkzeug, das VDV-453/454-Echtzeitmeldungen (AUS, REF-AUS, DFI, ANS, VIS, AND)
aus Mitschnitten auf Richtigkeit prüft und jede Fahrt als **Perlenschnur** zeigt: Haltestellen in
Reihenfolge, je Halt die zugehörigen Meldungen und Prüfergebnisse. Dazu ein Excel-Export.
Unterstützt werden alle VDV-Schema-Stände von 2.3 bis 3.1.0.

> Stand: Grundgerüst. Einlesen, Prüfen, Perlenschnur und Export folgen als nächste Funktionen.

## Einmalig einrichten
Voraussetzung: [uv](https://docs.astral.sh/uv/) (installiert auch das passende Python).

```bash
git clone https://github.com/sttesmar-beep/VDV-View.git
cd VDV-View
uv sync
uv run vdv-view-quellen
```

`vdv-view-quellen` lädt alle VDV-Schriften (PDF) und XSD-Schemas direkt vom VDV nach
`~/vdv-view/quellen` (ca. 30 MB). Nur die Schemas: `uv run vdv-view-quellen --nur-xsd`.

## Lokal starten
```bash
uv run vdv-view
```
Öffnet VDV-View im Standardbrowser unter `http://127.0.0.1:8453/`. Die Oberfläche ist nur auf
dem eigenen Rechner erreichbar. Beenden mit `Strg+C`. Startprüfung ohne Browser:
`uv run vdv-view --selbsttest` (Exit-Code 0 = in Ordnung, Protokoll in
`%LOCALAPPDATA%\VDV-View\vdv-view.log`).

Blockiert Windows den Start mit „Zugriff verweigert (os error 5)“ (Firmenrichtlinie gegen die
kleinen Start-Dateien in `.venv\Scripts`), direkt über Python starten:
```bash
uv run python -m vdv_view.start
```
```bash
uv run python -m vdv_view.quellen
```

## Bedienen
Auf der Startseite einen oder mehrere Mitschnitte hochladen (höchstens 20 Dateien, je 50 MB)
oder Telegramme in das Textfeld einfügen, dann **Prüfen**. Erkannt werden:

| Format | Erkennung |
|---|---|
| Event-Liste (`.txt`) | Kopfzeilen ` SCHLUESSEL=Wert`, danach XML; Prüfvermerke werden übernommen |
| CSV-Export (`.csv`) | 7 Spalten ohne Kopfzeile, XML in der letzten Spalte |
| Reines XML | ein oder mehrere Telegramme hintereinander |

Ein Klick auf eine Fahrt in der Fahrtenliste öffnet ihre **Perlenschnur**: alle Halte in
Fahrtreihenfolge mit Name (sofern gesendet), Soll- und Prognosezeiten, Abweichung, Merkmalen
(Durchfahrt, Ein-/Aussteigeverbot) und den Befunden am Halt. Je Halt lassen sich alle Meldungen
aufklappen; die Telegramme sind verlinkt. In der Fahrtenliste steht je Fahrt die Anzahl der
Halte je Perlenfarbe; ein Klick auf eine Spaltenüberschrift sortiert die Liste. Über der Liste
filtern eine Suche (Linie, Richtung, Fahrt; mehrere Wörter müssen alle vorkommen) und eine Auswahl
(mit Fehlern, mit Fehlern oder Warnungen, ohne Echtzeit, fällt aus); die Einstellung bleibt beim
Zurückblättern erhalten.

**Echtzeit je Linie** zeigt je Linie den Anteil der Halte, deren letzte Meldung eine Prognose oder
Ist-Zeit enthält, und die Fahrten ganz ohne Echtzeit; die Kachel oben zeigt den Wert über alle
Fahrten. Gezählt wird unabhängig von Befunden (ein Halt mit Befund behält seine Echtzeit).

**Kommunikation** zeigt je Dienst und Art (Status, DatenBereit, DatenAbrufen, Abo …) Anfragen,
Antworten, fehlende Antworten und Antwortzeiten, dazu den Takt der Status-Abfragen, Lücken und
Neustarts des Partners (Regeln D1–D4).

**Anzeiger (DFI)** erscheint, wenn der Mitschnitt DFI-Daten enthält: je Anzeiger (AZBID) Abo,
Abfahrten, Meldungen, Anteil mit Status „Ist“, erste/letzte Meldung und Befunde der Regeln E1–E6.
Abonnierte Anzeiger ohne Abfahrten stehen mit 0 (rot) in der Liste – Klick auf „Abfahrten“ sortiert
sie nach oben.

**Test-Anzeiger:** Klick auf eine AZBID zeigt die nachgebaute Tafel des Anzeigers. Mit dem Zeitregler
wählst du die Uhrzeit im Mitschnitt; „Abspielen“ lässt die Zeit im Zeitraffer laufen (1 Sekunde =
1 Minute). Regeln der Tafel: `docs/pruefregeln.md`, Abschnitt „Test-Anzeiger“. Dieselbe
Abfahrt mit zwei Fahrtkennungen ist rot als „doppelt“ markiert (Regel E6).
Rechts neben der Tafel (sie bleibt beim Blättern stehen) stehen zugeklappt die VDV-Meldungen, aus
denen sie gebaut ist. Tafelzeile und Meldung tragen dieselbe Nummer im Kreis derselben Farbe; der Kopf
der Meldung zeigt die Zeile so, wie sie auf der Tafel steht. Überfahren mit der Maus hebt das
Gegenstück hervor. Ein Klick auf Tafelzeile oder Meldungskopf markiert beide mit dickem Rahmen, klappt
das XML und die früheren Meldungen auf und blendet den Rest blass; ein zweiter Klick hebt das auf.
Auf schmalen Fenstern (unter 1100 Pixel) stehen die Meldungen unter der Tafel.

**Bei RMV nachsehen** (auf der Seite einer Fahrt) fragt die RMV-Fahrgastinformation ab und zeigt je
Halt, was Fahrgäste dort sehen: Echtzeit (Prognose oder vom RMV korrigiert), Abweichung zur letzten
ITCS-Prognose, Steig, Ausfall. Voraussetzungen: Mitschnitt mit DHIDs als HaltID (z. B.
`de:06434:2349:1:1`), Fahrt vom heutigen Tag (ältere Fahrten zeigen nur das Soll) und ein
RMV-Schlüssel. Der Schlüssel steht in `%LOCALAPPDATA%\VDV-View\rmv-zugang.txt` (nur der Schlüssel,
eine Zeile) oder in der Umgebungsvariable `VDV_VIEW_RMV_ZUGANG` – nie im Repository. Abgefragt wird
nur auf Knopfdruck (drei Abfragen je Fahrt).

**Als Excel herunterladen** (oben im Prüfergebnis) liefert eine Arbeitsmappe mit den Blättern
Übersicht, Befunde (mit Linie und Fahrt), Linien (Echtzeit-Quote), Fahrten (wie die Fahrtenliste) und Halte (je Fahrt die
Perlenschnur: Soll, letzte Prognose, Status, Abweichung, Perlenfarbe, Befunde am Halt). Zeiten in
Ortszeit; alle Tabellen mit Filter und fixierter Kopfzeile.

Die VDV-Version wird erkannt (Vorgabe > Prüfvermerk > Probe gegen alle Schemas; bei Gleichstand
die älteste, strengste). Im Ergebnis lässt sie sich umstellen. Ergebnisse liegen nur im
Arbeitsspeicher (die letzten 5).

Einstellungen (optional, als Umgebungsvariablen, siehe `.env.beispiel`):

| Variable | Bedeutung | Standard |
|---|---|---|
| `VDV_VIEW_DATEN` | Ordner mit Mitschnitten (echte Daten) | `~/vdv-view/mitschnitte` |
| `VDV_VIEW_QUELLEN` | Ordner für VDV-Schriften und XSD | `~/vdv-view/quellen` |
| `VDV_VIEW_PORT` | Port der Oberfläche | `8453` |
| `VDV_VIEW_PROTOKOLL_STUFE` | `DEBUG`, `INFO`, `WARNING` | `INFO` |

**Echte Mitschnitte und die VDV-Schriften gehören nie ins Repository** (ein Test prüft das).

## Prüfen (wie in der CI)
```bash
tools/pruefen.sh
```
Führt aus: `ruff format --check`, `ruff check`, `mypy` (streng), `pytest` – inklusive
Oberflächentest im echten Browser. Beim ersten Mal den Browser installieren:
`uv run playwright install chromium`. Screenshots landen in `build/screenshots/`.

Snapshots nur bewusst aktualisieren und den Unterschied danach in git lesen:
```bash
VDV_VIEW_SNAPSHOTS_AKTUALISIEREN=1 uv run pytest
```

## Aufbau
| Bereich | Ordner/Dateien |
|---|---|
| Code | `src/vdv_view/` (`app.py` Oberfläche, `server.py`, `start.py` Start, `quellen.py` VDV-Quellen) |
| Vorlagen/Stil | `src/vdv_view/vorlagen/`, `src/vdv_view/statisch/` |
| Tests | `tests/` (`testdaten.py` erzeugt künstliche Mitschnitte, `snapshot.py`) |
| Werkzeuge | `tools/pruefen.sh` |
| Doku | `docs/` (`pruefregeln.md`, `entscheidungen.md`, `betrieb.md`) |

## Betrieb
Kein Server – siehe [`docs/betrieb.md`](docs/betrieb.md) für Aktualisieren und Sichern.

## Code-Stil
Siehe `CLAUDE.md` › Code-Stil; Konfiguration von ruff und mypy in `pyproject.toml`.
Namen im Code auf Deutsch, nah an den VDV-Begriffen.

## Entscheidungen
Siehe [`docs/entscheidungen.md`](docs/entscheidungen.md).
