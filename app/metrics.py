"""Calculo de metricas derivadas: rentabilidad, riesgo, tendencia, historial desde IPO y fundamentales."""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta
from typing import Any

import numpy as np

from . import config


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _pct(a: float | None, b: float | None) -> float | None:
    """Variacion porcentual de b -> a."""
    if a is None or b is None or b == 0:
        return None
    return (a / b - 1.0) * 100.0


def _safe(v: Any) -> float | None:
    try:
        if v is None:
            return None
        f = float(v)
        if math.isnan(f) or math.isinf(f):
            return None
        return f
    except (TypeError, ValueError):
        return None


def _date(s: str) -> date | None:
    try:
        return date.fromisoformat(str(s)[:10])
    except Exception:
        return None


def _days_between(a: str | None, b: str | None) -> float | None:
    da, db = _date(a or ""), _date(b or "")
    if not da or not db:
        return None
    return (db - da).days


def rsi_wilder(closes: np.ndarray, period: int = 14) -> float | None:
    if closes is None or len(closes) < period + 1:
        return None
    diffs = np.diff(closes)
    gains = np.where(diffs > 0, diffs, 0.0)
    losses = np.where(diffs < 0, -diffs, 0.0)
    avg_gain = gains[:period].mean()
    avg_loss = losses[:period].mean()
    for i in range(period, len(diffs)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
    if avg_loss == 0:
        return 100.0 if avg_gain > 0 else 50.0
    rs = avg_gain / avg_loss
    return float(100.0 - 100.0 / (1.0 + rs))


def max_drawdown(series: np.ndarray | list[float]) -> tuple[float | None, int | None, int | None]:
    """Devuelve (mdd_pct negativo, indice_pico, indice_valle)."""
    arr = np.asarray(series, dtype=float)
    if arr.size < 2:
        return None, None, None
    peak = arr[0]
    peak_i = 0
    best = 0.0
    best_peak = None
    best_trough = None
    for i, v in enumerate(arr):
        if v > peak:
            peak = v
            peak_i = i
        dd = v / peak - 1.0
        if dd < best:
            best = dd
            best_peak = peak_i
            best_trough = i
    return best * 100.0, best_peak, best_trough


def _period_return(adj: np.ndarray, n: int, tolerance: int = 5) -> float | None:
    """Retorno de los ultimos n dias bursatiles usando precios ajustados."""
    size = len(adj)
    if size < 2:
        return None
    if size > n:
        base = adj[-1 - n]
    elif size - 1 >= n - tolerance:
        base = adj[0]
    else:
        return None
    if base <= 0:
        return None
    return (adj[-1] / base - 1.0) * 100.0


def _cagr(total_return_pct: float | None, years: float | None) -> float | None:
    if total_return_pct is None or years is None or years <= 0:
        return None
    growth = 1.0 + total_return_pct / 100.0
    if growth <= 0:
        return -100.0
    return ((growth ** (1.0 / years)) - 1.0) * 100.0


CONSENSUS_SCORE = {
    "strong buy": 5.0,
    "buy": 4.0,
    "moderate buy": 4.0,
    "outperform": 4.0,
    "hold": 3.0,
    "neutral": 3.0,
    "underperform": 2.0,
    "sell": 2.0,
    "strong sell": 1.0,
}


CONSENSUS_ES = {
    "strong buy": "Compra fuerte",
    "buy": "Compra",
    "moderate buy": "Compra moderada",
    "outperform": "Supera al mercado",
    "hold": "Mantener",
    "neutral": "Neutral",
    "underperform": "Rinde por debajo del mercado",
    "sell": "Venta",
    "strong sell": "Venta fuerte",
}


def consensus_to_number(text: Any) -> float | None:
    if not isinstance(text, str):
        return None
    return CONSENSUS_SCORE.get(text.strip().lower())


def consensus_label_es(text: Any) -> str | None:
    if not isinstance(text, str) or not text.strip():
        return None
    raw = text.strip()
    return CONSENSUS_ES.get(raw.lower(), raw)


# ---------------------------------------------------------------------------
# Metricas principales
# ---------------------------------------------------------------------------

def compute_metrics(raw: dict, benchmark: dict | None = None) -> dict:
    benchmark = benchmark or {}
    ov = raw.get("overview") or {}
    st = raw.get("stats") or {}
    hist = raw.get("history") or []
    ipo = raw.get("ipo_history") or []

    m: dict[str, Any] = {}
    symbol = (ov.get("symbol") or raw.get("symbol") or "").upper()
    m["symbol"] = symbol
    m["name"] = ov.get("name") or symbol
    m["name_full"] = ov.get("name_full") or m["name"]
    m["sector"] = ov.get("sector") or "Other"
    m["sector_es"] = config.SECTOR_ES.get(m["sector"], m["sector"])
    m["is_tech"] = m["sector"] in config.TECH_SECTORS
    m["industry"] = ov.get("industry")
    m["exchange"] = ov.get("exchange")
    m["website"] = ov.get("website")
    m["employees"] = ov.get("employees")
    m["description"] = ov.get("description")
    m["currency"] = "USD"

    # --- Cotizacion ---
    price = _safe(ov.get("price"))
    if price is None and hist:
        price = _safe(hist[-1][4])
    m["price"] = price
    m["prev_close"] = _safe(ov.get("prev_close"))
    m["change_pct"] = _safe(ov.get("change_pct"))
    m["change_abs"] = _safe(ov.get("change_abs"))
    m["day_high"] = _safe(ov.get("day_high"))
    m["day_low"] = _safe(ov.get("day_low"))
    m["volume"] = _safe(ov.get("volume"))
    m["high_52"] = _safe(ov.get("high_52"))
    m["low_52"] = _safe(ov.get("low_52"))
    m["market_state"] = ov.get("market_state")
    m["quote_time"] = ov.get("quote_time")
    m["quote_date"] = ov.get("quote_date")
    m["market_cap"] = _safe(ov.get("market_cap")) or _safe(st.get("market_cap"))
    m["enterprise_value"] = _safe(st.get("enterprise_value"))

    # --- Historial diario 5 anos ---
    dates = [r[0] for r in hist]
    closes = np.array([float(r[4]) for r in hist], dtype=float) if hist else np.array([])
    adj = np.array([float(r[5] if r[5] is not None else r[4]) for r in hist], dtype=float) if hist else np.array([])
    highs = np.array([float(r[2]) for r in hist], dtype=float) if hist else np.array([])
    lows = np.array([float(r[3]) for r in hist], dtype=float) if hist else np.array([])
    vols = np.array([float(r[6] or 0.0) for r in hist], dtype=float) if hist else np.array([])

    m["history_start"] = dates[0] if dates else None
    m["history_end"] = dates[-1] if dates else None
    m["price_date"] = dates[-1] if dates else None

    # Retornos (precios ajustados = total return)
    m["ret_1w"] = _period_return(adj, 5, tolerance=2)
    m["ret_1m"] = _period_return(adj, 21, tolerance=3)
    m["ret_3m"] = _period_return(adj, 63, tolerance=5)
    m["ret_6m"] = _period_return(adj, 126, tolerance=6)
    m["ret_1y"] = _period_return(adj, 252, tolerance=8)
    m["ret_3y"] = _period_return(adj, 756, tolerance=12)
    m["ret_5y"] = _period_return(adj, 1255, tolerance=10)
    # YTD
    m["ret_ytd"] = None
    if dates:
        year = dates[-1][:4]
        prior = [i for i, d in enumerate(dates) if d[:4] < year]
        if prior:
            m["ret_ytd"] = _pct(float(adj[-1]), float(adj[prior[-1]]))
    m["cagr_3y"] = _cagr(m["ret_3y"], 3.0)
    m["cagr_5y"] = _cagr(m["ret_5y"], 5.0)

    # Momentum 12-1
    if len(adj) > 253:
        base = adj[-253]
        ref = adj[-22]
        m["momentum_12_1"] = _pct(float(ref), float(base)) if base > 0 else None
        m["price_ret_1y"] = _pct(float(closes[-1]), float(closes[-253])) if closes[-253] > 0 else None
    else:
        m["momentum_12_1"] = None
        m["price_ret_1y"] = None

    # Volatilidad anualizada 1 ano (log-returns diarios)
    m["volatility_1y"] = None
    if len(adj) > 60:
        window = adj[-253:] if len(adj) >= 253 else adj
        rets = np.diff(np.log(window))
        rets = rets[np.isfinite(rets)]
        if len(rets) > 30:
            m["volatility_1y"] = float(np.std(rets, ddof=1) * math.sqrt(252) * 100.0)

    # Maxima caida 5 anos (serie diaria ajustada)
    mdd5, pk, tr = max_drawdown(adj)
    m["max_drawdown_5y"] = mdd5
    if mdd5 is not None and dates and pk is not None and tr is not None:
        m["max_drawdown_5y_peak_date"] = dates[pk]
        m["max_drawdown_5y_trough_date"] = dates[tr]

    # Medias moviles y RSI (calculados por nosotros)
    m["ma50"] = float(adj[-50:].mean()) if len(adj) >= 50 else None
    m["ma200"] = float(adj[-200:].mean()) if len(adj) >= 200 else None
    m["rsi"] = rsi_wilder(closes) if len(closes) > 15 else None
    last_price = float(price) if price is not None else (float(closes[-1]) if len(closes) else None)
    m["above_ma50"] = (last_price > m["ma50"]) if (last_price is not None and m["ma50"]) else None
    m["above_ma200"] = (last_price > m["ma200"]) if (last_price is not None and m["ma200"]) else None
    m["golden_cross"] = (m["ma50"] > m["ma200"]) if (m["ma50"] and m["ma200"]) else None

    # 52 semanas (precio sin ajustar por dividendos)
    m["dist_from_52w_high"] = None
    m["high_52w_calc"] = None
    m["low_52w_calc"] = None
    if len(closes) >= 30:
        window = closes[-252:] if len(closes) >= 252 else closes
        h52 = float(window.max())
        l52 = float(window.min())
        m["high_52w_calc"] = h52
        m["low_52w_calc"] = l52
        if h52 > 0 and last_price is not None:
            m["dist_from_52w_high"] = (last_price / h52 - 1.0) * 100.0
        if m.get("high_52") is None:
            m["high_52"] = h52
        if m.get("low_52") is None:
            m["low_52"] = l52
    m["avg_dollar_volume_20d"] = float((closes[-20:] * vols[-20:]).mean()) if len(closes) >= 20 else None

    # --- Historial desde IPO (barras trimestrales CNBC) ---
    m["ipo_date"] = ov.get("ipo_date")
    m["ipo_history_start"] = ipo[0][0] if ipo else None
    m["ipo_history_end"] = ipo[-1][0] if ipo else None
    m["ipo_quarters"] = len(ipo)
    m["cagr_since_ipo"] = None
    m["total_return_since_ipo"] = None
    m["multiple_since_ipo"] = None
    m["ath"] = None
    m["ath_date"] = None
    m["atl"] = None
    m["atl_date"] = None
    m["drawdown_from_ath"] = None
    m["max_drawdown_ipo"] = None
    m["positive_years_share"] = None
    m["positive_years"] = None
    m["total_years_counted"] = None
    m["best_year"] = None
    m["worst_year"] = None
    m["history_basis_label"] = None
    m["years_listed"] = None
    if ipo:
        ipo_dates = [r[0] for r in ipo]
        ipo_closes = np.array([float(r[4]) for r in ipo], dtype=float)
        ipo_highs = np.array([float(r[2]) for r in ipo], dtype=float)
        ipo_lows = np.array([float(r[3]) for r in ipo], dtype=float)
        first_close = float(ipo_closes[0])
        end_ref = float(price) if price is not None else float(ipo_closes[-1])

        # fecha de inicio: IPO si es posterior al inicio de la serie; si no, inicio de serie
        ipo_d = _date(m["ipo_date"] or "")
        first_d = _date(ipo_dates[0])
        if ipo_d and first_d and ipo_d > first_d:
            start_d = ipo_d
            m["history_basis_label"] = "desde la salida a bolsa"
        else:
            start_d = first_d
            if ipo_d and first_d and (first_d - ipo_d).days > 365:
                m["history_basis_label"] = f"serie disponible desde {ipo_dates[0][:4]}"
            else:
                m["history_basis_label"] = "desde la salida a bolsa"
        end_d = _date(dates[-1]) if dates else _date(ipo_dates[-1])
        if start_d and end_d:
            years = max((end_d - start_d).days / 365.25, 0.05)
            m["years_listed"] = round(years, 2)
            if first_close > 0:
                total = (end_ref / first_close - 1.0) * 100.0
                m["total_return_since_ipo"] = total
                m["multiple_since_ipo"] = end_ref / first_close
                if years >= 0.5:
                    m["cagr_since_ipo"] = _cagr(total, years)

        # Maximos y minimos historicos (intra-trimestre)
        i_ath = int(np.argmax(ipo_highs))
        i_atl = int(np.argmin(ipo_lows))
        m["ath"] = float(ipo_highs[i_ath])
        m["ath_date"] = ipo_dates[i_ath]
        m["atl"] = float(ipo_lows[i_atl])
        m["atl_date"] = ipo_dates[i_atl]
        if m["ath"] and m["ath"] > 0 and end_ref is not None:
            m["drawdown_from_ath"] = (end_ref / m["ath"] - 1.0) * 100.0

        # Maxima caida con cierres trimestrales + precio actual
        dd_series = np.append(ipo_closes, end_ref)
        mdd_ipo, _, _ = max_drawdown(dd_series)
        m["max_drawdown_ipo"] = mdd_ipo

        # Retornos anuales (calendario) con cierres trimestrales
        year_last: dict[str, float] = {}
        for r in ipo:
            year_last[r[0][:4]] = float(r[4])
        years_sorted = sorted(year_last)
        yr_returns: list[float] = []
        if len(years_sorted) >= 2:
            for i in range(1, len(years_sorted)):
                prev = year_last[years_sorted[i - 1]]
                cur = year_last[years_sorted[i]]
                if prev > 0:
                    yr_returns.append((cur / prev - 1.0) * 100.0)
        # primer ano: del primer cierre al cierre de fin de ese ano
        if len(years_sorted) >= 1:
            y0 = years_sorted[0]
            first_yr_close = year_last[y0]
            if first_close > 0 and first_yr_close != first_close:
                yr_returns.insert(0, (first_yr_close / first_close - 1.0) * 100.0)
        if yr_returns:
            pos = sum(1 for r in yr_returns if r > 0)
            m["positive_years_share"] = pos / len(yr_returns) * 100.0
            m["positive_years"] = pos
            m["total_years_counted"] = len(yr_returns)
            m["best_year"] = max(yr_returns)
            m["worst_year"] = min(yr_returns)

    # Anos cotizando si no hay historial IPO
    if m["years_listed"] is None and m["ipo_date"]:
        days = _days_between(m["ipo_date"], date.today().isoformat())
        if days is not None:
            m["years_listed"] = round(days / 365.25, 2)

    # --- Benchmark / fuerza relativa ---
    m["spy_ret_1y"] = _safe(benchmark.get("ret_1y"))
    m["spy_volatility_1y"] = _safe(benchmark.get("volatility_1y"))
    m["alpha_1y"] = None
    if m["price_ret_1y"] is not None and m["spy_ret_1y"] is not None:
        m["alpha_1y"] = m["price_ret_1y"] - m["spy_ret_1y"]

    # --- Fundamentales ---
    m["revenue_ttm"] = _safe(st.get("revenue_ttm"))
    m["revenue_growth"] = _safe(ov.get("revenue_growth"))
    if m["revenue_growth"] is None:
        fc = ov.get("financial_chart") or []
        if fc and fc[-1].get("revenue_growth") is not None:
            m["revenue_growth"] = _safe(fc[-1].get("revenue_growth"))
    m["net_income_ttm"] = _safe(st.get("net_income_ttm"))
    m["net_income_growth"] = _safe(ov.get("net_income_growth"))
    m["eps_ttm"] = _safe(ov.get("eps"))
    if m["eps_ttm"] is None:
        m["eps_ttm"] = _safe(st.get("eps"))
    m["eps_growth"] = _safe(ov.get("eps_growth"))
    m["gross_profit"] = _safe(st.get("gross_profit"))
    m["operating_income"] = _safe(st.get("operating_income"))
    m["ebitda"] = _safe(st.get("ebitda"))
    m["ocf"] = _safe(st.get("ocf"))
    m["fcf"] = _safe(st.get("fcf"))
    m["capex"] = _safe(st.get("capex"))
    m["cash"] = _safe(st.get("cash"))
    m["total_debt"] = _safe(st.get("total_debt"))
    m["net_cash"] = _safe(st.get("net_cash"))
    m["equity"] = _safe(st.get("equity"))
    m["shares_outstanding"] = _safe(st.get("shares_outstanding"))

    m["pe"] = _safe(st.get("pe")) or _safe(ov.get("pe_ratio"))
    m["forward_pe"] = _safe(st.get("forward_pe")) or _safe(ov.get("forward_pe"))
    m["ps"] = _safe(st.get("ps"))
    m["pb"] = _safe(st.get("pb"))
    m["peg"] = _safe(st.get("peg"))
    m["p_fcf"] = _safe(st.get("p_fcf"))
    m["ev_ebitda"] = _safe(st.get("ev_ebitda"))
    m["ev_sales"] = _safe(st.get("ev_sales"))
    m["ev_fcf"] = _safe(st.get("ev_fcf"))
    m["current_ratio"] = _safe(st.get("current_ratio"))
    m["quick_ratio"] = _safe(st.get("quick_ratio"))
    m["debt_equity"] = _safe(st.get("debt_equity"))
    m["debt_ebitda"] = _safe(st.get("debt_ebitda"))
    m["roe"] = _safe(st.get("roe"))
    m["roa"] = _safe(st.get("roa"))
    m["roic"] = _safe(st.get("roic"))
    m["gross_margin"] = _safe(st.get("gross_margin"))
    m["operating_margin"] = _safe(st.get("operating_margin"))
    m["profit_margin"] = _safe(st.get("profit_margin"))
    m["ebitda_margin"] = _safe(st.get("ebitda_margin"))
    m["ebit_margin"] = _safe(st.get("ebit_margin"))
    m["fcf_margin"] = _safe(st.get("fcf_margin"))
    m["beta"] = _safe(st.get("beta")) or _safe(ov.get("beta"))
    m["dividend_yield"] = _safe(st.get("dividend_yield"))
    m["payout_ratio"] = _safe(st.get("payout_ratio"))
    m["fcf_yield"] = _safe(st.get("fcf_yield"))
    m["earnings_yield"] = _safe(st.get("earnings_yield"))
    m["short_pct_float"] = _safe(st.get("short_pct_float"))
    m["short_pct_out"] = _safe(st.get("short_pct_out"))
    m["insider_owned_pct"] = _safe(st.get("insider_owned_pct"))
    m["institution_owned_pct"] = _safe(st.get("institution_owned_pct"))
    m["shares_change_yoy"] = _safe(st.get("shares_change_yoy"))
    m["altman_z"] = _safe(st.get("altman_z"))
    m["piotroski_f"] = _safe(st.get("piotroski_f"))
    m["avg_volume"] = _safe(st.get("avg_volume")) or m["avg_dollar_volume_20d"]

    # Analistas
    rating_raw = ov.get("analyst_rating") or st.get("analyst_consensus_text")
    m["analyst_rating"] = consensus_label_es(rating_raw)
    m["analyst_count"] = _safe(st.get("analyst_count"))
    m["target_price"] = _safe(st.get("price_target")) or _safe(ov.get("target_price"))
    m["target_upside"] = _safe(st.get("target_upside"))
    if m["target_upside"] is None:
        m["target_upside"] = _safe(ov.get("target_upside"))
    m["rev_growth_fcst_3y"] = _safe(st.get("rev_growth_fcst_3y"))
    m["eps_growth_fcst_3y"] = _safe(st.get("eps_growth_fcst_3y"))
    m["earnings_date"] = st.get("earnings_date") or ov.get("earnings_date")
    m["analyst_consensus"] = consensus_to_number(rating_raw)

    # CAGR 3 anos y anos rentables desde financial_chart (anual)
    fc = [x for x in (ov.get("financial_chart") or []) if x.get("year")]
    fc = sorted(fc, key=lambda x: str(x["year"]))
    m["rev_cagr_3y"] = None
    m["eps_cagr_3y"] = None
    m["profitable_years_share"] = None
    if fc:
        last = fc[-1]
        def _cagr_field(field: str):
            # buscar el ano 3 posiciones antes (o el mas cercano con datos)
            if len(fc) < 2:
                return None
            ref = None
            for cand in reversed(fc[:-1]):
                try:
                    if int(last["year"]) - int(cand["year"]) >= 3:
                        ref = cand
                        break
                except Exception:
                    continue
            if ref is None:
                return None
            a, b = _safe(last.get(field)), _safe(ref.get(field))
            if a is None or b is None or b <= 0 or a <= 0:
                return None
            yrs = int(last["year"]) - int(ref["year"])
            return ((a / b) ** (1.0 / yrs) - 1.0) * 100.0
        m["rev_cagr_3y"] = _cagr_field("revenue")
        m["eps_cagr_3y"] = _cagr_field("earnings")
        earn = [_safe(x.get("earnings")) for x in fc if _safe(x.get("earnings")) is not None]
        if earn:
            m["profitable_years_share"] = sum(1 for e in earn if e > 0) / len(earn) * 100.0

    # Caja neta sobre capitalizacion
    m["net_cash_to_mcap"] = None
    if m["net_cash"] is not None and m["market_cap"]:
        m["net_cash_to_mcap"] = m["net_cash"] / m["market_cap"] * 100.0

    return m


# ---------------------------------------------------------------------------
# Valores de factores para el scoring
# ---------------------------------------------------------------------------

def factor_values(m: dict) -> dict[str, float | None]:
    """Extrae el valor numerico de cada factor a partir de las metricas."""
    def b2f(v: Any) -> float | None:
        if v is None:
            return None
        return 100.0 if v else 0.0

    return {
        "rev_growth_ttm": m.get("revenue_growth"),
        "eps_growth_ttm": m.get("eps_growth") if (m.get("eps_ttm") or 0) > 0 else None,
        "rev_cagr_3y": m.get("rev_cagr_3y"),
        "eps_cagr_3y": m.get("eps_cagr_3y"),
        "eps_growth_fcst_3y": m.get("eps_growth_fcst_3y"),
        "gross_margin": m.get("gross_margin"),
        "operating_margin": m.get("operating_margin"),
        "fcf_margin": m.get("fcf_margin"),
        "roic": m.get("roic"),
        "debt_equity": m.get("debt_equity"),
        "net_cash_to_mcap": m.get("net_cash_to_mcap"),
        "current_ratio": m.get("current_ratio"),
        "profitable_years_share": m.get("profitable_years_share"),
        "peg": m.get("peg"),
        "forward_pe": m.get("forward_pe"),
        "ev_ebitda": m.get("ev_ebitda"),
        "p_fcf": m.get("p_fcf"),
        "ps": m.get("ps"),
        "cagr_since_ipo": m.get("cagr_since_ipo"),
        "max_drawdown_ipo": m.get("max_drawdown_ipo"),
        "positive_years_share": m.get("positive_years_share"),
        "drawdown_from_ath": m.get("drawdown_from_ath"),
        "ret_5y": m.get("ret_5y"),
        "ret_3y": m.get("ret_3y"),
        "ret_1y": m.get("ret_1y"),
        "alpha_1y": m.get("alpha_1y"),
        "above_ma200": b2f(m.get("above_ma200")),
        "above_ma50": b2f(m.get("above_ma50")),
        "golden_cross": b2f(m.get("golden_cross")),
        "dist_from_52w_high": m.get("dist_from_52w_high"),
        "analyst_consensus": m.get("analyst_consensus"),
        "target_upside": m.get("target_upside"),
        "ret_6m": m.get("ret_6m"),
        "ret_3m": m.get("ret_3m"),
        "ret_12m": m.get("ret_1y"),
        "momentum_12_1": m.get("momentum_12_1"),
        "rsi_zone": m.get("rsi"),
        "volatility_1y": m.get("volatility_1y"),
        "max_drawdown_5y": m.get("max_drawdown_5y"),
        "beta_balance": m.get("beta"),
        "short_pct_float": m.get("short_pct_float"),
    }
