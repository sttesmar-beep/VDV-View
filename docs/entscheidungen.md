# Entscheidungen

Warum etwas so gebaut ist. Neueste oben. Je Eintrag: Datum · Entscheidung · Begründung · verworfene Alternative.

| Datum | Entscheidung | Begründung | Verworfen |
|---|---|---|---|
| 2026-12-07 | Echtzeit-Quote je Linie = Anteil der Halte, deren letzte Meldung eine Prognose oder Ist-Zeit hat; unabhängig von Befunden gezählt | Perlenfarbe zeigt bei Befunden die Schwere und verdeckt die Echtzeit; die letzte Meldung entspricht dem, was zuletzt bei Fahrgästen ankommt | Quote aus den Perlenfarben; Anteil der Fahrten statt der Halte |
| 2026-12-07 | Excel-Export mit vier Blättern (Übersicht, Befunde, Fahrten, Halte); Zeiten in Ortszeit; Texte nie als Formel | Halte-Blatt nutzt dieselbe Perlenschnur wie die Oberfläche (eine Berechnung); Excel kennt keine Zeitzonen; Inhalte aus Telegrammen mit „=“ dürfen keine Formel werden | ein Blatt je Fahrt (bei 236 Fahrten unhandlich); CSV-Export |
| 2026-12-07 | Plausibilität C1–C3 je Meldung, C2 unter 60 s nur Hinweis | Prognosen verschiedener Meldungen widersprechen sich legitim; Sekundensprünge (echte Daten: 40 von 79 Rücksprüngen unter 60 s) sind eher Rundung als Fehler | Vergleich über alle Meldungen der Fahrt; jeder Rücksprung als Fehler |
| 2026-12-07 | Versionswarnung: Probe (bis 200 Telegramme) läuft immer; Warnung, wenn eine andere Version ≥ 10 Prozentpunkte mehr Telegramme gültig macht, mit Knopf „Neu prüfen mit …“ | Falsch gewählte Version (z. B. 3.1.0 für 2.x-Daten) erzeugt tausende Scheinfehler; Schwelle 10 Punkte, damit echte Fehler (z. B. 2 % fehlende DatenVersionID unter 2015a) keine Warnung auslösen | nur Hinweis ohne Knopf; Version automatisch umstellen |
| 2026-12-07 | Schemameldungen (libxml2, englisch) per Mustertabelle ins Deutsche übersetzen; Original als Tooltip | Meldungen müssen für den Auftraggeber verständlich sein; unbekannte Muster bleiben unverändert sichtbar | englische Meldungen; maschinelle Übersetzung |
| 2026-12-07 | Perlenschnur: Halte nach Sollzeit ordnen; Halte ohne Sollzeit bleiben hinter ihrem Vorgänger; gleiche HaltID mit > 30 min Abstand = eigener Halt (Ringlinie) | Teilmeldungen echter Mitschnitte nennen einzelne Halte mit Lücken – Einsortieren nur nach Meldungsreihenfolge ergab in 15 von 366 Fahrten eine falsche Reihenfolge | nur Meldungsreihenfolge; nur Komplettfahrten |
| 2026-12-07 | Befunde über die Zeilennummer Fahrt und Halt zuordnen | Funktioniert für Schemafehler (A2) und Fachregeln gleich; keine zweite Zuordnungslogik | Zuordnung je Regel |
| 2026-12-07 | Perlenschnur senkrecht als HTML/CSS statt SVG | Lange Fahrten (30+ Halte) mit Namen und aufklappbaren Meldungen bleiben lesbar und per Test prüfbar | waagerechte SVG-Schnur |
| 2026-12-07 | Drei Eingabeformate (Event-Liste, CSV-Export, reines XML), Upload oder Textfeld | So liegen die Mitschnitte vor; Einfügen einzelner Telegramme für schnelle Prüfungen | nur Event-Liste |
| 2026-12-07 | Versionserkennung: bei Gleichstand die älteste (strengste) Version | Strengere Prüfung übersieht weniger; Version im Ergebnis umstellbar | neueste passende Version |
| 2026-12-07 | Prüfergebnisse nur im Arbeitsspeicher (letzte 5) | Echte Betriebsdaten sollen nicht auf der Platte landen | Ablage in Dateien/SQLite |
| 2026-12-07 | Zurück zur Browser-Oberfläche; exe und eigenes Fenster entfernt (ersetzt die beiden Einträge darunter) | Firmenrichtlinie auf dem Notebook blockiert die unsignierte exe (Start ohne Protokoll); Browser-Start über `python -m` funktioniert ohne Freigabe der IT | exe signieren oder IT-Freigabe einholen |
| 2026-12-07 | Auslieferung als exe in Ordner-Variante, ohne UPX, gebaut in der CI (windows-latest) | Ein-Datei-exe entpackt nach Temp und wird von Virenscannern/Richtlinien öfter blockiert; Bauen nur unter Windows möglich | Ein-Datei-exe; Bauen auf dem Notebook |
| 2026-12-07 | Eigenes Programmfenster mit pywebview (Edge WebView2) statt Browser | Wunsch des Auftraggebers; bestehende HTML/SVG-Oberfläche und Tests bleiben nutzbar | Qt/PySide6 (große exe, Oberfläche neu), Tkinter (Perlenschnur mühsam) |
| 2026-12-07 | Kommunikationsebene als eigene Prüfstufe (d) | Abo-Ablauf (DatenBereit → DatenAbrufen, Status) ist im Mitschnitt enthalten und fehleranfällig | nur Fahrtinhalte prüfen |
| 2026-12-07 | Eingabe: Event-Liste des Überwachungswerkzeugs, später reine XML-Dateien | So liegen die Mitschnitte vor; Kopfzeilen liefern Zeit, Richtung und Antwortzeit | nur reine XML-Dateien |
| 2026-12-07 | Alle VDV-Versionen 2.3–3.1.0; Version je Mitschnitt erkennen, zuerst V2015a umsetzen | Echte Daten sind V2015a; falsches Schema erzeugt tausende Scheinfehler (Probe: 3.1.0 gegen V2015a-Daten) | nur v3.1.0 |
| 2026-12-07 | VDV-Schriften/XSD per Befehl `vdv-view-quellen` vom VDV laden, nicht ins Repository | Repository bleibt frei von fremden Dokumenten; jederzeit neu ladbar | Dateien einchecken |
| 2026-12-07 | Datenhaltung: keine Datenbank; Mitschnitte werden je Lauf frisch eingelesen | Werkzeug liest nur, keine eigenen Daten; weniger Betrieb | SQLite – erst, wenn Mitschnitte zu groß werden |
| 2026-12-07 | Namen im Code: Deutsch | VDV-Begriffe sind deutsch; eine Sprache durchgängig | Englisch (hätte VDV-Begriffe übersetzt oder gemischt) |
| 2026-12-07 | Anmeldung: keine | Einzelner lokaler Nutzer, Oberfläche nur auf `127.0.0.1` | Eigene Konten – unnötig ohne Netzzugriff |
| 2026-12-07 | Hosting: nur lokal auf dem Notebook, kein Server, kein HTTPS | Ein Nutzer, echte Betriebsdaten bleiben lokal | Eigener Server – kein Bedarf |
| 2026-12-07 | Technik: Python 3.12, uv, lxml, FastAPI + HTML-Vorlagen + SVG, openpyxl; ruff, mypy, pytest, Playwright | Wunsch Python; lxml kann XSD-Prüfung; SVG-Perlenschnur frei gestaltbar und per Screenshot/Snapshot testbar | Streamlit – Perlenschnur schwer zu gestalten und zu testen |
