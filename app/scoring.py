"""Motor de puntuacion transparente: percentiles por factor + pesos por horizonte."""
from __future__ import annotations

from typing import Any

from . import config
from .metrics import factor_values, _safe


# Factores que se puntuan de forma absoluta (no por percentil)
ABSOLUTE_FACTORS = {"above_ma200", "above_ma50", "golden_cross", "rsi_zone", "beta_balance", "analyst_consensus"}
# Factores de valoracion: si faltan y la empresa no es rentable, se penalizan
VALUATION_FACTORS = {"forward_pe", "peg", "ev_ebitda", "p_fcf"}
# Factores donde un valor <= 0 no es valido (se penaliza en lugar de rankear)
NON_POSITIVE_INVALID = {"forward_pe", "peg", "ev_ebitda", "p_fcf", "ps", "debt_equity"}


def rsi_zone_score(rsi: float) -> float:
    """Puntua el RSI segun lo saludable de la zona (optimo 50-62; sobrecompra y cuchillo cayendo penalizan)."""
    if rsi >= 50 and rsi <= 62:
        return 100.0 - abs(rsi - 56.0) * 0.8
    if 62 < rsi <= 75:
        return 95.0 - (rsi - 62) * 2.5
    if 40 <= rsi < 50:
        return 72.0 + (rsi - 40) * 2.3
    if rsi > 75:
        return max(15.0, 62.5 - (rsi - 75) * 2.5)
    return max(20.0, 72.0 - (40 - rsi) * 1.6)


def beta_balance_score(beta: float) -> float:
    """Prefiere betas cercanos a 1.1-1.2; penaliza betas muy altos y premia algo los defensivos."""
    if beta <= 0:
        return 50.0
    return max(0.0, min(100.0, 100.0 - abs(beta - 1.15) * 55.0))


def absolute_score(key: str, raw: float | None, metrics: dict) -> float:
    if raw is None:
        return 50.0
    if key == "rsi_zone":
        return rsi_zone_score(raw)
    if key == "beta_balance":
        return beta_balance_score(raw)
    if key == "analyst_consensus":
        return max(0.0, min(100.0, (raw - 1.0) * 25.0))
    # booleanos 0/100
    return 100.0 if raw >= 50 else 0.0


def percentile_scores(values: list[float | None], higher_better: bool) -> list[float]:
    """Percentil 0-100 de cada valor dentro de la muestra valida (mejor = 100). Ties promedian rangos."""
    idx = [i for i, v in enumerate(values) if v is not None]
    out = [50.0] * len(values)
    n = len(idx)
    if n < 2:
        for i in idx:
            out[i] = 50.0
        return out
    ordered = sorted(idx, key=lambda i: values[i])  # ascendente
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and values[ordered[j + 1]] == values[ordered[i]]:
            j += 1
        avg_rank = (i + j) / 2.0
        for k in range(i, j + 1):
            ranks[k] = avg_rank
        i = j + 1
    for pos, stock_idx in enumerate(ordered):
        pct = ranks[pos] / (n - 1) * 100.0
        out[stock_idx] = pct if higher_better else 100.0 - pct
    return out


def format_factor_raw(key: str, raw: float | None) -> str:
    if raw is None:
        return "n/d"
    fmt = config.FACTOR_FORMAT.get(key, "ratio")
    if fmt == "pct":
        return f"{raw:+,.1f}%" if key.startswith(("ret_", "alpha_", "rev_growth", "eps_growth", "target_upside", "net_cash")) else f"{raw:,.1f}%"
    if fmt == "negpct":
        return f"{raw:,.1f}%"
    if fmt == "ratio":
        return f"{raw:,.2f}"
    if fmt == "bool":
        return "Sí" if raw >= 50 else "No"
    if fmt == "score5":
        return f"{raw:.1f} / 5"
    return f"{raw:,.2f}"


class ScoringEngine:
    """Calcula puntuaciones de todos los valores para ambos horizontes."""

    def __init__(self, metrics_list: list[dict]):
        self.metrics: dict[str, dict] = {m["symbol"]: m for m in metrics_list if m.get("symbol")}
        self.symbols = sorted(self.metrics)
        self.fv: dict[str, dict[str, float | None]] = {
            s: factor_values(self.metrics[s]) for s in self.symbols
        }
        self.factor_scores: dict[str, dict[str, float]] = {}
        self.factor_imputed: dict[str, dict[str, bool]] = {}
        self._build_factor_scores()
        self.results: dict[str, dict[str, dict]] = {"long": {}, "medium": {}}
        self._build_results()

    # -- utilidades internas ------------------------------------------------

    def _is_unprofitable(self, m: dict) -> bool:
        eps = m.get("eps_ttm")
        fcf = m.get("fcf")
        return (eps is not None and eps <= 0) or (fcf is not None and fcf <= 0)

    def _all_factor_keys(self) -> set[str]:
        keys: set[str] = set()
        for cats in (config.LONG_CATEGORIES, config.MEDIUM_CATEGORIES):
            for _, _, _, factors in cats:
                for key, _ in factors:
                    keys.add(key)
        return keys

    def _build_factor_scores(self) -> None:
        for key in sorted(self._all_factor_keys()):
            scores: dict[str, float] = {}
            imputed: dict[str, bool] = {}
            if key in ABSOLUTE_FACTORS:
                for s in self.symbols:
                    raw = self.fv[s].get(key)
                    scores[s] = absolute_score(key, raw, self.metrics[s])
                    imputed[s] = raw is None
            else:
                higher_better = key not in config.LOWER_IS_BETTER
                values: list[float | None] = []
                penalized: list[bool] = []
                for s in self.symbols:
                    raw = self.fv[s].get(key)
                    pen = False
                    if raw is not None and key in NON_POSITIVE_INVALID and raw <= 0:
                        # P/E, PEG, EV/EBITDA, P/FCF negativos = empresa sin beneficios: no es "barata"
                        raw = None
                        pen = True
                    values.append(raw)
                    penalized.append(pen)
                pcts = percentile_scores(values, higher_better)
                for i, s in enumerate(self.symbols):
                    raw_val = self.fv[s].get(key)
                    if raw_val is None:
                        if key in VALUATION_FACTORS and (self._is_unprofitable(self.metrics[s]) or penalized[i]):
                            scores[s] = 12.0
                        elif penalized[i]:
                            scores[s] = 12.0
                        else:
                            scores[s] = 50.0
                        imputed[s] = True
                    else:
                        scores[s] = pcts[i]
                        imputed[s] = False
            self.factor_scores[key] = scores
            self.factor_imputed[key] = imputed

    def _build_results(self) -> None:
        for horizon, cats in (("long", config.LONG_CATEGORIES), ("medium", config.MEDIUM_CATEGORIES)):
            for s in self.symbols:
                total = 0.0
                cat_out = []
                for cat_key, cat_label, cat_weight, factors in cats:
                    cat_score = 0.0
                    fac_out = []
                    for key, fweight in factors:
                        raw = self.fv[s].get(key)
                        score = self.factor_scores[key][s]
                        cat_score += score * fweight
                        fac_out.append({
                            "key": key,
                            "label": config.FACTOR_LABELS.get(key, key),
                            "raw": raw,
                            "raw_display": format_factor_raw(key, raw),
                            "score": round(score, 1),
                            "weight": fweight,
                            "imputed": self.factor_imputed[key][s],
                            "contribution": round(cat_weight * fweight * score, 3),
                        })
                    total += cat_score * cat_weight
                    cat_out.append({
                        "key": cat_key,
                        "label": cat_label,
                        "weight": cat_weight,
                        "score": round(cat_score, 1),
                        "factors": fac_out,
                    })
                self.results[horizon][s] = {
                    "symbol": s,
                    "horizon": horizon,
                    "score": round(total, 1),
                    "categories": cat_out,
                }
            # ranking
            ranked = sorted(
                self.symbols,
                key=lambda x: (-self.results[horizon][x]["score"], -(self.metrics[x].get("market_cap") or 0), x),
            )
            for i, s in enumerate(ranked, start=1):
                self.results[horizon][s]["rank"] = i
            self.results[horizon]["_order"] = ranked  # type: ignore[assignment]

    # -- API publica --------------------------------------------------------

    def score(self, symbol: str, horizon: str) -> dict | None:
        symbol = symbol.upper()
        return self.results.get(horizon, {}).get(symbol)

    def order(self, horizon: str) -> list[str]:
        return list(self.results.get(horizon, {}).get("_order", []))  # type: ignore[arg-type]

    def ranking(self, horizon: str, sector: str | None = None, tech_only: bool = False,
                query: str | None = None, limit: int | None = None, offset: int = 0) -> dict:
        order = self.order(horizon)
        q = (query or "").strip().lower()
        rows = []
        for s in order:
            m = self.metrics[s]
            if sector and sector not in ("all", "Todos", ""):
                if m.get("sector") != sector:
                    continue
            if tech_only and not m.get("is_tech"):
                continue
            if q and q not in s.lower() and q not in (m.get("name") or "").lower():
                continue
            rows.append(s)
        total = len(rows)
        if limit is not None:
            rows = rows[offset: offset + limit]
        out = []
        for s in rows:
            m = self.metrics[s]
            sc = self.results[horizon][s]
            other = self.results["medium" if horizon == "long" else "long"][s]
            out.append({
                "symbol": s,
                "name": m.get("name"),
                "sector": m.get("sector"),
                "sector_es": m.get("sector_es"),
                "is_tech": m.get("is_tech"),
                "price": m.get("price"),
                "change_pct": m.get("change_pct"),
                "market_cap": m.get("market_cap"),
                "score": sc["score"],
                "rank": sc["rank"],
                "other_score": other["score"],
                "other_rank": other["rank"],
                "categories": {c["key"]: c["score"] for c in sc["categories"]},
                "metrics": {
                    "cagr_since_ipo": m.get("cagr_since_ipo"),
                    "total_return_since_ipo": m.get("total_return_since_ipo"),
                    "ret_1y": m.get("ret_1y"),
                    "ret_ytd": m.get("ret_ytd"),
                    "drawdown_from_ath": m.get("drawdown_from_ath"),
                    "forward_pe": m.get("forward_pe"),
                    "revenue_growth": m.get("revenue_growth"),
                    "operating_margin": m.get("operating_margin"),
                    "alpha_1y": m.get("alpha_1y"),
                    "ret_6m": m.get("ret_6m"),
                    "ret_3m": m.get("ret_3m"),
                    "volatility_1y": m.get("volatility_1y"),
                    "rsi": m.get("rsi"),
                    "above_ma200": m.get("above_ma200"),
                },
            })
        return {"horizon": horizon, "total": total, "count": len(out), "rows": out}

    def category_leaders(self, horizon: str) -> list[dict]:
        """Mejor valor del universo en cada categoria (con filtro de calidad minima)."""
        cats = config.LONG_CATEGORIES if horizon == "long" else config.MEDIUM_CATEGORIES
        leaders = []
        for cat_key, cat_label, cat_weight, _ in cats:
            best = None
            for s in self.symbols:
                m = self.metrics[s]
                # filtros minimos para evitar falsos lideres por datos incompletos
                if (m.get("market_cap") or 0) < 2e9:
                    continue
                if (m.get("avg_dollar_volume_20d") or 0) < 5e6:
                    continue
                if cat_key in ("crecimiento", "catalizadores") and not (m.get("revenue_ttm") or 0) > 0:
                    continue
                if cat_key in ("calidad", "valoracion") and (m.get("eps_ttm") is None or (m.get("eps_ttm") or 0) <= 0):
                    continue
                if cat_key == "historia" and (m.get("years_listed") or 0) < 3:
                    continue
                sc = next(c for c in self.results[horizon][s]["categories"] if c["key"] == cat_key)
                val = (sc["score"], m.get("market_cap") or 0)
                if best is None or val > best[0]:
                    best = (val, s, sc)
            if best:
                _, s, sc = best
                m = self.metrics[s]
                leaders.append({
                    "category": cat_key,
                    "label": cat_label,
                    "weight": cat_weight,
                    "symbol": s,
                    "name": m.get("name"),
                    "sector_es": m.get("sector_es"),
                    "is_tech": m.get("is_tech"),
                    "score": sc["score"],
                    "highlights": [
                        {"label": f["label"], "raw_display": f["raw_display"], "score": f["score"]}
                        for f in sorted(sc["factors"], key=lambda x: -x["score"])[:2]
                    ],
                })
        return leaders
