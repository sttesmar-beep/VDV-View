"""Weboberfläche (nur lokal auf 127.0.0.1)."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from vdv_view import __version__
from vdv_view.konfiguration import Konfiguration, lade_konfiguration

PAKET_ORDNER = Path(__file__).parent
vorlagen = Jinja2Templates(directory=PAKET_ORDNER / "vorlagen")


def erstelle_app(konfiguration: Konfiguration | None = None) -> FastAPI:
    """Erzeugt die App. Die Konfiguration ist für Tests übergebbar."""
    konf = konfiguration or lade_konfiguration()
    app = FastAPI(title="VDV-View", version=__version__, docs_url=None, redoc_url=None)
    app.mount("/statisch", StaticFiles(directory=PAKET_ORDNER / "statisch"), name="statisch")

    @app.get("/", response_class=HTMLResponse)
    def startseite(request: Request) -> HTMLResponse:
        return vorlagen.TemplateResponse(
            request,
            "startseite.html",
            {
                "version": __version__,
                "daten_ordner": konf.daten_ordner,
                "quellen_ordner": konf.quellen_ordner,
            },
        )

    @app.get("/gesund")
    def gesund() -> dict[str, str]:
        return {"zustand": "ok", "version": __version__}

    return app
