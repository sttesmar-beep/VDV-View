# Entscheidungen

Warum etwas so gebaut ist. Neueste oben. Je Eintrag: Datum · Entscheidung · Begründung · verworfene Alternative.

| Datum | Entscheidung | Begründung | Verworfen |
|---|---|---|---|
| 2026-12-07 | Datenhaltung: keine Datenbank; Mitschnitte werden je Lauf frisch eingelesen | Werkzeug liest nur, keine eigenen Daten; weniger Betrieb | SQLite – erst, wenn Mitschnitte zu groß werden |
| 2026-12-07 | Namen im Code: Deutsch | VDV-Begriffe sind deutsch; eine Sprache durchgängig | Englisch (hätte VDV-Begriffe übersetzt oder gemischt) |
| 2026-12-07 | Anmeldung: keine | Einzelner lokaler Nutzer, Oberfläche nur auf `127.0.0.1` | Eigene Konten – unnötig ohne Netzzugriff |
| 2026-12-07 | Hosting: nur lokal auf dem Notebook, kein Server, kein HTTPS | Ein Nutzer, echte Betriebsdaten bleiben lokal | Eigener Server – kein Bedarf |
| 2026-12-07 | Technik: Python 3.12, uv, lxml, FastAPI + HTML-Vorlagen + SVG, openpyxl; ruff, mypy, pytest, Playwright | Wunsch Python; lxml kann XSD-Prüfung; SVG-Perlenschnur frei gestaltbar und per Screenshot/Snapshot testbar | Streamlit – Perlenschnur schwer zu gestalten und zu testen |
