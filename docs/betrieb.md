# Betrieb

VDV-View läuft **nur lokal** auf dem Notebook, ohne Server (Entscheidung 2026-12-07). Deshalb entfallen
Server-Einrichtung, Update-Skript mit Rücksprung, Server-Sicherung und Benachrichtigung
(PROJEKTSTART Schritt 4). Das Werkzeug liest Mitschnitte nur; eigene Daten entstehen nicht.

## Übersicht
| Was | Wo |
|---|---|
| Programm | entpackter Ordner mit `VDV-View.exe` (aus der CI) – oder die Kopie des Repositorys |
| Mitschnitte (echte Daten) | `~/vdv-view/mitschnitte` (`VDV_VIEW_DATEN`) |
| VDV-Schriften und XSD | `~/vdv-view/quellen` (`VDV_VIEW_QUELLEN`) |
| Geheimnisse | keine |
| Protokolle | `%LOCALAPPDATA%\VDV-View\vdv-view.log` |

## Zustand prüfen
```bash
VDV-View.exe --selbsttest
```
Exit-Code 0 und „Selbsttest bestanden“ im Protokoll = in Ordnung.

## Aktualisieren
exe: Neuestes grünes Artifact `VDV-View-Windows` herunterladen, alten Ordner ersetzen. Bei
Problemen den alten Ordner behalten und wieder verwenden.

Entwicklungs-Kopie, erst wenn die CI auf GitHub grün ist:
```bash
cd ~/VDV-View
git pull
tools/pruefen.sh
```
Schlägt `tools/pruefen.sh` fehl: zurück auf den vorigen Stand mit `git checkout HEAD@{1}`, danach
`uv sync` – und den Fehler melden.

## Sicherung
Der Code liegt auf GitHub, die VDV-Quellen lassen sich jederzeit neu laden
(`uv run vdv-view-quellen`). Zu sichern sind nur die eigenen Mitschnitte in `~/vdv-view/mitschnitte`
– über die normale Sicherung des Notebooks.

## Neues Notebook
Einrichtung wie in der README (`git clone`, `uv sync`, `uv run vdv-view-quellen`), dann die
Mitschnitte aus der Notebook-Sicherung zurückholen.
