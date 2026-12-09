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
Auf der Startseite einen oder mehrere Mitschnitte hochladen (höchstens 20 Dateien, je 300 MB; beim Prüfen braucht das Programm etwa das 15-Fache der Dateigröße an Arbeitsspeicher)
oder Telegramme in das Textfeld einfügen, dann **Prüfen**. Erkannt werden:

| Format | Erkennung |
|---|---|
| Event-Liste (`.txt`) | Kopfzeilen ` SCHLUESSEL=Wert`, danach XML; Prüfvermerke werden übernommen |
| CSV-Export (`.csv`) | 7 Spalten ohne Kopfzeile, XML in der letzten Spalte |
| Reines XML | ein oder mehrere Telegramme hintereinander |

**Prüfergebnis**: oben die Zahlen-Kacheln (Klick führt zum passenden Bereich), darunter Reiter:
Übersicht (Eingabe, Version, Zeitleiste, Echtzeit je Linie) · Fahrten (vorgewählt) · Befunde (mit
Mängelbericht und Probleme je Objekt) · RMV · Kommunikation (Anfragen/Antworten, Telegramme nach Art,
Meldungen des Werkzeugs) · DFI (nur mit Anzeigern). Der Reiter steht in der Adresse (`#befunde`), der
Zurück-Knopf und Links auf Abschnitte (z. B. `#rtprobleme`) öffnen den richtigen Reiter. Erklärungen zu
Überschriften stehen hinter dem kleinen „i“.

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
Ein Steigwechsel steht als ~~alter~~ **neuer** Steig auf der Tafel (Regel E8); die Excel-Datei hat im
Blatt „Abfahrten“ die Spalten „Steig“ (erste Meldung) und „Steig zuletzt“.
Rechts neben der Tafel (sie bleibt beim Blättern stehen) stehen zugeklappt die VDV-Meldungen, aus
denen sie gebaut ist. Tafelzeile und Meldung tragen dieselbe Nummer im Kreis derselben Farbe; der Kopf
der Meldung zeigt die Zeile so, wie sie auf der Tafel steht. Überfahren mit der Maus hebt das
Gegenstück hervor. Ein Klick auf Tafelzeile oder Meldungskopf markiert beide mit dickem Rahmen, klappt
das XML und die früheren Meldungen auf und blendet den Rest blass; ein zweiter Klick hebt das auf.
Auf schmalen Fenstern (unter 1100 Pixel) stehen die Meldungen unter der Tafel.

**Haltestellennamen** kommen aus dem Mitschnitt (`HaltestellenName` im IstHalt, Soll-Halte aus
REF-AUS, bei DFI `StartHst`/`ZielHst` mit langem Namen). Für Halte ohne Namen kannst du eine eigene
Liste hinterlegen: `%LOCALAPPDATA%\VDV-View\haltestellen.csv` (oder Pfad in der Umgebungsvariable
`VDV_VIEW_HALTESTELLEN`), zwei Spalten HaltID und Name, Trenner `;`, `,` oder Tab, mit oder ohne
Kopfzeile; bei mehr Spalten werden die Spalten `HaltID` (oder `DHID`) und `Name` genommen. Ein im
Mitschnitt gesendeter Name geht vor. Im Prüfergebnis steht, wie viele Namen woher kommen; Anzeiger
heißen wie ihre Haltestelle.

**Haltestellenverzeichnis (ZHV)**: Liegt der CSV-Export der ZHV unter `%LOCALAPPDATA%\VDV-View\zhv.csv`
(oder Pfad in `VDV_VIEW_ZHV`), prüft VDV-View jede DHID der Ist-Fahrten (Regeln H1–H3): nicht in der
ZHV (oft nur der Steig, z. B. `:1:2` statt `:1:1`), laut ZHV außer Betrieb, Ersatzhalt („(Ersatz)“ im
Namen). Solche Halte können nachgelagerte Systeme oft nicht umschlüsseln. Gelesen werden nur die
Zeilen der Haltestellen im Mitschnitt (gut 1 s für die ganze ZHV). Im Prüfergebnis steht unter
„Haltestellenverzeichnis“, wie viele DHIDs geprüft wurden. Die ZHV gehört wie alle echten Daten nicht
ins Repository.

**RMV-Echtzeitstatistik** (Knopf im Reiter RMV des Prüfergebnisses, nur auf dem Notebook): holt die öffentliche
HAFAS-Seite „Realtime Statistik“ des RMV (Ansicht „alle Fahrten“, ohne Schlüssel; andere Adresse in
`VDV_VIEW_RTSTATISTIK`, nur https) und prüft den Mitschnitt damit neu. Jede RMV-Fahrt-ID
(`MMTT-<FahrtBezeichner>#<Quelle>`) wird über FahrtBezeichner und Betriebstag einer Fahrt des
Mitschnitts zugeordnet. Die Fahrtenliste zeigt dann die RMV-Verspätung (rot bei Abweichung), die
Fahrtseite dazu den nächsten Halt und die Verspätung dort im Mitschnitt. Regeln R1 (Verspätung weicht
ab 3 min ab) und R2 (Fahrt unterwegs, fehlt aber bei der RMV); RMV-Fahrten derselben Quelle, die im
Mitschnitt fehlen, stehen aufklappbar im Reiter RMV. Die Seite zeigt nur den
aktuellen Stand – sinnvoll ist der Abgleich für einen Mitschnitt, der bis eben läuft.
Derselbe Knopf holt auch die Seite „Nicht gefundene Fahrten“ (`staType=trouble`, Adresse in
`VDV_VIEW_RTPROBLEME`): Fahrten, die die RMV nicht oder nur mit Problemen zuordnen kann, mit Grund und
den Rohzeilen, die bei der RMV ankamen; die Zeile, an der es scheitert, ist rot. Für die Quellen des
Mitschnitts zeigt der Abschnitt „Bei der RMV nicht zugeordnet“ alle diese Fahrten und die markierten
Halte; im Mitschnitt markieren R3 (Fahrt) und R4 (Halt bzw. Gleis, mit Objekt für „Probleme je
Objekt“, also neben dem ZHV-Ergebnis) die Stellen.
Als Drittes holt der Knopf „Ausfälle/Zusatzfahrten“ (`staType=canrt`, Adresse in
`VDV_VIEW_RTAENDERUNGEN`): Fahrten mit Ausfall, Zusatzfahrt oder Umleitung bei der RMV bekommen in der
Fahrtenliste und auf der Fahrtseite ein Kennzeichen „RMV: …“; R5 meldet einen abweichenden Ausfall,
R6 eine abweichende Zusatzfahrt. Gleiche FahrtBezeichner gibt es bei mehreren Lieferanten (RMS:
`TTMMJJ_Linie_Nr`) – als Quellen des Mitschnitts gelten die der Verspätungsseite, sonst die mit den
meisten Treffern.
Die Infozeilen verlinken auf „RMV-Abgleich je Fahrt“: je Fahrt des Mitschnitts der Wert der RMV
(Verspätung, Zuordnung mit Grund und roter Rohzeile, Kennzeichen), der Wert im Mitschnitt und die
Befunde R1–R6 im Klartext. Die Fahrtenliste lässt sich nach „RMV: auffällig“, „RMV: nicht zugeordnet“
und „RMV: Ausfall/Umleitung“ filtern. „Bei der RMV nicht zugeordnet“ zeigt alle Fahrten der Seite,
vorgewählt die Quellen des Mitschnitts; die Auswahl darüber wechselt auf alle oder eine Quelle (Quelle
= letzter Teil der RMV-Fahrt-ID).

**RMV-Probleme** (Knopf auf der Startseite, Seite `/rmv`): holt dieselben drei Seiten ohne Mitschnitt
und zeigt nicht gefundene Fahrten mit Rohzeilen, Ausfälle/neue Fahrten und Verspätungen (größte zuerst),
jeweils filterbar nach Quelle (z. B. DBRM) und Text. Nur der letzte Stand bleibt im Arbeitsspeicher.

**Probleme je Objekt** (im Reiter Befunde unter den Befunden): Befunde zu Halten und Linien (H1–H3, R4,
Zuordnungsfehler W1, Halt nicht in der Soll-Fahrt C10) je Quelle (Lieferant laut Mitschnitt), Regel und
Objekt – mit Anzahl Fahrten und Befunde, Linien und Zeitraum; aufgeklappt der Text und die Fahrten.

**Bei RMV nachsehen** (auf der Seite einer Fahrt) fragt die RMV-Fahrgastinformation ab und zeigt je
Halt, was Fahrgäste dort sehen: Echtzeit (Prognose oder vom RMV korrigiert), Abweichung zur letzten
ITCS-Prognose, Steig, Ausfall. Voraussetzungen: Mitschnitt mit DHIDs als HaltID (z. B.
`de:06434:2349:1:1`), Fahrt vom heutigen Tag (ältere Fahrten zeigen nur das Soll) und ein
RMV-Schlüssel. Der Schlüssel steht in `%LOCALAPPDATA%\VDV-View\rmv-zugang.txt` (nur der Schlüssel,
eine Zeile) oder in der Umgebungsvariable `VDV_VIEW_RMV_ZUGANG` – nie im Repository. Abgefragt wird
nur auf Knopfdruck (drei Abfragen je Fahrt).

**Zeitleiste** (im Prüfergebnis, nur mit Empfangszeiten): je Dienst die Telegramme pro Zeitabschnitt
(1 bis 60 min, je nach Länge des Mitschnitts), darunter die Befunde in der Farbe des schwersten,
gestrichelte Linie = Neustart des Partners (`StartDienstZst`). Klick auf eine Säule öffnet das erste
Telegramm des Abschnitts. Beim Test-Anzeiger zeigt ein Streifen unter dem Regler die Meldungen je
Minute (farbig mit Befund); Klick stellt den Regler auf diese Minute.
Ereignisse des Überwachungswerkzeugs ohne XML (CSV-Export: `SUBSCRIPTION_FAILURE`, `SYSTEM_LOG`,
`CONNECTION_ERROR`, `CONTENT_ERROR` …) stehen in einer eigenen Zeile „Werkzeug“ (rot = Fehler); Abo-Störungen
zusätzlich als senkrechte Linie.

**Meldungen des Überwachungswerkzeugs** (Abschnitt im Prüfergebnis): Texte ins Deutsche übersetzt (Original
im Tooltip), gleiche Meldungen zusammengefasst und gruppiert: „Abo und Verbindung“ (Abo-Ereignisse eines
Dienstes mit weniger als 2 min Abstand = eine Störung), Zuordnungsfehler der Datendrehscheibe je Linie
(fehlender Halt bzw. Linienname, mit Links auf die betroffenen Fahrten), Inhaltsfehler (Schemaprüfung des
Werkzeugs). Daraus die Befunde W1 (Zuordnungsfehler, je Fahrt am Halt der Perlenschnur), W2 (Abo-Störung; Abo-Erneuerung mit VDV-Antworten ok als Hinweis)
und W3 (Inhaltsfehler), siehe `docs/pruefregeln.md`. In Excel die Blätter „Werkzeug Übersicht“ (eine Zeile
je zusammengefasster Meldung) und „Werkzeug“ (jedes Ereignis mit Gruppe, deutschem Text und Original, Text
bis 2000 Zeichen).

**Soll-Ist mit REF-AUS** (wenn der Mitschnitt REF-AUS enthält): fehlende und nie gemeldete Fahrten,
abweichende Halte und Sollzeiten (Regel C10). In der Perlenschnur steht am Halt der Steig aus AUS,
bei Wechsel ~~alt~~ **neu**, und in Klammern der Soll-Steig aus REF-AUS, wenn er abweicht (Regel C13);
Excel-Blatt „Halte“ mit den Spalten „Steig“ und „Steig Soll“.

**Regelnamen:** Überall steht neben dem Kürzel ein sprechender Name, z. B. „C12 · Ist-Zeit in der
Zukunft“ (Liste: Spalte „Name“ in `docs/pruefregeln.md`; Excel-Spalte „Regelname“).

**Abfahrt als Planzeit:** Meldet das Bordgerät einen Halt als `Geschaetzt` mit der Ankunft beim Empfang
und der Planzeit als Abfahrt, zeigt die Perlenschnur die Abfahrt grau mit „(Plan)“ und die Abweichung aus
der Ankunft („vermutlich ohne Halt“); C12 nennt diese Ursache, C15 meldet, wenn der Bus am nächsten Halt
ist, bevor er am vorigen abgefahren sein soll. Hintergrund und Frage an den Betreiber:
`docs/pruefregeln.md`, Abschnitt „Muster: Abfahrt als Planzeit“.

**Vergleichen** (im Prüfergebnis, sobald mehrere Prüfungen offen sind): eine frühere Prüfung wählen,
z. B. vor einer Korrektur beim Hersteller. Die Seite zeigt je Regel die Anzahl vorher/nachher und je
Befundmuster, ob es weg, neu oder geblieben ist. Befunde gelten als gleich, wenn Regel, Schwere und Text
übereinstimmen; Uhrzeiten, Datumsangaben und Sekundenwerte im Text zählen nicht. Es bleiben die letzten
5 Prüfungen im Speicher.

**Befundliste**: eine aufklappbare Zeile je Regel (schwerste zuerst) mit Kurzbeschreibung und Anzahl;
darin die Befundgruppen. C2, C8, C9, C12 und fahrtbezogene C10-Befunde sind je Linie zusammengefasst
(„Linie 363: …“), die Einzelbefunde mit Telegramm und Perlenschnur aufklappbar. Filter über der Liste:
Suche (Text, Linie, Fahrt, Halt), Regel, Schwere, „Quittierte ausblenden“; die Einstellung und die
aufgeklappten Regeln bleiben für die Sitzung erhalten.

**Quittieren** (Spalte „Quittung“ der Befundtabelle): einen bekannten Mangel mit Vermerk markieren,
z. B. „gemeldet an Hersteller am 08.12., Ticket 4711“, wahlweise für alle Befunde der Regel. Die Zeile
erscheint dann grau, auch in späteren Prüfungen (gleiche Regel, gleicher Text ohne Uhrzeiten); „aufheben“
nimmt die Quittung zurück. Eine Quittung für eine Liniengruppe gilt für alle ihre Befunde. Die Excel-Datei zeigt sie in den Spalten „Quittiert“ und „Quittiert am“.
Ablage: `%LOCALAPPDATA%\VDV-View\quittungen.json` oder `VDV_VIEW_QUITTUNGEN`. Eine unlesbare
Datei wird vor dem nächsten Speichern als `quittungen.json.kaputt-<Zeit>` aufgehoben.

**Mängelbericht** (im Reiter Befunde, aufklappbar über der Befundliste): ganze Regeln oder einzelne Befunde
ankreuzen, optional eine Anmerkung schreiben, „Mängelbericht erstellen“. Der Bericht öffnet sich in
einem neuen Fenster: Kopfdaten des Mitschnitts, je Regel Beschreibung und Kapitel, bis zu 5 Belege mit
XML-Ausschnitt (Zeilennummern wie im Telegramm, Befundzeile hervorgehoben) und die Liste aller
gewählten Befunde. „Drucken / als PDF speichern“ oder „Als HTML-Datei herunterladen“ – die Datei ist
eigenständig und lässt sich so weitergeben.

**Als Excel herunterladen** (oben im Prüfergebnis) liefert eine Arbeitsmappe mit den Blättern
Übersicht, Befunde (mit Linie und Fahrt), Linien (Echtzeit-Quote), Fahrten (wie die Fahrtenliste) und Halte (je Fahrt die
Perlenschnur: Soll, letzte Prognose, Status, Abweichung, Perlenfarbe, Befunde am Halt). Mit DFI-Daten
kommen Anzeiger (wie die Übersicht) und Abfahrten (je Abfahrt letzte Meldung und alle Befunde E1–E7)
dazu, mit Abo-Ablauf das Blatt Kommunikation (Antwortzeiten, Status-Takt, Lücken, Neustarts). Zeiten in
Ortszeit; alle Tabellen mit Filter und fixierter Kopfzeile.

Die VDV-Version wird erkannt: Vorgabe > `XSDVersionID` aus AboAnfrage/AboAntwort > Prüfvermerk > Probe
gegen alle Schemas. Die Probe (bis 200 Telegramme) verteilt sich gleichmäßig auf alle Telegrammarten, damit
auch Antworten vertreten sind; es gewinnt die höchste Quote gültiger Telegramme, bei Gleichstand die
Version mit weniger Fehlermeldungen, danach die älteste (strengste). Nach der vollen Prüfung warnt die
Seite zusätzlich, wenn die Mehrheit der A2-Befunde (mindestens 5) auf eine andere Version deutet und diese
in der Probe nicht schlechter abschneidet. Im Ergebnis lässt sie sich umstellen. Kennt die geprüfte Version ein Element
gar nicht, das eine andere Version kennt, endet der A2-Befund mit „… gibt es in 2.3.2b nicht, erst ab 2015a:
VDV-Version prüfen“. Der Mängelbericht nennt Version und Grund (erkannt, von Hand gewählt, Prüfvermerk)
und warnt oben, wenn eine andere Version deutlich mehr Telegramme gültig macht. Ergebnisse liegen nur im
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
