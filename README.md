# VDV-View

**Zweck:** Lokales Werkzeug, das VDV-453/454-Echtzeitmeldungen (AUS, REF-AUS, DFI, ANS, VIS, AND)
aus Mitschnitten auf Richtigkeit prüft und jede Fahrt als **Perlenschnur** zeigt: Haltestellen in
Reihenfolge, je Halt die zugehörigen Meldungen und Prüfergebnisse. Dazu ein Excel-Export.
Unterstützt werden alle VDV-Schema-Stände von 2.3 bis 3.1.0.

> Stand: Grundgerüst. Einlesen, Prüfen, Perlenschnur und Export folgen als nächste Funktionen.

## Als Programm (Windows, ohne Installation)
1. Auf GitHub unter **Actions › Prüfung** den neuesten grünen Lauf öffnen, unten bei
   **Artifacts** `VDV-View-Windows` herunterladen.
2. ZIP entpacken (z. B. nach `C:\Programme-eigene\VDV-View`) und `VDV-View.exe` doppelklicken.

Es öffnet sich ein eigenes Fenster (Edge WebView2, unter Windows 10/11 vorhanden).
Protokoll: `%LOCALAPPDATA%\VDV-View\vdv-view.log`. Startprüfung ohne Fenster:
`VDV-View.exe --selbsttest` (Exit-Code 0 = in Ordnung).

## Für die Entwicklung einrichten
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
Öffnet VDV-View im eigenen Fenster. Mit `--browser` stattdessen im Standardbrowser
(`http://127.0.0.1:8453/`). Die Oberfläche ist nur auf dem eigenen Rechner erreichbar.

Blockiert Windows den Start mit „Zugriff verweigert (os error 5)“ (Firmenrichtlinie gegen die
kleinen Start-Dateien in `.venv\Scripts`), direkt über Python starten:
```bash
uv run python -m vdv_view.start
```
```bash
uv run python -m vdv_view.quellen
```

## exe selbst bauen (nur unter Windows)
```bash
uv run pyinstaller --noconfirm --clean --workpath build/pyinstaller --distpath dist tools/vdv-view.spec
```
Ergebnis: `dist\VDV-View\VDV-View.exe` (Ordner-Variante; die CI baut sie bei jedem Push).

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
| Code | `src/vdv_view/` (`app.py` Oberfläche, `server.py`, `start.py` Fenster/Start, `quellen.py` VDV-Quellen) |
| Vorlagen/Stil | `src/vdv_view/vorlagen/`, `src/vdv_view/statisch/` |
| Tests | `tests/` (`testdaten.py` erzeugt künstliche Mitschnitte, `snapshot.py`) |
| Werkzeuge | `tools/pruefen.sh`, `tools/vdv-view.spec` + `tools/exe_start.py` (exe bauen) |
| Doku | `docs/` (`pruefregeln.md`, `entscheidungen.md`, `betrieb.md`) |

## Betrieb
Kein Server – siehe [`docs/betrieb.md`](docs/betrieb.md) für Aktualisieren und Sichern.

## Code-Stil
Siehe `CLAUDE.md` › Code-Stil; Konfiguration von ruff und mypy in `pyproject.toml`.
Namen im Code auf Deutsch, nah an den VDV-Begriffen.

## Entscheidungen
Siehe [`docs/entscheidungen.md`](docs/entscheidungen.md).
