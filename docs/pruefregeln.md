# Prüfregeln

Katalog aller Prüfungen von VDV-View. Die Texte sind eigene Zusammenfassungen; maßgeblich sind die
VDV-Schriften (laden mit `uv run vdv-view-quellen`). Kapitelangaben beziehen sich auf
**VDV 454 v3.1.0** bzw. **VDV 453 v3.1.0**, sofern nicht anders vermerkt.

**Schwere:** Fehler = verstößt gegen Schema oder Muss-Regel · Warnung = verstößt gegen Soll-Regel
oder ist sehr wahrscheinlich falsch · Hinweis = auffällig, fachlich zu prüfen.

**Status:** geplant · umgesetzt (mit Test) · zurückgestellt (mit Grund).

## Versionen
Die Schema-Version wird je Mitschnitt bestimmt: zuerst aus dem Prüfvermerk des
Überwachungswerkzeugs (`VDVVersion: V2015a`), sonst durch Probieren der Schemas, sonst von Hand.
Die Probe läuft immer: Macht eine andere Version mindestens 10 Prozentpunkte mehr Telegramme
gültig als die gewählte, zeigt das Ergebnis eine Versionswarnung mit Knopf „Neu prüfen mit …“.

| Schema | Schriften | Mit lxml prüfbar |
|---|---|---|
| 2.3.2b, 2.3f | 453 v2.3.x / 454 v1.2.x | ja |
| 2.3b, 2.3d | 453 v2.3 / 454 v1.2 | nein – SIRI-Teile unvollständig, wird geklärt |
| **2015a** | 453 v2.4 / 454 v2.0 | ja (Stand der bisherigen Mitschnitte) |
| 2017b–e | 453 v2.5–2.6.1 / 454 v2.1–2.2.1 | ja |
| 3.0.03a, 3.0.04 | 453/454 v3.0 | nein – SIRI-Teile unvollständig, wird geklärt |
| 3.1.0 | 453/454 v3.1.0 | ja |

Fachregeln (Stufen b–d) tragen in der Spalte „Ab“ die erste Version, für die sie gelten.
Die Zuordnung zu älteren Versionen wird beim Umsetzen jeder Regel in der jeweiligen Schrift geprüft.

## Stufe a – Schema
| Nr | Name | Regel | Schwere | Ab | Status |
|---|---|---|---|---|---|
| A1 | XML nicht lesbar | Jedes XML-Dokument ist wohlgeformt und im angegebenen Zeichensatz lesbar | Fehler | alle | umgesetzt (mit Test) |
| A2 | Schemafehler | Jedes Dokument ist gültig gegen das XSD der erkannten Version | Fehler | alle | umgesetzt (mit Test) |
| A3 | Prüfvermerk des Werkzeugs | Prüfvermerke des Überwachungswerkzeugs werden übernommen und mit A2 abgeglichen | Hinweis | alle | umgesetzt (mit Test) |
| A4 | Telegramm doppelt protokolliert | Doppelt protokollierte Telegramme (gleiche Zeit wie im Mitschnitt mit allen Nachkommastellen, gleiche Richtung, gleicher Dienst, byte-gleicher Inhalt) werden nur einmal geprüft; Sammelhinweis | Hinweis | alle | umgesetzt (mit Test) |

A2 bei falscher Version: Meldet der XML-Prüfer ein unerwartetes Element, das die geprüfte Version gar
nicht deklariert, eine andere geladene Version aber schon, endet der Befund mit „… gibt es in X nicht,
erst ab Y: VDV-Version prüfen“ (`pruefung.kennzeichne_versionsbefunde`). Gegenprobe RMS-RBL-Mitschnitt
gegen 2.3.2b: alle 9586 A2-Befunde so gekennzeichnet (BetreiberID, DatenVersionID, MitRealZeiten); mit
der erkannten Version 2015a 0 A2-Befunde.
Meldungen von A2 werden ins Deutsche übersetzt (`meldungen.py`); die Originalmeldung des
XML-Prüfers steht als Tooltip daneben. Prüfvermerke (A3) werden ebenso verständlich angezeigt
(„Zeile 6: In „StatusAntwort“ fehlt das Pflicht-Unterelement DatenVersionID.“), Original als
Tooltip. Die Event-Liste ist ISO-8859-1, ihre Prüfvermerke aber UTF-8 – Umlaute werden repariert.
A4: Das zweite und jedes weitere Exemplar bleibt in der Telegrammliste sichtbar („Doppel von #…“),
löst aber keine Befunde aus und zählt nicht in Fahrten, Abfahrten, Kommunikation und Zeitleiste.
Reines XML ohne Zeitangabe gilt nie als doppelt. Gegenprobe: im MITBUS-Mitschnitt (CSV) 5 von 14547
Telegrammen doppelt (gleiche Zeit bis auf die Nanosekunde, gleicher Inhalt) – vermutlich doppelt
protokolliert, nicht doppelt gesendet (ein zweiter Versand hätte eine andere Empfangszeit); die drei
anderen echten Mitschnitte ohne Doppel.

## Stufe b – Regeln der Schrift (Pflichtfelder, erlaubte Werte)
| Nr | Name | Regel | Kapitel | Schwere | Ab | Status |
|---|---|---|---|---|---|---|
| B1 | Fahrtbezug fehlt | `FahrtRef` enthält `FahrtID` oder `FahrtStartEnde` | 5.2.2.2 | Fehler | 2.x | umgesetzt (mit Test) |
| B2 | Fahrtbezug unvollständig | `FahrtRef` enthält beide (dringend empfohlen) | 5.2.2.2 | Hinweis | 2.x | umgesetzt (mit Test) |
| B3 | Status Unbekannt ohne Zeit | Prognosestatus `Unbekannt` ohne Prognosezeit | 5.2.2.3.2/4 | Fehler | 2.x | umgesetzt (mit Test) |
| B4 | Zeit ohne Zeitzone | Zeitangaben nach ISO 8601; ohne Zeitzone gilt UTC – wird gemeldet | 454 3.6, 453 6.1.2 | Hinweis | alle | umgesetzt (mit Test) |
| B5 | Partner meldet „notok“ | `Bestaetigung`/`Status` mit `Ergebnis="notok"` wird mit Fehlernummer gemeldet | 453 5.1, 6.1.10 | Warnung | alle | umgesetzt (mit Test) |

Umsetzung: B3 meldet eine gesendete Prognosezeit trotz Status `Unbekannt` (Ankunft und Abfahrt
getrennt). B4 prüft alle Elementtexte und Attribute, die wie eine ISO-Zeit ohne Zeitzone aussehen.
Die Regeln der Stufe b greifen auch ohne geladene XSDs. Befunde mit Zeilenangabe werden der Fahrt
und dem Halt zugeordnet, in deren XML die Zeile liegt (Anzeige in der Perlenschnur).

## Stufe c – Plausibilität je Fahrt (über alle Meldungen der Fahrt)
| Nr | Name | Regel | Kapitel | Schwere | Ab | Status |
|---|---|---|---|---|---|---|
| C1 | Sollzeiten nicht aufsteigend | Bei `Komplettfahrt=true` steigen die Sollzeiten in Halt-Reihenfolge an | 5.2.2.1 | Fehler | 2.x | umgesetzt (mit Test) |
| C2 | Prognose springt zurück | Prognosen ohne negativen Zeitsprung entlang der Fahrt | 6.1.13 | Fehler (unter 60 s Hinweis) | 2.x | umgesetzt (mit Test) |
| C3 | Abfahrt vor Ankunft | Am selben Halt liegt die Abfahrt nicht vor der Ankunft (Soll und Prognose) | 6.1.13 | Fehler | 2.x | umgesetzt (mit Test) |
| C4 | Fahrtstart/-ende geändert | `FahrtStartEnde` ändert sich nach der ersten Meldung nicht | 5.2.2.2.1 | Fehler | 2.x | umgesetzt (mit Test) |
| C5 | Ausfall falsch zurückgenommen | `FaelltAus` wird nur mit einer Komplettfahrt von true auf false zurückgesetzt | 5.2.2.1 | Warnung | 2.x | umgesetzt (mit Test) |
| C6 | Zusatzfahrt-Kennzeichen geändert | `Zusatzfahrt` ändert sich nach der Erstmeldung nicht | 5.2.2.1 | Warnung | 2.x | umgesetzt (mit Test) |
| C7 | Real-Zeit nachträglich geändert | Eine Zeit mit Status `Real` ändert sich später nicht (außer in Komplettfahrten: Hinweis) | 6.1.9.1 | Warnung | 2.x | umgesetzt (mit Test) |
| C8 | Fahrt nicht zu Ende gemeldet | Eine gemeldete Fahrt wird bis zum Ende gemeldet (Abbruch mitten in der Fahrt) | 6.1.6 | Hinweis | 2.x | umgesetzt (mit Test) |
| C9 | Soll-Fahrt doppelt bedient | Je Soll-Fahrt höchstens eine referenzierende Ist-Fahrt | 5.2.2.2.1 | Warnung | 2.x | umgesetzt (mit Test, Ersatzprüfung ohne REF-AUS) |
| C10 | Ist passt nicht zum Soll (REF-AUS) | Abgleich mit REF-AUS: zu jeder IstFahrt gibt es eine SollFahrt (außer `Zusatzfahrt`), jede begonnene SollFahrt wird gemeldet, Halte und Sollzeiten stimmen mit REF-AUS überein | 6.1.10/11 | Warnung; „Soll-Halt nie gemeldet“ und „Betriebstag ohne REF-AUS“ Hinweis | 2.x | umgesetzt (mit Test) |
| C11 | Halt nie als erreicht gemeldet | Ein Halt vor dem letzten Halt mit Real-Zeit wurde selbst als `Real` oder `Geschaetzt` gemeldet (sonst übersprungen, Ortung verpasst, nicht nachgemeldet) | 454 6.1.9 | Hinweis | 2.x | umgesetzt (mit Test) |
| C12 | Ist-Zeit in der Zukunft | Eine Zeit mit Status `Real` oder `Geschaetzt` liegt nicht mehr als 2 min nach dem Empfang des Telegramms (sie muss schon eingetreten sein); Sammelhinweis, wie viele C2-Fehler davon herrühren; nennt die Ursache, wenn die Abfahrt nur die eingesetzte Planzeit ist (Muster „Abfahrt als Planzeit“) | 454 6.1.9, 6.1.13 | Fehler; Sammelhinweis Hinweis | 2.x | umgesetzt (mit Test) |
| C13 | Steig gewechselt | Steig (`AbfahrtssteigText`, sonst `AnkunftssteigText`) eines Halts: Wechsel zwischen zwei Meldungen; fehlt er in einer Komplettfahrt nach einer Meldung mit Steig; weicht er vom Soll-Steig aus REF-AUS ab | 454 3.2.4, 4.7 | Hinweis (Wechsel, Soll-Abweichung), Warnung (fehlt plötzlich) | 2.x | umgesetzt (mit Test) |
| C14 | Prognose trotz „nicht möglich“ | Bei `PrognoseMoeglich=false` enthält die Meldung keine Prognose für noch nicht erreichte Halte (Status `Real`/`Geschaetzt` erlaubt) | 454 5.2.2.1, 6.1.8 | Hinweis (je Fahrt einmal, mit Anzahl der Meldungen) | 2.x | umgesetzt (mit Test) |
| C15 | Bus vor gemeldeter Abfahrt weg | Die Ist-Ankunft am nächsten Halt liegt nicht mehr als 30 s vor der Ist-Abfahrt am vorigen Halt (beide `Real` oder `Geschaetzt`) – sonst kann die gemeldete Abfahrt nicht stimmen | 454 6.1.13 | Warnung (je Fahrt einmal, mit der größten Lücke und der Zahl der Halte) | 2.x | umgesetzt (mit Test) |

Umsetzung C1–C3: Jede Meldung (IstFahrt) wird für sich geprüft, in der Halt-Reihenfolge der Meldung,
je Halt erst Ankunft, dann Abfahrt. Prognosen verschiedener Meldungen werden bewusst nicht
miteinander verglichen (sie stammen von verschiedenen Zeitpunkten). C1 nur bei `Komplettfahrt=true`.
C2 übergeht Prognosen mit Status `Unbekannt` (meldet B3). Gleiche Zeiten sind erlaubt. Zeiten
verschiedener Zeitzonen werden richtig verglichen; der Befundtext zeigt die Uhrzeit wie gesendet.
Gegenprobe mit echten Mitschnitten (V2015a): C1 und C3 ohne Befund; C2 79 Rücksprünge in 34
Meldungen, davon 40 unter 60 s (Hinweis) und 39 ab 60 s (Fehler, größter −530 s).

Umsetzung C4–C9 (über alle Meldungen einer Fahrt, `fahrtregeln.py`): C4 meldet jede Änderung von
Startzeit/Endzeit/StartHalt/EndHalt einmal. C5: ein fehlendes `FaelltAus` gilt nicht als Rücknahme.
C7 vergleicht die Ist-Zeiten (Real) je Halt der Perlenschnur; in Komplettfahrten nur Hinweis.
C8 meldet nur, wenn der Mitschnitt mindestens 15 min über das geplante Fahrtende hinaus läuft und die
letzte Meldung mindestens 10 min vor dem geplanten Ende liegt (mit kleineren Schwellen ergab die Probe
an echten Mitschnitten 42 bzw. 17 meist scheinbare Treffer). Der C8-Text zeigt Ortszeit, weil Telegramm-
zeiten (+01:00) und Mitschnittzeiten (UTC) sonst gemischt erscheinen. C9 ohne REF-AUS als Ersatz: gleiche Linie, gleicher StartHalt und
gleiche Startzeit sowie gleicher EndHalt und gleiche Endzeit bei verschiedenen Fahrtkennungen; nur Warnung,
weil Verstärkerfahrten so aussehen können. Gleicher Start mit anderem Ende ist eine Linienvariante (Probe
RTV2-Mitschnitt: von 14 Paaren mit gleichem Start endeten 13 anders, nur 1 echte Doppelung).
Enthält der Mitschnitt REF-AUS und hat jede dieser Ist-Fahrten ihre eigene Soll-Fahrt, entfällt C9 (keine
Doppelung); fehlt einer die Soll-Fahrt, bleibt C9 und C10 nennt die Fahrt ohne Soll. In der Befundliste
werden C2, C8, C9, C12 und die fahrtbezogenen C10-Befunde je Linie zu einer Gruppe zusammengefasst
(Muster in `pruefung.JE_LINIE`).
C11: „vorbei“ ist jeder Halt der Perlenschnur vor dem letzten Halt, der irgendwann `Real` war.
Abgeschlossen ist ein Halt, wenn irgendeine Meldung für ihn `Real` oder `Geschaetzt` (ohne Stopp
vorbei) meldet; Halte mit `Durchfahrt` oder `FaelltAus` zählen nicht. Befund an der letzten Meldung
des Halts mit deren Status. Gegenprobe (MITBUS): ohne `Geschaetzt` als abgeschlossen ergab die Probe
509 Scheintreffer in 79 Fahrten; so 6 Hinweise in 4 Fahrten (4× zuletzt `Unbekannt`, 2× `Prognose`).
C10 (`sollfahrten.py`) läuft nur, wenn der Mitschnitt REF-AUS (`Linienfahrplan`/`SollFahrt`) enthält;
eine spätere Lieferung derselben Fahrt ersetzt die frühere. Zuordnung über FahrtBezeichner und
Betriebstag. Ist-Fahrten von Betriebstagen ohne REF-AUS ergeben einen Sammelhinweis je Tag statt
Warnungen. „Fehlt in REF-AUS“ nur, wenn der Start der Ist-Fahrt (Startzeit aus `FahrtStartEnde`,
sonst erste Halt-Zeit) im Zeitfenster der REF-AUS liegt: frühester bis spätester Start ihrer
Soll-Fahrten je Betriebstag (über Mitternacht mit Datum angezeigt). Maßgeblich ist der Inhalt der
REF-AUS, nicht ihr Empfangszeitpunkt, denn wann ein Lieferant REF-AUS schickt, ist je Anbindung
verschieden. Fahrten außerhalb ergeben einen Sammelhinweis je Tag; Fahrten mit Soll-Fahrt werden immer
verglichen. Gegenprobe 9.12. 09:30 (Fenster 09.12. 04:05–10.12. 00:10): 2 Warnungen für Fahrten ab
03:50 und 04:03 werden zum Hinweis; RMS-RBL, 8.12. 16:41 und RTV2 unverändert. „Nie gemeldet“ nur, wenn der Start der Soll-Fahrt im Mitschnitt liegt und der Mitschnitt
mindestens 10 min danach weiterläuft. Halte: Ist-Halt nicht im Soll (Warnung), Soll-Halt in keiner
Meldung (Hinweis, Teilmeldungen nennen nicht immer alle Halte), Sollzeit anders als REF-AUS (Warnung;
bei Ringlinien zählt der zeitlich nächste Soll-Halt). Je Fahrt wird jede Abweichung einmal gemeldet.
Gegenprobe RMS-RBL (24 h, REF-AUS um 04:00 für den 08.12.): 205 Soll-Fahrten, alle 136 Ist-Fahrten
vom 08.12. zugeordnet, 108 vom 07.12. als Sammelhinweis; keine begonnene Soll-Fahrt ohne Meldung;
1 Sollzeit-Abweichung (eine von fünf Meldungen nennt Ankunft 11:02 statt 11:01).

C12 vergleicht jede `Real`-/`Geschaetzt`-Zeit mit der Empfangszeit des Telegramms (Toleranz 2 min für
abweichende Uhren; ohne Empfangszeit, z. B. reines XML, nicht prüfbar). Je Fahrt und Halt (HaltID,
Sollzeit, Ankunft/Abfahrt) nur beim ersten Auftreten ein Befund – Folgemeldungen wiederholen den Halt
mit leicht anderer Zeit (1636 statt 277 Befunde im Probe-Mitschnitt). Der Sammelhinweis zählt die
C2-Fehler, an denen ein solcher Halt beteiligt ist. Gegenprobe RMS-RBL (24 h): 279 Befunde in 60 von
244 Fahrten, 417 von 764 C2-Fehlern davon betroffen; MITBUS: 19 Befunde in 11 Fahrten, 9 von 39;
die übrigen echten Mitschnitte ohne Befund. Beispiel: Halte ohne Stopp werden mit +24 min
`Geschaetzt` gemeldet, obwohl der Bus laut `Real` der Nachbarhalte pünktlich ist.

C13 betrachtet je Halt den geltenden Steig nach jeder Meldung: Teilmeldungen (`Komplettfahrt=false`)
ohne Steig lassen den zuletzt gemeldeten gelten, nur eine Komplettfahrt ohne Steig nimmt ihn weg
(„fehlt plötzlich“). Grund: Im Mitschnitt vom 07.12. (15:52) steht der Steig nur in Komplettfahrten;
ohne diese Auslegung gäbe es 142 Warnungen in 25 von 292 Fahrten, die alle nur weggelassene Steige
sind. Das passt zu 454 Kap. 4.7: Ein weggelassenes optionales Element behält den Wert aus einer
früheren Meldung bzw. aus REF-AUS. Ein nachgereichter Steig ist kein Wechsel. Die Soll-Abweichung kommt je Halt und gemeldetem Wert
nur einmal. Perlenschnur: Steig am Halt, bei Wechsel der alte durchgestrichen, Soll-Steig gedämpft in
Klammern, wenn er abweicht; Excel-Blatt „Halte“: Spalten „Steig“ und „Steig Soll“. Gegenprobe: alle
echten Mitschnitte ohne Befund; RMS-RBL (24 h) zeigt an 132 Halten einen Soll-Steig.

C14 zählt nur Prognosezeiten mit einem Status außer `Real`/`Geschaetzt` (fehlender Status zählt mit):
`PrognoseMoeglich` sagt nur etwas über noch nicht erreichte Halte. Gegenprobe RMS-RBL (24 h): 25
Meldungen in 18 Fahrten mit `false` und Zeiten, aber alle 143 Zeiten `Real` – kein Befund; MITBUS:
1 Fahrt mit einer `Prognose`-Zeit trotz `false`; übrige Mitschnitte ohne Befund.

C15 vergleicht je Paar benachbarter Halte die letzte Ist-Abfahrt (`Real`/`Geschaetzt`) am vorigen
Halt mit der letzten Ist-Ankunft am nächsten. Liegt die Ankunft mehr als 30 s früher, ist der Bus
weg, bevor er laut Meldung abgefahren ist. Der Befund nennt das Paar mit der größten Lücke, wie weit
der Bus dort vor Plan war, ob die Abfahrt genau die Planzeit ist, und an wie vielen Halten es auftritt.

### Muster: Abfahrt als Planzeit, Bus früher dran
Kennzeichen in einer Fahrt, Halt für Halt:
- Status `Geschaetzt` (nicht `Real`), je Halt genau ein Telegramm;
- Ist-Ankunft gleich der Empfangszeit des Telegramms;
- Ist-Abfahrt genau gleich der Planzeit, obwohl die Ankunft Minuten früher liegt.

Folgen im Werkzeug: C12 (die Abfahrt liegt nach dem Empfang; der Befund nennt die Ursache
„Abfahrt als Planzeit eingesetzt, Bus früher dran (vermutlich ohne Halt)“) und C15 (der Bus ist am
nächsten Halt, bevor er am vorigen abgefahren sein soll). Die Perlenschnur zeigt solche Abfahrten grau
mit „(Plan)“ und die Abweichung aus der Ankunft.

Mögliche Ursachen: Durchfahrt ohne Halt (niemand will ein- oder aussteigen) oder ungenaue Ortung;
das Bordgerät setzt dann für die Abfahrt die Planzeit ein, weil ein Bus nicht vor Plan abfahren darf.
Frage an den Betreiber: „Wie meldet das Bordgerät einen Halt, an dem der Bus ohne Stopp vorbeifährt
oder zu früh ist? Woher stammt die Abfahrtszeit mit Status `Geschaetzt`, und warum ist sie die
Planzeit, obwohl die Ankunft früher liegt? Wäre `Durchfahrt` oder die tatsächliche Zeit richtig?“

## Stufe c (DFI) – Plausibilität je Abfahrt am Anzeiger (VDV 453)
Eine Abfahrt ist eine Fahrt an einem Anzeiger: AZBID + FahrtBezeichner + Betriebstag + HstSeqZaehler.

| Nr | Name | Regel | Kapitel | Schwere | Ab | Status |
|---|---|---|---|---|---|---|
| E1 | Anzeiger: Abfahrt vor Ankunft | Abfahrt nicht vor der Ankunft (Plan und Prognose, je Meldung) | 6.3.8.3.1 | Fehler | 2.x | umgesetzt (mit Test) |
| E2 | Anzeiger: Planzeit geändert | Planzeit (Ankunft, Abfahrt) einer Abfahrt ändert sich nicht zwischen Meldungen | 6.3.8.3.1.4, 6.3.8.3.1.6 | Warnung | 2.x | umgesetzt (mit Test) |
| E3 | Anzeiger: Ist ohne Prognose | `FahrtStatus=Ist` nur mit Prognosezeit (Ankunft oder Abfahrt) | 6.3.8.3.1.5, 6.3.8.3.1.7 | Warnung | 2.x | umgesetzt (mit Test) |
| E4 | Anzeiger: Prognose springt zurück | Prognose springt zwischen zwei Meldungen nicht zurück | 6.3.8.1 | Hinweis ab 5 min, Warnung ab 15 min | 2.x | umgesetzt (mit Test) |
| E5 | Anzeiger: Abfahrt verschwindet | Abfahrt verschwindet vor ihrer Zeit ohne Löschmeldung: `VerfallZst` liegt vor der maßgeblichen Zeit und bis dahin kommt keine neuere Meldung | 6.3.8.1, 6.3.8.2 | Hinweis | 2.x | umgesetzt (mit Test); eng gefasst, siehe unten |
| E6 | Anzeiger: Abfahrt doppelt | Dieselbe Abfahrt (Linie, Ziel, Planzeit) steht nicht mit zwei Fahrtkennungen gleichzeitig am Anzeiger | 6.3.8.3.1 | Warnung | 2.x | umgesetzt (mit Test) |
| E7 | Anzeiger: Doppelungen nach Neustart | Häufen sich E6-Warnungen nach einem Neustart des Partners (D4), wird der Neustart als vermutliche Ursache genannt (Sammelhinweis) | 453 5.1.8, 6.3.8.3.1 | Hinweis | 2.x | umgesetzt (mit Test) |
| E8 | Anzeiger: Steig gewechselt | Steig (`HaltepositionsText`) einer Abfahrt wechselt zwischen zwei Meldungen; fehlt er nach einer Meldung mit Steig, eigene Warnung | 6.3.8.3.1 | Hinweis (Wechsel), Warnung (fehlt plötzlich) | 2.x | umgesetzt (mit Test); ohne Soll-Steig, siehe unten |

Umsetzung E1–E4 (`dfi.py`): E4 vergleicht die maßgebliche Prognose (Abfahrt, sonst Ankunft)
aufeinanderfolgender Meldungen derselben Abfahrt; Prognosen nach vorn (mehr Verspätung) sind erlaubt.
Zeiten mit und ohne Zeitzone werden nicht verglichen. Übersicht „Anzeiger (DFI)“ je AZBID mit Abo,
Abfahrten, Meldungen, Ist-Anteil, Zeitraum und Befunden; abonnierte Anzeiger ohne Abfahrten stehen mit
0 Abfahrten in der Liste (stumm).
Gegenprobe mit echtem Mitschnitt (DFI, V2.3): 727 Abfahrten an 77 Anzeigern, 120 Anzeiger insgesamt
(43 stumm, 4 ohne Abo); E1–E3 ohne Befund, E4 24 Hinweise (alle 5–14 min), keine Warnung.
E6 prüft beim Eintreffen der ersten Meldung einer Abfahrt, ob dieselbe Abfahrt mit anderer Kennung
nach den Tafel-Regeln noch auf dem Anzeiger steht; Befund an der später eingetroffenen. Gegenprobe:
176 Warnungen an 69 Anzeigern, jeweils gleiche Fahrt mit geändertem letztem Teil der Fahrtkennung
(z. B. `…#803110480900` → `…#803246860900`); ein weiterer Fall zu Recht ohne Befund, weil die alte
Kennung eine Minute vor Eintreffen der neuen verfallen war.
E5 nutzt dieselbe maßgebliche Zeit wie die Tafel (Prognose, sonst Plan; Ausfälle bis zur Planzeit).
Ausbleibende Meldungen allein sind kein Befund (Hysterese; die erste Probe „letzte Meldung lange vor
der Abfahrt“ ergab 284 von 727 Abfahrten als Scheintreffer). Ohne neuere Meldung zählt der Fall nur,
wenn der Mitschnitt bis zur Verfallszeit läuft. Gegenprobe: im echten DFI-Mitschnitt liegt die
`VerfallZst` in 2357 von 2368 Meldungen genau auf der Abfahrt, sonst danach – 0 Befunde.
E7 ordnet jede E6-Warnung (Empfangszeit ihres Telegramms) dem letzten Neustart desselben Dienstes
davor zu (Zeitpunkt = neuer `StartDienstZst`). Ein Hinweis entsteht, wenn nach einem Neustart
mindestens 3 und mindestens 80 % aller E6-Warnungen des Dienstes liegen; der Befund steht an der
StatusAntwort mit dem neuen Wert. Gegenprobe: 176 von 176 E6-Warnungen (69 Anzeiger) nach dem
Neustart um 14:49:04 Ortszeit, die erste nach 5 min; ohne Neustart, mit nur 2 Warnungen oder wenn die
meisten schon vorher auftreten, kein Hinweis.
E8 vergleicht den Steig aufeinanderfolgender Meldungen derselben Abfahrt (Löschmeldungen zählen nicht).
Ein erst nachgereichter Steig (vorher leer) ist kein Wechsel. Ohne Soll-Steig (`AZBFahrplan`) lässt
sich nur ein Wechsel zwischen Meldungen erkennen, nicht eine Abweichung vom Fahrplan. Gegenprobe:
im echten DFI-Mitschnitt 727 Abfahrten, 0 mit Steigwechsel; `AZBFahrplan` kommt dort nicht vor.

### Test-Anzeiger (keine Prüfregel, Darstellung)
Je Anzeiger zeigt eine nachgebaute Tafel den Stand zu einer wählbaren Zeit T (`dfi.tafel`, Kapitel
6.3.8.3.1 VDV 453 v3.1.0 bzw. `AZBFahrtLoeschen` in 2.x):
- Je Abfahrt gilt die letzte Meldung, die bis T bekannt war (Empfangszeit, ohne Empfangszeit `Zst`).
- Weg sind Abfahrten nach `AZBFahrtLoeschen` (2.x) oder `AZBMeldungsart=BereichVerlassen` (3.x),
  nach erreichter `VerfallZst` und wenn die maßgebliche Zeit (Prognose, sonst Plan) vor T liegt.
- Ausfälle (`AbfahrtFaelltAus`, bei endenden Fahrten `AnkunftFaelltAus`, `AZBMeldungsart=Ausfall`)
  stehen bis zur Planzeit als „fällt aus“ da.
- Endende Fahrten (nur Ankunftszeit) stehen mit dem Vermerk „Ankunft“ da.
- Sortiert nach maßgeblicher Zeit, dann Linie, Ziel. Bis 15 min Restzeit Countdown („sofort“,
  „3 min“), danach Uhrzeit in Ortszeit. Abweichung Prognose − Plan in Minuten („+3“).
- Zeiten mit und ohne Zeitzone werden nicht verglichen (Meldung bleibt unberücksichtigt).
- Löschmeldungen lösen keine Regeln E1–E4 aus.
- Der Steig stammt aus der bis T gültigen Meldung. Wurde vorher ein anderer Steig gemeldet, steht
  der alte durchgestrichen davor (E8); fehlt der Steig plötzlich, steht „?“ als neuer Steig.
- Zeilen derselben Abfahrt (Linie, Ziel, Planzeit) mit verschiedener Fahrtkennung sind als
  „doppelt“ markiert – dieselbe Erkennung wie E6.
- Unter der Tafel steht je Zeile die Meldung, aus der sie stammt (XML-Ausschnitt mit den Zeilen-
  nummern des Telegramms; Felder, die die Anzeige bestimmen, hervorgehoben), dazu die früheren
  Meldungen der Abfahrt bis T und alle Befunde E1–E6 dieser Meldungen. Klick auf Tafelzeile oder
  Meldung markiert beide.

## Stufe d – Kommunikation (Abonnement-Ablauf)
| Nr | Name | Regel | Kapitel | Schwere | Ab | Status |
|---|---|---|---|---|---|---|
| D1 | Antwort fehlt oder zu langsam | Auf jede Anfrage folgt eine Antwort; Antworten ab 5 s werden gemeldet | 453 5.1 | Warnung (fehlt), Hinweis (ab 5 s; Art ganz ohne Antworten: ein Sammelhinweis) | alle | umgesetzt (mit Test) |
| D2 | Daten bereit, nicht abgerufen | Nach `DatenBereitAnfrage` folgt ein `DatenAbrufen` | 453 5.1.3/5.1.4 | Hinweis ab 60 s, Warnung ab 120 s oder fehlend | alle | umgesetzt (mit Test) |
| D3 | Weitere Daten nicht abgerufen | `WeitereDaten=true` führt binnen 10 s zu einem weiteren Abruf | 453 5.1.4.2 | Warnung | alle | umgesetzt (mit Test) |
| D4 | Statuslücke oder Neustart | Status-Abfragen ohne große Lücken (über doppeltem Takt); `StartDienstZst`-Wechsel = Neustart des Partners | 453 5.1.6–5.1.8 | Hinweis | alle | umgesetzt (mit Test) |

Umsetzung D1–D4 (`kommunikation.py`): Anfragen und Antworten werden je Dienst und Art gepaart; eine
Antwort gehört zur jüngsten offenen Anfrage davor. Eine fehlende Antwort zählt erst, wenn der
Mitschnitt noch 30 s weiterläuft; D2 und D3 analog mit 120 s bzw. 10 s. Ein `StartDienstZst`, das
älter ist als ein schon gesehenes, gilt nicht als Neustart. Ohne Empfangszeiten (reines XML) laufen
die Regeln nicht; die Übersicht „Kommunikation“ zählt dann nur. Uhrzeiten in den Texten in Ortszeit.
Gegenprobe mit echten Mitschnitten: AUS (2 Mitschnitte) je 1 Hinweis D1 (Antwort 6,7 s bzw. 5,2 s);
MITBUS 1 Warnung D2 (Abruf nach 198 s); DFI: Sammelhinweis D1 (78 DatenBereitAnfrage ohne Antwort im
Mitschnitt), 2 Hinweise D1 (Abo-Antworten über 5 s), D2 1 Hinweis + 1 Warnung (203 s), D4 1 Lücke
(203 s bei Takt 60 s) und 1 Neustart des DFI-Systems (StartDienstZst 13:49:04Z, 14:49 Ortszeit) –
die Fahrtkennungen, die E6 als doppelt meldet, tauchen ab 14:54 auf.

## Stufe h – Halte gegen das Haltestellenverzeichnis (ZHV)
Nur, wenn eine ZHV-Datei eingerichtet ist (`zhv.py`, siehe README). Geprüft werden die HaltIDs der
Ist-Fahrten, die wie eine DHID aussehen (`de:…`); Mitschnitte mit anderen HaltIDs werden nicht geprüft
(steht so im Prüfergebnis). Je Fahrt und Halt ein Befund am ersten IstHalt.

| Nr | Name | Regel | Kapitel | Schwere | Ab | Status |
|---|---|---|---|---|---|---|
| H1 | Halt nicht in der ZHV | Halt (DHID) steht nicht in der ZHV; genannt wird, ob die Haltestelle bekannt ist und welche Steige sie hat | ZHV | Warnung | alle | umgesetzt (mit Test) |
| H2 | Halt außer Betrieb | Halt laut ZHV außer Betrieb: `LastOperationDate` der Haltestelle liegt vor dem Betriebstag (31.12.1999 gilt als „ohne Datum“) | ZHV | Hinweis | alle | umgesetzt (mit Test) |
| H3 | Ersatzhalt | Ersatzhalt: „(Ersatz)“ im Namen von Steig, Bereich oder Haltestelle – Umleitung oder Baustelle | ZHV | Hinweis | alle | umgesetzt (mit Test) |

Anlass: RTCockpit meldete für den Lieferanten DBRM seit 30.10. Umschlüsselungsfehler an einem Halt,
obwohl die VDV-Daten stimmig sind; die Fahrten führen über den Ersatzhalt Kirberg Wassergasse
(`…:99:99`). „Betrieb bis 11.12.“ ist kein Merkmal für befristete Halte (69 235 Zeilen der ZHV vom
11.11. tragen dieses Datum) und wird deshalb nicht geprüft.
Gegenprobe ZHV vom 11.11.: DBRM 9.12. (1625 DHIDs) 13 × nicht in der ZHV (9 nur Steig unbekannt,
4 Haltestellen), 2 außer Betrieb, 1 Ersatzhalt (20 Fahrten LM33); Transdev Alpina 7.12. 30 von 251
nicht in der ZHV (u. a. Kreisschlüssel 06435 statt 06436 für Bad Soden); Frieda Gass 9.12. 1 nicht
in der ZHV, 2 Ersatzhalte (Hungen Am Grenzwall, Linie 363); RMS-RBL 8.12. (216 DHIDs) ohne Befund;
RTV2 und DFI ohne DHIDs, nicht geprüft.

„Probleme je Objekt“ fasst alle Befunde mit Objekt (H1–H3, W1, R4, C10 „Halt nicht in der Soll-Fahrt“)
je Quelle, Regel und Objekt zusammen; Quelle ist der Lieferant laut Mitschnitt (CSV-Spalte System,
Event-Liste `SATELLITE_SYSTEM`).

## Stufe r – Abgleich mit der RMV-Echtzeitstatistik
Nur auf Knopfdruck (`rtstatistik.py`): die HAFAS-Seite „Realtime Statistik“ des RMV liefert je Fahrt
die aktuelle und größte Verspätung in Minuten, den nächsten Halt (RMV-Haltnummer = 3000000 +
Ortsnummer der DHID, Soll-Zeit) und die Fahrt-ID `MMTT-<FahrtBezeichner>#<Quelle>`. Zuordnung über
FahrtBezeichner und Betriebstag; da FahrtBezeichner selbst `#` enthalten können, zählt jeder Anfang
der ID bis zu einem `#`. Gleiche Bezeichner gibt es bei mehreren Quellen (echte Daten: `091226_61_7`
bei Gass und OVG) – als Quellen des Mitschnitts gelten die, denen mehr als halb so viele Fahrten
zugeordnet sind wie der häufigsten. Bewertet wird nur, wenn der Stand der Statistik im Mitschnitt
liegt (bis 10 min nach dem Ende).

| Nr | Name | Regel | Kapitel | Schwere | Ab | Status |
|---|---|---|---|---|---|---|
| R1 | RMV: Verspätung weicht ab | Verspätung laut RMV weicht ab 3 min von der Verspätung im Mitschnitt ab – am nächsten Halt der RMV (über die Ortsnummer, sonst über die Soll-Zeit), aus der letzten Meldung bis zum Stand; RMV mit Verspätung ab 3 min, Mitschnitt ohne Prognose zählt ebenfalls | RMV | Hinweis | alle | umgesetzt (mit Test) |
| R2 | RMV: Fahrt fehlt | Fahrt ist laut Mitschnitt zum Stand unterwegs (Meldung bis 10 min davor oder danach, Stand zwischen erster und letzter Sollzeit + 10 min, fällt nicht aus), fehlt aber in der Statistik; nur Ansicht „alle Fahrten“ | RMV | Warnung | alle | umgesetzt (mit Test) |
| R3 | RMV: Fahrt nicht zugeordnet | Fahrt steht in der RMV-Liste „Nicht gefundene Fahrten“; mit Meldung der RMV und Zeit des letzten Problems; an der letzten Meldung der Fahrt bis zu diesem Zeitpunkt | RMV | Warnung (aktuell nicht zugeordnet), Hinweis (trotz Problem zugeordnet) | alle | umgesetzt (mit Test) |
| R4 | RMV: Halt nicht umschlüsselbar | Halt- oder Gleis-Zeile der Rohdaten ist dort rot markiert (die RMV kann sie nicht umschlüsseln); am IstHalt der Fahrt (Ortsnummer, sonst Soll-Zeit), mit Objekt = HaltID | RMV | Warnung | alle | umgesetzt (mit Test) |
| R5 | RMV: Ausfall weicht ab | Ausfall weicht ab: RMV meldet die Fahrt unter „Ausfälle“, laut Mitschnitt (letztes `FaelltAus` bis zum Stand) fällt sie nicht aus – oder umgekehrt | RMV | Warnung | alle | umgesetzt (mit Test) |
| R6 | RMV: Zusatzfahrt weicht ab | Zusatzfahrt weicht ab: RMV führt die Fahrt als Zusatzfahrt (Typ 1), im Mitschnitt ist `Zusatzfahrt` nicht true – oder umgekehrt | RMV | Hinweis | alle | umgesetzt (mit Test) |

„Nicht gefundene Fahrten“ (`rtprobleme.py`, `staType=trouble`): je Fahrt ID, Quelle mit Quellnummer
(= `source_idx` im RTCockpit), zugeordnet ja/nein, letztes Problem, Meldung und die Rohzeilen (Halt-Zeile
`Haltnummer 0HHMM …`, Gleis `*GL Haltnummer Gleis …`); rot = Zeile, an der die Zuordnung scheitert.
Quellen des Mitschnitts: die der Verspätungsseite und alle, bei denen eine Problem-ID zu einer Fahrt
passt. Fahrten dieser Quellen, die im Mitschnitt fehlen, stehen nur in der Übersicht.
Gegenprobe Seite vom 09.12. 11:24 (327 Fahrten, 229 nicht zugeordnet, 19 Quellen): DBRM 33_214 und
33_215 mit Halt 003017518 Gleis 2 rot („Rohdaten nicht konvertierbar“) – derselbe Halt, den RTCockpit
als CONVERT/STOP meldet; der Halt davor ist der Ersatzhalt 003047112.

„Ausfälle/Zusatzfahrten“ (`rtaenderungen.py`, `staType=canrt`): Tabelle „Neue Fahrten“ mit Typ-Code
(1 Zusatzfahrt, 2 Umleitung, 4 und 5 auf der Seite ohne Bezeichnung) und Tabelle „Ausfälle“; eine Zeile
kann mehrere IDs haben (mit | getrennt). Umleitungen sind nur ein Kennzeichen, kein Befund. R5/R6 nur,
wenn der Stand der Seite im Mitschnitt liegt. Quellen des Mitschnitts: die der Verspätungsseite, sonst
die mit mehr als halb so vielen Treffern wie die häufigste – RMS-FahrtBezeichner (`TTMMJJ_Linie_Nr`)
gibt es bei mehreren Lieferanten (Gegenprobe Gass 9.12.: ohne die Regel zählten Medenbach und OVG mit).
Gegenprobe Seite vom 09.12. 12:01: 210 Ausfälle (darunter DBRM 33_219, Linie LM-33), 2322 neue Fahrten
(2147 Umleitungen, 24 Zusatzfahrten, 148 Typ 4, 3 Typ 5), 94 Zeilen mit mehreren IDs.

Anzeige: „RMV-Abgleich je Fahrt“ fasst je Fahrt die Werte der drei Seiten und die Befunde R1–R6
zusammen (`Analyse.rmv_fahrten`); daraus kommen auch die Filter der Fahrtenliste (auffällig = ein
R-Befund, nicht zugeordnet = R3 ohne Zuordnung oder R2, Ausfall/Umleitung = Kennzeichen der RMV).
Quelle einer RMV-Fahrt-ID = eine bekannte Quelle des Mitschnitts, sonst der letzte Teil nach `#`.

RMV-Fahrten der Quellen des Mitschnitts, die im Mitschnitt fehlen, sind kein Befund (der Mitschnitt
kann gefiltert sein); sie stehen im Prüfergebnis unter „RMV-Echtzeitstatistik“. Ansicht „nur
verspätete“: kein R2, keine fehlenden Fahrten. Gegenprobe: Seite vom 09.12. 11:14 (1402 verspätete
Fahrten, 46 Provider) gegen Frieda Gass 09:30 – 2 Bezeichner gefunden, davon einer bei einer fremden
Quelle; Stand außerhalb des Mitschnitts, daher nichts bewertet.

## Stufe w – Meldungen des Überwachungswerkzeugs (Datendrehscheibe)
Nur mit CSV-Export: Zeilen ohne VDV-XML (Ereignisart nicht EXTERNAL_MSG/DATA_REPLY_MSG). Kein
VDV-Kapitel – die Meldungen stammen vom Werkzeug selbst; sie zeigen Fehler, die in der Drehscheibe
behoben werden können oder die der Datenlieferant verursacht.

| Nr | Name | Regel | Kapitel | Schwere | Ab | Status |
|---|---|---|---|---|---|---|
| W1 | Werkzeug: Zuordnungsfehler | Zuordnungsfehler (`MAPPING_ERROR`): Halt oder Linienname der Lieferung ist in der Drehscheibe nicht zugeordnet; je genannter Fahrt ein Befund, an deren letzter Meldung davor (bei Halten am IstHalt) | Werkzeug | Warnung | alle | umgesetzt (mit Test) |
| W2 | Werkzeug: Abo-Störung | Abo-Störung: Abo-Fehler, Verbindungsfehler, Zeitüberschreitung, Neustart des Dienstes oder gekündigte Abos; Ereignisse mit höchstens 2 min Abstand = eine Störung; mit den VDV-Abo-Antworten dazu | Werkzeug, 5.1 | Warnung; Abo-Erneuerung Hinweis | alle | umgesetzt (mit Test) |
| W3 | Werkzeug: Inhaltsfehler | Inhaltsfehler laut Schemaprüfung des Werkzeugs (`CONTENT_ERROR`); Verweis, wenn unsere Schemaprüfung (A2) dasselbe Telegramm meldet | Werkzeug | Hinweis | alle | umgesetzt (mit Test) |

Umsetzung (`werkzeug.py`): Die Texte werden übersetzt (Original im Tooltip). Der Befund hängt am
letzten Telegramm vor der Meldung (W1: an der letzten Meldung der genannten Fahrt; im echten
Mitschnitt kommt der Zuordnungsfehler höchstens 0,22 s nach ihr). Die Übersicht „Meldungen des
Überwachungswerkzeugs“ fasst gleiche Meldungen je Linie (über die genannte Fahrt bzw. den
Liniennamen) zusammen und bündelt Abo-Ereignisse zu Störungen; diese stehen auch als senkrechte Linie
in der Zeitleiste.
Gegenprobe mit echten Mitschnitten (08.12.2026): RTV2-Mitschnitt (1622 Fahrten) 17 × W1 (ein Halt,
17 Fahrten, alle am Halt der Perlenschnur), 3 × W2; 73 Werkzeug-Ereignisse → 7 Zeilen in 5 Gruppen.
DFI-Mitschnitt 213 × W1 (Liniennamen) und 1 × W2 (13:05–15:04 UTC, 2023 Ereignisse → 30 Zeilen).
MITBUS-Mitschnitt 73 × W3 in einer Zeile. RMS-RBL 3 × W2 (2 × AUS, 1 × AUSREF). Mitschnitte ohne
Werkzeug-Ereignisse: keine W-Befunde. Zuordnungsfehler mit unbekanntem Textmuster landen in der Gruppe
„Sonstige“ (kein W1), unlesbare Abo-Status-Texte zeigen das Original.
W2 nennt die VDV-Abo-Telegramme desselben Dienstes von 10 s vor bis 10 s nach der Störung
(AboAnfrage → Ergebnis der AboAntwort, z. B. „Abo 1 löschen → notok 200 „Unbekannte AboID““; gleiche
Antworten einmal mit Anzahl) und ob danach wieder Daten kamen. **Abo-Erneuerung** (Hinweis statt
Warnung): alle Abo-Antworten „ok“, ein neues Abo ist dabei, innerhalb von 10 min danach kommt eine
DatenAbrufenAntwort, und das Werkzeug meldet keinen Neustart des Dienstes bzw. gekündigte Abos (ein
Neustart des Partners bleibt ein Ausfall). Gegenprobe: 9.12. und RMS-RBL 8.12. je 2 von 3 W2 als
Erneuerung (AUS), AUSREF bleibt Warnung wegen „Unbekannte AboID“; RTV2 1 von 3 (02:30), die beiden
mit Neustart bleiben Warnung; DFI-Störungen bleiben Warnung (234 bzw. 474 × notok 300 „AZBID nicht
bekannt“, jetzt mit Anzahl im Text).
