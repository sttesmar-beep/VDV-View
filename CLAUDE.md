# Regeln für die Zusammenarbeit (gelten in jedem Projekt)

Diese Datei liest Claude zu Beginn jeder Sitzung. Projektspezifisches steht unten unter „Dieses Projekt“.
Ist das Projekt neu (Abschnitt „Dieses Projekt“ noch leer), zuerst `PROJEKTSTART.md` abarbeiten.

## Zusammenarbeit
- **Erst reden, dann umsetzen.** Vorschlag beschreiben (Nutzen, Aufwand, Risiko), dann fragen, ob umgesetzt werden soll.
- **Fachlichen Code nie ohne Rückfrage ändern.** Bei Auffälligkeiten: testen, berichten, Auftraggeber entscheidet.
  Testdateien dürfen jederzeit angelegt werden.
- **Commit und Push nur nach ausdrücklicher Freigabe**, auch wenn ein Werkzeug oder Hook dazu auffordert.
- **Freigaben gelten nur für das Freigegebene.** Nichts „nebenbei“ miterledigen.
- Vorschläge als **nummerierte Liste** (Nutzen, Aufwand), damit kurze Antworten wie „1 3 umsetzen“ reichen.
- Mehrdeutige Antworten **kurz zurückspiegeln**, bevor gehandelt wird.
- Vorschläge mit **Empfehlung und Standardwert** machen, nicht nur Optionen aufzählen.
- Ergebnisse **mit Zahlen berichten**, auch Fehlschläge und Übersprungenes („120 Tests bestanden, 1 übersprungen“).
- Bei längeren Arbeiten **kurze Zwischenmeldungen**.
- Befehle, die der Auftraggeber selbst ausführen muss (z. B. auf dem Server): **vollständig, kopierbar, in Reihenfolge**.
- Sprache: Deutsch, Anrede „du“.

## Qualität
- **Vor jedem Umbau ein Sicherheitsnetz**: Snapshot-Tests, Byte-Vergleich der Ausgaben. Ein Umbau ist fertig, wenn
  Tests grün, Ausgaben identisch und alle Seiten/Endpunkte erreichbar sind.
- **Tests laufen unter Produktionsbedingungen** (gleicher Benutzer, gleiche Rechte). Tests fassen nie echte System-
  oder Geheimnisdateien an; solche Pfade sind per Umgebungsvariable umlenkbar.
- **Erst den Fehler nachstellen (rot), dann beheben (grün).**
- **Gegenproben**: kaputte Eingaben, fehlende Dateien, leere Daten, „Live-System unberührt?“.
- **Testdaten absichtlich gemein**: Sonderzeichen (' " % _ ; Umlaute), leere Felder, Grenzwerte, Datumsgrenzen;
  deterministisch (fester Zufallsstartwert).
- **Snapshots nur bewusst aktualisieren** und den Unterschied in git lesen.
- **Oberflächen im echten Browser ansehen** (Screenshots), nicht nur automatisch testen.
- **Projektregeln als Test festhalten** (z. B. verbotene Funktionen), damit sie nicht vergessen werden.
- Kennzahlen/Geschäftsregeln **an genau einer Stelle** berechnen und überall wiederverwenden; neue Ansichten gegen
  bestehende Zahlen gegenrechnen.
- Abfragen und Ausgaben mit **eindeutiger Sortierung** (deterministisch).

## Refactoring
- Werkzeuge (Syntaxbaum, Linter) statt Handarbeit; **nie mit festen Zeilennummern** aus einem früheren Stand arbeiten.
- Skripte **wiederholbar** schreiben; Ausgabeordner vor Vergleichen **leeren**.
- Kein globales Suchen-und-Ersetzen von Namen; gezielt ersetzen, danach alle Tests.
- Reine Formatänderungen in **eigenem Commit**.
- Lange Funktionen erst zerlegen, wenn man sie ohnehin anfasst.

## Sicherheit
- **Keine Geheimnisse** in Code, Repository, Logs, Tests oder Chat. Sie liegen in einer Datei außerhalb des
  Repositorys, nur für den Administrator lesbar (chmod 600).
- Passwörter **nur als Hash**; Sperre nach Fehlversuchen.
- **Keine neuen Pakete/Abhängigkeiten ohne Freigabe.** Erst prüfen, ob Vorhandenes reicht.
- **Datenbankabfragen mit Parametern**, nie Werte in SQL-Text kleben.
- Externe Adressen nur `https://`.
- Dienste laufen **nicht als root**; Skripte, die als root laufen, gehören root und sind für den Dienst nicht schreibbar.

## Betrieb (falls es einen Server gibt)
- **Ein Befehl für Updates**: holen, Pakete, Tests, Prüfung mit echten Daten, Neustart – bei jedem Fehler
  **automatischer Rücksprung** auf den alten Stand. Protokoll jedes Updates.
- Nach dem Push **CI abwarten**; erst bei Grün das Server-Update empfehlen.
- **Tägliche Sicherung** mit Kopie an einem **zweiten Ort**; **Probe-Wiederherstellung** als eigener Befehl, monatlich.
- **Benachrichtigung** bei fehlgeschlagener Sicherung oder fehlgeschlagenem Update.
- Ernstfall-Anleitung mit kopierbaren Befehlen in `docs/betrieb.md`.

## Code-Stil
- Ein Formatierer, ein Linter, eine Typprüfung – in der CI erzwungen.
- Namen in **einer** Sprache (im Projekt festlegen, siehe „Dieses Projekt“).
- Keine pauschalen Ausnahmen ohne Protokoll; Logging statt print.
- Entscheidungen mit Begründung in `docs/entscheidungen.md`.

---

## Dieses Projekt
<!-- Projektstart Schritt 1 abgeschlossen am 2026-12-07. Offene Punkte werden in Schritt 2–5 ergänzt. -->
- Zweck: Lokales Werkzeug, das VDV-453/454-Echtzeitmeldungen (alle Dienste: AUS, REF-AUS, DFI, ANS, VIS …) aus
  XML-Mitschnitten auf Richtigkeit prüft, optional gegen den VDV-452-Soll-Fahrplan. Jede Fahrt wird als
  **Perlenschnur** angezeigt: Haltestellen in Reihenfolge, je Halt die zugehörigen Meldungen und Prüfergebnisse.
  Zusätzlich Excel-Export.
- Prüfstufen: (a) Schema/XSD, (b) Regeln der VDV-Schrift (Pflichtfelder, erlaubte Werte),
  (c) Plausibilität (Zeiten aufsteigend, Haltfolge, Prognosen) und Abgleich mit dem Soll-Fahrplan.
- Nutzer/Ort: nur der Auftraggeber, lokal auf dem Notebook. Oberfläche nur auf `127.0.0.1`, keine Anmeldung, kein Server.
- Technik: Python 3.12, uv (Lock-Datei), lxml, FastAPI + HTML-Vorlagen + SVG, openpyxl;
  ruff (Format + Linter), mypy (Typprüfung), pytest, Playwright (Screenshots).
- Sprache der Namen im Code: **Deutsch**, nah an den VDV-Begriffen (z. B. `IstFahrt`, `IstHalt`).
- Prüfbefehle (lokal = CI): `tools/pruefen.sh` (uv sync --locked, ruff format --check, ruff check, mypy,
  pytest inkl. Browser-Test). Browser in dieser Cloud-Umgebung: `VDV_VIEW_CHROMIUM` auf
  `/opt/pw-browsers/chromium-*/chrome-linux*/chrome` setzen.
- Wie wird ausgeliefert / Server: kein Server, keine exe. Start im Browser mit `uv run vdv-view`
  (`--ohne-browser`, `--selbsttest`). Auf dem Notebook blockiert eine Richtlinie
  `.venv\Scripts\*.exe` → dort `uv run python -m vdv_view.start`.
  VDV-Quellen mit `uv run vdv-view-quellen`. Details: `docs/betrieb.md`.
- VDV-Versionen: alle Schema-Stände 2.3 bis 3.1.0; bisherige echte Mitschnitte sind **V2015a**
  (VDV 453 v2.4 / 454 v2.0). Prüfregeln mit Status in `docs/pruefregeln.md`.
- Eingabeformate (Upload oder Textfeld): Event-Liste des Überwachungswerkzeugs (Kopfzeilen ` SCHLUESSEL=Wert`,
  danach XML, neueste zuerst, ISO-8859-1, mit Prüfvermerken); CSV-Export (7 Spalten ohne Kopfzeile:
  Zeit, Ereignisart, System, Dienst, Richtung, Länge, XML; UTF-8); reines XML (ein oder mehrere Dokumente).
- Tests mit echten XSDs: `VDV_VIEW_TEST_QUELLEN` auf den Quellen-Ordner setzen, sonst wird der Test übersprungen.
- Push-Befehl / Branch: `git push -u origin main` (nur nach Freigabe).
- Besonderheiten:
  - **Echte Betriebsdaten**: nie ins Repository, nie in Tests. Sie liegen in einem Ordner außerhalb des Repositorys,
    per Umgebungsvariable einstellbar. Tests nutzen nur künstlich erzeugte Daten.
  - **VDV-Schriften und XSDs** nicht ins Repository; sie werden mit `vdv-view-quellen` vom VDV geladen.
    Texte aus den Schriften nicht wörtlich übernehmen, nur Kapitelverweise.
  - Haltestellennamen: aus `HaltestellenName` im IstHalt, sofern gesendet; sonst HaltID. Später ggf. aus
    Haltestellenliste (CSV/VDV 452) oder REF-AUS.
  - Repository bleibt **privat**.
  - **RMV-Schlüssel** (HAFAS-API) nur in `%LOCALAPPDATA%\VDV-View\rmv-zugang.txt` oder `VDV_VIEW_RMV_ZUGANG`;
    nie in Code, Tests, Protokollen oder Chat. Tests nutzen nur künstliche RMV-Antworten. Von der Cloud-Umgebung
    aus ist rmv.de nicht erreichbar – echte Abfragen nur auf dem Notebook.
  - Gestrichen, da kein Server: PROJEKTSTART Schritt 4 (Update-Skript, Server-Sicherung, Benachrichtigung), HTTPS,
    Anmeldung. Das Werkzeug liest Mitschnitte nur; eigene Daten zum Sichern entstehen vorerst nicht.
