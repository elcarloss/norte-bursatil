"""Capa de servicio: estado, rankings, fichas, busqueda, analisis bajo demanda y refresco."""
from __future__ import annotations

import json
import re
import threading
from datetime import datetime, timezone
from typing import Any

from . import config, dataprovider as dp, ingest, metrics as metrics_mod, narrative as nar, scoring
from .universe import load_universe


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _redondea(valor: Any, decimales: int) -> float | None:
    """Un numero redondeado, o None si el dato no existe."""
    try:
        return round(float(valor), decimales)
    except (TypeError, ValueError):
        return None


def normalize_symbol(ticker: str) -> str:
    s = re.sub(r"\s+", "", str(ticker or "")).upper().strip("$")
    if re.match(r"^[A-Z]{1,5}-[A-Z]$", s):
        s = s.replace("-", ".")
    return s


FACTOR_DESCRIPTIONS = {
    "rev_growth_ttm": "Variación interanual de los ingresos de los últimos doce meses.",
    "eps_growth_ttm": "Variación interanual del beneficio por acción (solo empresas con BPA positivo).",
    "rev_cagr_3y": "Crecimiento anual compuesto de ingresos en los últimos 3 ejercicios fiscales.",
    "eps_cagr_3y": "Crecimiento anual compuesto del beneficio (base positiva).",
    "eps_growth_fcst_3y": "Crecimiento anual esperado del BPA a 3 años según el consenso.",
    "gross_margin": "Beneficio bruto / ingresos.",
    "operating_margin": "Beneficio operativo / ingresos.",
    "fcf_margin": "Flujo de caja libre / ingresos.",
    "roic": "Retorno sobre el capital invertido.",
    "debt_equity": "Deuda total / patrimonio contable (menor es mejor).",
    "net_cash_to_mcap": "Caja neta (caja − deuda) / capitalización.",
    "current_ratio": "Activo corriente / pasivo corriente.",
    "profitable_years_share": "Porcentaje de los últimos ejercicios con beneficio neto positivo.",
    "peg": "P/E dividido por el crecimiento esperado (menor es mejor).",
    "forward_pe": "Precio / beneficio estimado próximos 12 meses (menor es mejor).",
    "ev_ebitda": "Valor de empresa / EBITDA (menor es mejor).",
    "p_fcf": "Capitalización / flujo de caja libre (menor es mejor).",
    "ps": "Capitalización / ventas (menor es mejor).",
    "cagr_since_ipo": "Retorno anual compuesto desde la salida a bolsa (precio ajustado por splits, sin dividendos).",
    "max_drawdown_ipo": "Mayor caída pico-valle desde la salida a bolsa (menor magnitud es mejor).",
    "positive_years_share": "Porcentaje de años calendario con retorno positivo.",
    "drawdown_from_ath": "Cuánto ha caído el precio desde su máximo histórico (cuanto más cerca del máximo, mejor).",
    "ret_5y": "Retorno total (con dividendos) a 5 años.",
    "ret_3y": "Retorno total a 3 años.",
    "ret_1y": "Retorno total a 12 meses.",
    "alpha_1y": "Diferencia de retorno (sin dividendos) frente al S&P 500 a 12 meses.",
    "above_ma200": "El precio está por encima de su media móvil de 200 sesiones.",
    "above_ma50": "El precio está por encima de su media móvil de 50 sesiones.",
    "golden_cross": "La media de 50 sesiones está por encima de la de 200.",
    "dist_from_52w_high": "Distancia al máximo de las últimas 52 semanas.",
    "analyst_consensus": "Recomendación media de analistas (Strong Buy=5 … Strong Sell=1).",
    "target_upside": "Potencial hasta el precio objetivo medio de los analistas.",
    "ret_6m": "Retorno total a 6 meses.",
    "ret_3m": "Retorno total a 3 meses.",
    "ret_12m": "Retorno total a 12 meses.",
    "momentum_12_1": "Retorno de los últimos 12 meses excluyendo el último mes.",
    "rsi_zone": "RSI(14) de 14 sesiones; puntúa mejor en zona 50-62 y penaliza sobrecompra o caída libre.",
    "volatility_1y": "Volatilidad anualizada de los retornos diarios (menor es mejor).",
    "max_drawdown_5y": "Mayor caída pico-valle en los últimos 5 años (menor es mejor).",
    "beta_balance": "Beta de 5 años; cerca de 1,15 se considera equilibrio razonable.",
    "short_pct_float": "Porcentaje del float vendido en corto (menor es mejor).",
}


class Service:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.engine: scoring.ScoringEngine | None = None
        self.benchmark: dict = {}
        self.raws: dict[str, dict] = {}
        self.loaded_at: str | None = None
        self.refresh: dict[str, Any] = self._idle_refresh()
        self._verdict_cache: dict[str, dict] = {}

    @staticmethod
    def _idle_refresh() -> dict:
        return {
            "running": False, "done": 0, "total": 0, "current": None,
            "started_at": None, "finished_at": None, "errors": [], "message": "inactivo",
        }

    # -- carga -------------------------------------------------------------

    def ensure_loaded(self, force: bool = False) -> scoring.ScoringEngine:
        with self._lock:
            if self.engine is None or force:
                self._load_locked()
            assert self.engine is not None
            return self.engine

    def _load_locked(self) -> None:
        try:
            self.benchmark = ingest.fetch_benchmark()
        except Exception:
            self.benchmark = {}
        raws: dict[str, dict] = {}
        for f in sorted(config.CACHE_DIR.glob("*.json")):
            if f.name.startswith("_"):
                continue
            try:
                rec = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            sym = (rec.get("symbol") or f.stem).upper()
            raws[sym] = rec
        # incluir simbolos del universo aun sin cache (se ignoran si no hay datos)
        mlist = []
        for sym, rec in raws.items():
            try:
                m = metrics_mod.compute_metrics(rec, self.benchmark)
            except Exception:
                continue
            if m.get("symbol") and m.get("price") is not None:
                mlist.append(m)
        self.raws = raws
        self.engine = scoring.ScoringEngine(mlist)
        self.loaded_at = now_iso()
        self._verdict_cache.clear()

    def _invalidate(self) -> None:
        self._verdict_cache.clear()

    # -- estado ------------------------------------------------------------

    def status(self) -> dict:
        eng = self.ensure_loaded()
        with self._lock:
            raws = self.raws
            fetched = [r.get("fetched_at") for r in raws.values() if r.get("fetched_at")]
            tech = sum(1 for s in eng.symbols if eng.metrics[s].get("is_tech"))
            sectors: dict[str, int] = {}
            for s in eng.symbols:
                es = eng.metrics[s].get("sector_es", "Otros")
                sectors[es] = sectors.get(es, 0) + 1
            universe_symbols = {u["symbol"] for u in load_universe()}
            universe_size = len(universe_symbols)
            extra = [s for s in eng.symbols if s not in universe_symbols]
            quote_dates = [eng.metrics[s].get("quote_date") for s in eng.symbols if eng.metrics[s].get("quote_date")]
            missing = [s for s in eng.symbols if not (raws.get(s, {}).get("ipo_history"))]
            return {
                "analyzed": len(eng.symbols),
                "universe_size": universe_size,
                "extra_symbols": extra,
                "tech_count": tech,
                "sectors": [{"sector": k, "count": v} for k, v in sorted(sectors.items(), key=lambda x: -x[1])],
                "loaded_at": self.loaded_at,
                "oldest_fetch": min(fetched) if fetched else None,
                "newest_fetch": max(fetched) if fetched else None,
                "latest_quote_date": max(quote_dates) if quote_dates else None,
                "benchmark": self.benchmark,
                "refresh": dict(self.refresh),
                "without_ipo_history": missing,
            }

    # -- rankings y veredictos ---------------------------------------------

    def rankings(self, horizon: str, sector: str | None = None, tech_only: bool = False,
                 query: str | None = None, limit: int = 50, offset: int = 0) -> dict:
        if horizon not in ("long", "medium"):
            horizon = "long"
        eng = self.ensure_loaded()
        res = eng.ranking(horizon, sector=sector, tech_only=tech_only, query=query, limit=limit, offset=offset)
        res["generated_at"] = now_iso()
        return res

    def verdict(self, horizon: str) -> dict:
        if horizon not in ("long", "medium"):
            horizon = "long"
        eng = self.ensure_loaded()
        with self._lock:
            cached = self._verdict_cache.get(horizon)
            if cached is not None:
                return cached
            v = nar.build_verdict(eng, horizon, self.benchmark)
            self._verdict_cache[horizon] = v
            return v

    # -- ficha de una accion -----------------------------------------------

    def _chart_payload(self, raw: dict) -> dict:
        """Las series del grafico, con los valores de cada dia.

        Ademas del cierre (que es lo que se dibuja) se mandan la apertura, el
        maximo, el minimo y el volumen de cada sesion, para que al pasar el
        cursor por el grafico se sepa como fue ese dia.
        """
        ipo = raw.get("ipo_history") or []
        hist = raw.get("history") or []
        ipo_series = [
            {
                "t": r[0],
                "o": _redondea(r[1], 6),
                "h": _redondea(r[2], 6),
                "l": _redondea(r[3], 6),
                "c": _redondea(r[4], 6),
                "v": r[5] if len(r) > 5 else None,
            }
            for r in ipo
        ]
        daily = {
            "t": [r[0] for r in hist],
            "c": [_redondea(r[4], 4) for r in hist],
            "a": [_redondea(r[5] if r[5] is not None else r[4], 4) for r in hist],
            "h": [_redondea(r[2], 4) for r in hist],
            "l": [_redondea(r[3], 4) for r in hist],
            "o": [_redondea(r[1], 4) for r in hist],
            "v": [r[6] if len(r) > 6 else None for r in hist],
        }
        return {"ipo": ipo_series, "daily": daily}

    def detail(self, symbol: str, horizon: str | None = None) -> dict:
        sym = normalize_symbol(symbol)
        eng = self.ensure_loaded()
        m = eng.metrics.get(sym)
        if not m:
            raise KeyError(sym)
        raw = self.raws.get(sym) or ingest.load_raw(sym) or {}
        sc_long = eng.score(sym, "long")
        sc_medium = eng.score(sym, "medium")
        narratives = {h: nar.build_stock_narrative(eng, sym, h) for h in ("long", "medium")}
        comps = raw.get("components") or {}
        quality = {
            "fetched_at": raw.get("fetched_at"),
            "components": {k: bool(v.get("ok")) for k, v in comps.items()},
            "errors": raw.get("errors") or {},
            "history_days": len(raw.get("history") or []),
            "ipo_quarters": len(raw.get("ipo_history") or []),
        }
        return {
            "symbol": sym,
            "metrics": m,
            "scores": {"long": sc_long, "medium": sc_medium},
            "narratives": narratives,
            "chart": self._chart_payload(raw),
            "data_quality": quality,
            "generated_at": now_iso(),
            "disclaimer": nar.DISCLAIMER,
            "meta": {"long": nar.HORIZON_META["long"], "medium": nar.HORIZON_META["medium"]},
            "default_horizon": horizon if horizon in ("long", "medium") else "long",
        }

    # -- busqueda ----------------------------------------------------------

    def _remote_search(self, q: str) -> list[dict]:
        try:
            r = dp.http_get("https://stockanalysis.com/api/search", params={"q": q}, timeout=15, retries=1)
            data = r.json().get("data") or []
        except Exception:
            return []
        out = []
        for item in data:
            if not isinstance(item, dict):
                continue
            if item.get("t") != "s":
                continue
            s = str(item.get("s") or "")
            if not s or "/" in s or "-" in s:
                continue
            out.append({"symbol": s.upper(), "name": item.get("n") or s})
        return out

    def search(self, q: str) -> dict:
        q = (q or "").strip()
        if not q:
            return {"query": q, "results": []}
        eng = self.ensure_loaded()
        analyzed = set(eng.symbols)
        seen: set[str] = set()
        results: list[dict] = []
        ql = q.lower()
        # locales primero (coincidencia por simbolo o nombre)
        local = []
        for s in eng.symbols:
            mm = eng.metrics[s]
            if ql in s.lower() or ql in (mm.get("name") or "").lower():
                rank = 0 if s.lower() == ql else (1 if s.lower().startswith(ql) else 2)
                local.append((rank, s, mm.get("name")))
        local.sort(key=lambda x: (x[0], x[1]))
        for _, s, name in local[:8]:
            seen.add(s)
            results.append({"symbol": s, "name": name, "analyzed": s in analyzed})
        for item in self._remote_search(q):
            s = item["symbol"]
            if s in seen:
                continue
            seen.add(s)
            results.append({"symbol": s, "name": item["name"], "analyzed": s in analyzed})
            if len(results) >= 14:
                break
        return {"query": q, "results": results[:14]}

    def resolve_symbol(self, ticker: str) -> str | None:
        sym = normalize_symbol(ticker)
        if not sym or len(sym) > 12:
            return None
        # Si ya esta analizado, vale
        eng = self.ensure_loaded()
        if sym in eng.symbols:
            return sym
        # Buscar en StockAnalysis para validar que existe como accion de EE. UU.
        candidates = self._remote_search(sym)
        for c in candidates:
            if c["symbol"] == sym:
                return sym
        alt = sym.replace(".", "-")
        for c in candidates:
            if c["symbol"] in (alt, alt.replace("-", ".")):
                return c["symbol"]
        # ultimo intento: probar directo si parece ticker valido
        if re.match(r"^[A-Z]{1,5}(\.[A-Z])?$", sym):
            try:
                ov = dp.fetch_overview(sym)
                if ov.get("name"):
                    return sym
            except Exception:
                return None
        return None

    # -- analisis bajo demanda ---------------------------------------------

    def analyze(self, ticker: str) -> dict:
        sym = self.resolve_symbol(ticker)
        if not sym:
            raise ValueError(f"No se encontró una acción de EE. UU. con el símbolo '{ticker}'. Prueba con el ticker exacto (por ejemplo AAPL, NVDA, CRWD).")
        rec = ingest.fetch_symbol(sym, force=True)
        if not rec.get("overview") and not rec.get("history"):
            errs = "; ".join(f"{k}: {v}" for k, v in (rec.get("errors") or {}).items())
            raise ValueError(f"No se pudieron obtener datos para {sym}. {errs}")
        with self._lock:
            self._load_locked()
        return self.detail(sym)

    # -- refresco en segundo plano -----------------------------------------

    def start_refresh(self, force: bool = True) -> dict:
        with self._lock:
            if self.refresh.get("running"):
                return dict(self.refresh)
            base = [u["symbol"] for u in load_universe()]
            extra = [s for s in self.raws.keys() if s not in set(base)]
            symbols = base + sorted(extra)
            self.refresh = {
                "running": True, "done": 0, "total": len(symbols), "current": None,
                "started_at": now_iso(), "finished_at": None, "errors": [],
                "message": "actualizando", "force": force,
            }
            t = threading.Thread(target=self._refresh_worker, args=(symbols, force), daemon=True)
            t.start()
            return dict(self.refresh)

    def _refresh_worker(self, symbols: list[str], force: bool) -> None:
        def progress(done: int, total: int, sym: str) -> None:
            with self._lock:
                self.refresh["done"] = done
                self.refresh["total"] = total
                self.refresh["current"] = sym

        bad: list[str] = []
        try:
            results = ingest.fetch_many(symbols, force=force, workers=6, progress=progress)
            bad = [s for s, st in results.items() if st != "ok"]
            try:
                ingest.fetch_benchmark(force=force)
            except Exception:
                pass
            with self._lock:
                self._load_locked()
        except Exception as exc:
            with self._lock:
                self.refresh["errors"] = [str(exc)[:300]]
        finally:
            with self._lock:
                self.refresh["running"] = False
                self.refresh["current"] = None
                self.refresh["finished_at"] = now_iso()
                self.refresh["errors"] = bad[:40]
                if not self.refresh["errors"]:
                    self.refresh["message"] = "completado"
                elif self.refresh["errors"]:
                    self.refresh["message"] = "completado con incidencias"

    # -- metodologia -------------------------------------------------------

    def methodology(self) -> dict:
        def horizon_block(key: str, cats: list, description: str) -> dict:
            meta = nar.HORIZON_META[key]
            out_cats = []
            for ckey, label, weight, factors in cats:
                out_cats.append({
                    "key": ckey,
                    "label": label,
                    "weight": weight,
                    "weight_pct": round(weight * 100),
                    "factors": [
                        {
                            "key": fkey,
                            "label": config.FACTOR_LABELS.get(fkey, fkey),
                            "weight_pct": round(fw * 100),
                            "direction": "más bajo es mejor" if fkey in config.LOWER_IS_BETTER else "más alto es mejor",
                            "description": FACTOR_DESCRIPTIONS.get(fkey, ""),
                        }
                        for fkey, fw in factors
                    ],
                })
            return {
                "key": key, "title": meta["title"], "subtitle": meta["subtitle"],
                "description": description, "categories": out_cats,
            }

        return {
            "horizons": [
                horizon_block("long", config.LONG_CATEGORIES,
                    "Modelo orientado a calidad y crecimiento a precio razonable (GARP), con peso relevante del historial desde la salida a bolsa. "
                    "Reparte 100 puntos entre siete bloques; dentro de cada bloque, los factores se ponderan según su importancia."),
                horizon_block("medium", config.MEDIUM_CATEGORIES,
                    "Modelo táctico de 6 a 18 meses que prioriza momentum y tendencia, exige catalizadores de beneficios y valoración relativa, "
                    "y descuenta el exceso de riesgo (volatilidad, drawdowns, beta y cortos)."),
            ],
            "how_it_works": [
                "Cada factor bruto se convierte en un percentil de 0 a 100 dentro del universo analizado (mejor valor = 100), lo que evita que valores atípicos distorsionen el resultado.",
                "Los factores booleanos (precio sobre medias móviles, cruce dorado) y los que tienen una zona óptima (RSI, beta, consenso de analistas) se puntúan de forma absoluta.",
                "Si falta un dato, el factor recibe una puntuación neutra de 50, salvo en valoración: una empresa sin beneficios o con flujo de caja negativo recibe 12 puntos en P/E proyectado, PEG, EV/EBITDA y precio/FCF.",
                "La puntuación de cada categoría es la media ponderada de sus factores; la puntuación final es la media ponderada de las categorías (pesos mostrados arriba).",
                "El ranking se calcula sobre todas las acciones cargadas. Puedes buscar y añadir cualquier acción cotizada en EE. UU. que no esté en el universo base.",
            ],
            "history_method": "El historial desde la salida a bolsa usa barras trimestrales ajustadas por splits (CNBC): máximos y mínimos históricos intra-trimestre, CAGR desde el primer cierre trimestral y máxima caída pico-valle con cierres trimestrales. Los retornos recientes y las métricas técnicas usan cierres diarios de 5 años ajustados por dividendos y splits (StockAnalysis/S&P Global). El retorno desde IPO es de precio (sin dividendos); el retorno a 1, 3 y 5 años sí incluye dividendos.",
            "limitations": [
                "Es un modelo cuantitativo: no lee noticias, no interpreta llamadas de resultados ni conoce cambios regulatorios o competitivos recientes.",
                "Los datos de fundamentales provienen de StockAnalysis (S&P Global Market Intelligence) y pueden llegar con horas de retraso tras cada reporte; las cotizaciones pueden tener retraso de 15 minutos según el proveedor.",
                "El universo base son las 500 acciones del S&P 500 más tecnológicas de crecimiento y ADRs relevantes; no cubre miles de microempresas ni OTC.",
                "El análisis desde IPO de empresas que cotizan desde antes de 1980 se calcula con la serie disponible desde ese año.",
                "Un score alto no garantiza ganancias: mide calidad relativa de los datos disponibles hoy, no el futuro.",
            ],
            "sources": [
                {"name": "StockAnalysis.com (datos de S&P Global Market Intelligence / Polygon)", "use": "Perfil, sector, fecha de IPO, fundamentales, ratios y historial diario de 5 años."},
                {"name": "CNBC (ts-api.cnbc.com)", "use": "Barras trimestrales desde el primer trimestre cotizado (ajustadas por splits) y referencia del S&P 500 (SPY)."},
            ],
            "disclaimer": nar.DISCLAIMER,
            "universe_note": "Universo base: 503 empresas del S&P 500 + tecnológicas de crecimiento, IPOs recientes y ADRs tecnológicos. Cualquier otra acción de EE. UU. puede añadirse desde el buscador.",
        }


service = Service()
