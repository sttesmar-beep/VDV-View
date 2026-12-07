# Betrieb

VDV-View läuft **nur lokal** auf dem Notebook, ohne Server (Entscheidung 2026-12-07). Deshalb entfallen
Server-Einrichtung, Update-Skript mit Rücksprung, Server-Sicherung und Benachrichtigung
(PROJEKTSTART Schritt 4). Das Werkzeug liest Mitschnitte nur; eigene Daten entstehen nicht.

## Übersicht
| Was | Wo |
|---|---|
| Programmordner | die eigene Kopie des Repositorys, z. B. `~/VDV-View` |
| Mitschnitte (echte Daten) | `~/vdv-view/mitschnitte` (`VDV_VIEW_DATEN`) |
| VDV-Schriften und XSD | `~/vdv-view/quellen` (`VDV_VIEW_QUELLEN`) |
| Geheimnisse | keine |
| Protokolle | Ausgabe im Terminal |

## Zustand prüfen
```bash
uv run vdv-view --ohne-browser
```
In einem zweiten Terminal: `curl http://127.0.0.1:8453/gesund` → `{"zustand":"ok",...}`.

## Aktualisieren
Erst wenn die CI auf GitHub grün ist:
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
