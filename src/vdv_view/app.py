"""Weboberfläche (nur lokal auf 127.0.0.1)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from vdv_view import __version__
from vdv_view.analyse import Ablage, Analyse, analysiere
from vdv_view.dfi import COUNTDOWN, ausschnitte, tafel, zeitraum_anzeiger
from vdv_view.einlesen import EinleseFehler
from vdv_view.excel import dateiname, erzeuge_excel
from vdv_view.konfiguration import Konfiguration, lade_konfiguration
from vdv_view.meldungen import vermerk_lesbar
from vdv_view.perlenschnur import baue_perlenschnur
from vdv_view.rmv import Abgleich, Abruf, RmvFehler, gleiche_ab, https_abruf, lies_zugang
from vdv_view.schemas import VERSIONEN, SchemaVerzeichnis

PAKET_ORDNER = Path(__file__).parent
# Test-Anzeiger: Zeit als Unix-Sekunden (Regler), Zeilen wie bei echten Anzeigern begrenzt
ZEIT_MAX = 4_102_444_800  # 2100-01-01
ZEILEN_MAX = 40
MAX_DATEI_BYTES = 50 * 1024 * 1024
MAX_DATEIEN = 20
vorlagen = Jinja2Templates(directory=PAKET_ORDNER / "vorlagen")


def _ortszeit(wert: datetime | None, muster: str = "%d.%m.%Y %H:%M:%S") -> str:
    """Zeit in der Ortszeit des Rechners anzeigen."""
    return wert.astimezone().strftime(muster) if wert is not None else "–"


vorlagen.env.filters["ortszeit"] = _ortszeit
vorlagen.env.globals["vermerk_lesbar"] = vermerk_lesbar


def _rmv_abruf_aus_zugang() -> Abruf | None:
    schluessel = lies_zugang()
    return https_abruf(schluessel) if schluessel else None


def erstelle_app(
    konfiguration: Konfiguration | None = None,
    rmv_abruf: Callable[[], Abruf | None] = _rmv_abruf_aus_zugang,
) -> FastAPI:
    """Erzeugt die App. Konfiguration und RMV-Abruf sind für Tests übergebbar."""
    konf = konfiguration or lade_konfiguration()
    app = FastAPI(title="VDV-View", version=__version__, docs_url=None, redoc_url=None)
    app.mount("/statisch", StaticFiles(directory=PAKET_ORDNER / "statisch"), name="statisch")
    ablage = Ablage()

    def verzeichnis() -> SchemaVerzeichnis:
        return SchemaVerzeichnis(konf.quellen_ordner)

    def startseite_zeigen(
        request: Request, fehler: str = "", text: str = "", status: int = 200
    ) -> HTMLResponse:
        return vorlagen.TemplateResponse(
            request,
            "startseite.html",
            {
                "version": __version__,
                "versionen": VERSIONEN,
                "schemas_vorhanden": verzeichnis().vorhanden,
                "quellen_ordner": konf.quellen_ordner,
                "fehler": fehler,
                "text": text,
                "max_mb": MAX_DATEI_BYTES // (1024 * 1024),
            },
            status_code=status,
        )

    @app.get("/", response_class=HTMLResponse)
    def startseite(request: Request) -> HTMLResponse:
        return startseite_zeigen(request)

    @app.post("/pruefen", response_model=None)
    async def pruefen(request: Request) -> Response:
        formular = await request.form(
            max_files=MAX_DATEIEN, max_fields=10, max_part_size=MAX_DATEI_BYTES
        )
        rohdaten: list[tuple[str, bytes]] = []
        for eintrag in formular.getlist("dateien"):
            if isinstance(eintrag, UploadFile) and eintrag.filename:
                daten = await eintrag.read(MAX_DATEI_BYTES + 1)
                if len(daten) > MAX_DATEI_BYTES:
                    return startseite_zeigen(
                        request, f"{eintrag.filename} ist größer als 50 MB.", status=413
                    )
                rohdaten.append((eintrag.filename, daten))
        text = formular.get("text")
        if isinstance(text, str) and text.strip():
            rohdaten.append(("Eingefügter Text", text.encode("utf-8")))
        version = formular.get("version")
        version = version if isinstance(version, str) and version in VERSIONEN else ""
        if not rohdaten:
            return startseite_zeigen(
                request, "Bitte eine Datei wählen oder Telegramme einfügen.", status=400
            )
        try:
            analyse = await run_in_threadpool(analysiere, rohdaten, verzeichnis(), version)
        except EinleseFehler as fehler:
            eingefuegt = text if isinstance(text, str) else ""
            return startseite_zeigen(request, str(fehler), eingefuegt[:200_000], status=422)
        ablage.lege_ab(analyse)
        return RedirectResponse(f"/analyse/{analyse.kennung}", status_code=303)

    @app.post("/analyse/{kennung}/version", response_model=None)
    async def neu_pruefen(kennung: str, request: Request) -> Response:
        alt = ablage.hole(kennung)
        if alt is None:
            raise HTTPException(404, "Analyse nicht (mehr) vorhanden")
        formular = await request.form()
        version = formular.get("version")
        version = version if isinstance(version, str) and version in VERSIONEN else ""
        analyse = await run_in_threadpool(analysiere, alt.rohdaten, verzeichnis(), version)
        ablage.lege_ab(analyse)
        return RedirectResponse(f"/analyse/{analyse.kennung}", status_code=303)

    @app.get("/analyse/{kennung}", response_class=HTMLResponse)
    def analyse_zeigen(kennung: str, request: Request) -> HTMLResponse:
        analyse = ablage.hole(kennung)
        if analyse is None:
            raise HTTPException(404, "Analyse nicht (mehr) vorhanden")
        return vorlagen.TemplateResponse(
            request,
            "analyse.html",
            {"version": __version__, "analyse": analyse, "versionen": VERSIONEN},
        )

    @app.get("/analyse/{kennung}/telegramm/{nummer}", response_class=HTMLResponse)
    def telegramm_zeigen(kennung: str, nummer: int, request: Request) -> HTMLResponse:
        analyse = ablage.hole(kennung)
        telegramm = analyse.telegramm(nummer) if analyse else None
        if analyse is None or telegramm is None:
            raise HTTPException(404, "Telegramm nicht vorhanden")
        befunde = [b for b in analyse.befunde if b.telegramm == nummer]
        return vorlagen.TemplateResponse(
            request,
            "telegramm.html",
            {
                "version": __version__,
                "analyse": analyse,
                "t": telegramm,
                "befunde": befunde,
                "zeilen": telegramm.xml.splitlines() or [""],
            },
        )

    def fahrt_seite(
        kennung: str, index: int, request: Request, mit_rmv: bool = False
    ) -> HTMLResponse:
        analyse = ablage.hole(kennung)
        fahrt = analyse.fahrt(index) if analyse else None
        if analyse is None or fahrt is None:
            raise HTTPException(404, "Fahrt nicht vorhanden")
        perlenschnur = baue_perlenschnur(fahrt, analyse.telegramme)
        abgleich = None
        if mit_rmv:
            try:
                abruf = rmv_abruf()
            except RmvFehler as fehler:
                abgleich = Abgleich(fehler=str(fehler))
            else:
                abgleich = gleiche_ab(perlenschnur, abruf)
        return vorlagen.TemplateResponse(
            request,
            "fahrt.html",
            {
                "version": __version__,
                "analyse": analyse,
                "index": index,
                "p": perlenschnur,
                "rmv": abgleich,
            },
        )

    @app.get("/analyse/{kennung}/fahrt/{index}", response_class=HTMLResponse)
    def fahrt_zeigen(kennung: str, index: int, request: Request) -> HTMLResponse:
        return fahrt_seite(kennung, index, request)

    @app.get("/analyse/{kennung}/fahrt/{index}/rmv", response_class=HTMLResponse)
    async def fahrt_mit_rmv(kennung: str, index: int, request: Request) -> HTMLResponse:
        return await run_in_threadpool(fahrt_seite, kennung, index, request, True)

    def anzeiger_analyse(kennung: str, azb_id: str) -> Analyse:
        analyse = ablage.hole(kennung)
        if analyse is None or azb_id not in {a.azb_id for a in analyse.anzeiger}:
            raise HTTPException(404, "Anzeiger nicht vorhanden")
        return analyse

    # Die Teilansicht zuerst: {azb_id:path} würde sonst auch „…/tafel“ schlucken.
    @app.get("/analyse/{kennung}/anzeiger/{azb_id:path}/tafel", response_class=HTMLResponse)
    def anzeiger_tafel(
        kennung: str,
        azb_id: str,
        request: Request,
        zeit: int = Query(ge=0, le=ZEIT_MAX),
        zeilen: int = Query(8, ge=1, le=ZEILEN_MAX),
    ) -> HTMLResponse:
        analyse = anzeiger_analyse(kennung, azb_id)
        stand = tafel(analyse.abfahrten, azb_id, datetime.fromtimestamp(zeit, UTC), zeilen)
        return vorlagen.TemplateResponse(
            request,
            "_tafel.html",
            {
                "t": stand,
                "kennung": kennung,
                "meldungen": ausschnitte(stand, analyse.telegramme, analyse.befunde),
            },
        )

    @app.get("/analyse/{kennung}/anzeiger/{azb_id:path}", response_class=HTMLResponse)
    def anzeiger_zeigen(
        kennung: str,
        azb_id: str,
        request: Request,
        zeit: int | None = Query(None, ge=0, le=ZEIT_MAX),
        zeilen: int = Query(8, ge=1, le=ZEILEN_MAX),
    ) -> HTMLResponse:
        analyse = anzeiger_analyse(kennung, azb_id)
        zeitraum = zeitraum_anzeiger(analyse.abfahrten, azb_id)
        if zeitraum is not None and analyse.zeitraum is not None:
            zeitraum = (zeitraum[0], max(zeitraum[1], analyse.zeitraum[1]))
        if zeit is not None:
            zeitpunkt = datetime.fromtimestamp(zeit, UTC)
        elif zeitraum is not None:
            zeitpunkt = zeitraum[0]
        else:
            zeitpunkt = datetime.now(UTC)
        stand = tafel(analyse.abfahrten, azb_id, zeitpunkt, zeilen)
        return vorlagen.TemplateResponse(
            request,
            "anzeiger.html",
            {
                "version": __version__,
                "analyse": analyse,
                "anzeiger": next(a for a in analyse.anzeiger if a.azb_id == azb_id),
                "t": stand,
                "kennung": kennung,
                "meldungen": ausschnitte(stand, analyse.telegramme, analyse.befunde),
                "zeitraum": [int(z.timestamp()) for z in zeitraum] if zeitraum else None,
                "zeit": int(zeitpunkt.timestamp()),
                "zeilen": zeilen,
                "countdown": int(COUNTDOWN.total_seconds() // 60),
            },
        )

    @app.get("/analyse/{kennung}/excel")
    def excel_herunterladen(kennung: str) -> Response:
        analyse = ablage.hole(kennung)
        if analyse is None:
            raise HTTPException(404, "Analyse nicht (mehr) vorhanden")
        return Response(
            erzeuge_excel(analyse),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{dateiname(analyse)}"'},
        )

    @app.get("/gesund")
    def gesund() -> dict[str, str]:
        return {"zustand": "ok", "version": __version__}

    return app
