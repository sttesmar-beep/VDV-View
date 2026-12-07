"""Startbefehl `vdv-view`: startet die Oberfläche und öffnet den Browser."""

from __future__ import annotations

import argparse
import logging
import threading
import webbrowser

import uvicorn

from vdv_view.app import erstelle_app
from vdv_view.konfiguration import ADRESSE, lade_konfiguration
from vdv_view.protokoll import richte_protokoll_ein

log = logging.getLogger(__name__)


def main(argumente: list[str] | None = None) -> None:
    """Startet VDV-View lokal."""
    parser = argparse.ArgumentParser(prog="vdv-view", description=__doc__)
    parser.add_argument("--ohne-browser", action="store_true", help="Browser nicht öffnen")
    optionen = parser.parse_args(argumente)

    konf = lade_konfiguration()
    richte_protokoll_ein(konf.protokoll_stufe)
    adresse = f"http://{ADRESSE}:{konf.port}/"
    log.info("VDV-View startet auf %s", adresse)
    log.info("Mitschnitte: %s · VDV-Quellen: %s", konf.daten_ordner, konf.quellen_ordner)
    if not optionen.ohne_browser:
        threading.Timer(1.0, webbrowser.open, args=(adresse,)).start()
    uvicorn.run(erstelle_app(konf), host=ADRESSE, port=konf.port, log_level="warning")


if __name__ == "__main__":
    main()
