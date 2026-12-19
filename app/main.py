"""API HTTP de Norte Bursatil (FastAPI)."""
from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import config, ingest, narrative
from .service import normalize_symbol, service

app = FastAPI(
    title="Norte Bursátil",
    description="Analizador cuantitativo de acciones de EE. UU. con veredicto de inversionista experto.",
    version="1.0.0",
    docs_url="/api/docs",
    redoc_url=None,
)
app.add_middleware(GZipMiddleware, minimum_size=800)


@app.on_event("startup")
def _startup() -> None:
    try:
        service.ensure_loaded()
    except Exception:
        pass


class AnalyzeBody(BaseModel):
    ticker: str


class RefreshBody(BaseModel):
    ticker: str | None = None
    force: bool = True


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(config.STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/api/status")
def api_status() -> dict:
    return service.status()


@app.get("/api/rankings")
def api_rankings(
    horizon: str = Query("long", pattern="^(long|medium)$"),
    sector: str | None = None,
    tech_only: bool = False,
    q: str | None = None,
    limit: int = Query(60, ge=1, le=600),
    offset: int = Query(0, ge=0),
) -> dict:
    return service.rankings(horizon, sector=sector, tech_only=tech_only, query=q, limit=limit, offset=offset)


@app.get("/api/verdict")
def api_verdict(horizon: str = Query("long", pattern="^(long|medium)$")) -> dict:
    return service.verdict(horizon)


@app.get("/api/stock/{symbol}")
def api_stock(symbol: str, horizon: str | None = Query(None, pattern="^(long|medium)$")) -> dict:
    try:
        return service.detail(symbol, horizon)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"La acción {normalize_symbol(symbol)} todavía no está analizada. Añádela desde el buscador o actualiza los datos.")


@app.get("/api/search")
def api_search(q: str = Query("", max_length=60)) -> dict:
    return service.search(q)


@app.post("/api/analyze")
def api_analyze(body: AnalyzeBody) -> dict:
    try:
        return service.analyze(body.ticker)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"No se pudo completar el análisis: {type(exc).__name__}: {exc}")


@app.post("/api/refresh")
def api_refresh(body: RefreshBody | None = None) -> dict:
    body = body or RefreshBody()
    if body.ticker:
        sym = normalize_symbol(body.ticker)
        try:
            rec = ingest.fetch_symbol(sym, force=body.force)
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"No se pudo actualizar {sym}: {exc}")
        if not rec.get("overview") and not rec.get("history"):
            raise HTTPException(status_code=404, detail=f"No se encontraron datos para {sym}.")
        service.ensure_loaded(force=True)
        return {"refreshed": sym, "status": service.status()}
    return service.start_refresh(force=body.force)


@app.get("/api/methodology")
def api_methodology() -> dict:
    return service.methodology()


@app.exception_handler(404)
def _not_found(request: Any, exc: Any) -> JSONResponse:
    if getattr(request, "url", None) and str(request.url.path).startswith("/api/"):
        return JSONResponse(status_code=404, content={"detail": "Recurso no encontrado."})
    return JSONResponse(status_code=404, content={"detail": "No encontrado."})


config.STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(config.STATIC_DIR)), name="static")
