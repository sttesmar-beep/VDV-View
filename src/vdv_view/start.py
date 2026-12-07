"""Startbefehl `vdv-view`: startet VDV-View lokal und öffnet es im Standardbrowser.

Optionen:
    --ohne-browser  Browser nicht automatisch öffnen
    --selbsttest    Server starten, /gesund und Startseite abfragen, beenden (Fehlersuche, CI)
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
import webbrowser
from urllib.request import urlopen

from vdv_view import __version__
from vdv_view.konfiguration import lade_konfiguration
from vdv_view.protokoll import protokoll_datei, richte_protokoll_ein
from vdv_view.server import HintergrundServer

log = logging.getLogger(__name__)


def selbsttest(server: HintergrundServer) -> bool:
    """Fragt /gesund und die Startseite ab; True, wenn beides passt."""
    with urlopen(server.adresse + "gesund", timeout=10) as antwort:  # noqa: S310 – lokal
        daten = json.loads(antwort.read().decode("utf-8"))
    with urlopen(server.adresse, timeout=10) as antwort:  # noqa: S310 – lokal
        startseite = antwort.read().decode("utf-8")
    ok = daten.get("zustand") == "ok" and "VDV-Meldungen prüfen" in startseite
    log.info("Selbsttest %s: %s", "bestanden" if ok else "FEHLGESCHLAGEN", daten)
    return ok


def main(argumente: list[str] | None = None) -> int:
    """Startet VDV-View; Rückgabe ist der Exit-Code."""
    parser = argparse.ArgumentParser(prog="vdv-view", description=__doc__)
    art = parser.add_mutually_exclusive_group()
    art.add_argument("--ohne-browser", action="store_true", help="Browser nicht öffnen")
    art.add_argument("--selbsttest", action="store_true", help="Start prüfen und beenden")
    optionen = parser.parse_args(argumente)

    konf = lade_konfiguration()
    richte_protokoll_ein(konf.protokoll_stufe, protokoll_datei())
    log.info("VDV-View %s startet (Python %s)", __version__, sys.version.split()[0])
    log.info("Mitschnitte: %s · VDV-Quellen: %s", konf.daten_ordner, konf.quellen_ordner)

    try:
        server = HintergrundServer(konf, None if optionen.selbsttest else konf.port)
        server.starte()
    except Exception:
        log.exception("Start fehlgeschlagen")
        return 2
    try:
        if optionen.selbsttest:
            return 0 if selbsttest(server) else 1
        if not optionen.ohne_browser:
            webbrowser.open(server.adresse)
        log.info("VDV-View läuft auf %s – beenden mit Strg+C", server.adresse)
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        return 0
    except Exception:
        log.exception("Fehler im Programm")
        return 1
    finally:
        server.stoppe()


if __name__ == "__main__":
    sys.exit(main())
