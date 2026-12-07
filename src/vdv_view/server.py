"""Lokaler Hintergrund-Server für Fenster, Browser-Start und Tests."""

from __future__ import annotations

import logging
import socket
import threading
import time

import uvicorn

from vdv_view.app import erstelle_app
from vdv_view.konfiguration import ADRESSE, Konfiguration

log = logging.getLogger(__name__)
WARTEZEIT_SEKUNDEN = 15.0


def freier_port() -> int:
    """Sucht einen freien Port auf 127.0.0.1."""
    with socket.socket() as sock:
        sock.bind((ADRESSE, 0))
        port: int = sock.getsockname()[1]
    return port


class HintergrundServer:
    """Startet die App in einem eigenen Thread – nur auf 127.0.0.1."""

    def __init__(self, konfiguration: Konfiguration, port: int | None = None) -> None:
        self.port = port if port is not None else freier_port()
        # log_config=None: kein eigenes uvicorn-Logging (in der exe gibt es keine Konsole).
        self._server = uvicorn.Server(
            uvicorn.Config(
                erstelle_app(konfiguration),
                host=ADRESSE,
                port=self.port,
                log_config=None,
                log_level="warning",
            )
        )
        self._faden = threading.Thread(target=self._lauf, name="server", daemon=True)

    @property
    def adresse(self) -> str:
        return f"http://{ADRESSE}:{self.port}/"

    def _lauf(self) -> None:
        try:
            self._server.run()
        except SystemExit:  # uvicorn beendet sich so z. B. bei belegtem Port
            log.error("Server konnte nicht starten (Port %d belegt?)", self.port)

    def starte(self) -> None:
        """Startet den Server und wartet, bis er Anfragen annimmt."""
        self._faden.start()
        ende = time.monotonic() + WARTEZEIT_SEKUNDEN
        while not self._server.started:
            if not self._faden.is_alive() or time.monotonic() > ende:
                raise RuntimeError(f"Server auf {self.adresse} ist nicht gestartet")
            time.sleep(0.05)
        log.info("Server läuft auf %s", self.adresse)

    def stoppe(self) -> None:
        """Beendet den Server."""
        self._server.should_exit = True
        self._faden.join(timeout=5)
        log.info("Server beendet")
