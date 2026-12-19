"""Proveedor de datos: StockAnalysis (fundamentales, ratios e historial 5A) y CNBC (historial desde IPO)."""
from __future__ import annotations

import json
import random
import re
import threading
import time
from datetime import datetime, timezone
from typing import Any

import requests
from bs4 import BeautifulSoup

from . import config


class ProviderError(RuntimeError):
    """Error al obtener o interpretar datos de un proveedor."""


_TL = threading.local()


def _session() -> requests.Session:
    s = getattr(_TL, "session", None)
    if s is None:
        s = requests.Session()
        s.headers.update({
            "User-Agent": config.USER_AGENT,
            "Accept": "application/json, text/html, application/xhtml+xml, */*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        })
        _TL.session = s
    return s


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def http_get(url: str, params: dict | None = None, timeout: int = 25, retries: int = 3) -> requests.Response:
    last = "sin respuesta"
    for attempt in range(retries + 1):
        try:
            r = _session().get(url, params=params, timeout=timeout)
            if r.status_code == 200:
                return r
            last = f"HTTP {r.status_code}"
            if r.status_code in (400, 404, 410):
                break
        except requests.RequestException as exc:  # red, timeouts
            last = type(exc).__name__
        time.sleep(1.0 * (2 ** attempt) + random.random() * 0.5)
    raise ProviderError(f"{url} -> {last}")


# ---------------------------------------------------------------------------
# Utilidades de parseo
# ---------------------------------------------------------------------------

_NUM_RE = re.compile(r"^[+-]?[0-9]*\.?[0-9]+$")


def parse_number(raw: Any) -> float | None:
    """Convierte '4.91T', '-1.90%', '$8.98', 'n/a' -> float o None."""
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    s = str(raw).strip()
    if not s or s.lower() in {"n/a", "-", "—", "nan", "none", "upgrade"}:
        return None
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()").replace(",", "").replace("$", "").replace("%", "").replace("\u2212", "-").strip()
    mult = 1.0
    if s and s[-1] in "KkMmBbTt":
        mult = {"K": 1e3, "M": 1e6, "B": 1e9, "T": 1e12}[s[-1].upper()]
        s = s[:-1]
    if not _NUM_RE.match(s):
        return None
    v = float(s) * mult
    return -v if neg else v


def _raw(v: Any) -> Any:
    """Extrae .raw de los campos de Yahoo (por si llegan como dict)."""
    if isinstance(v, dict):
        return v.get("raw")
    return v


def _resolve_nodes(payload: dict) -> list:
    """Resuelve el formato devalue de SvelteKit (__data.json)."""
    out = []
    for node in payload.get("nodes", []) or []:
        if not isinstance(node, dict) or node.get("type") != "data":
            continue
        arr = node.get("data") or []
        memo: dict[int, Any] = {}

        def res(idx: Any, depth: int = 0) -> Any:
            if not isinstance(idx, int) or idx < 0 or idx >= len(arr):
                return idx
            if idx in memo:
                return memo[idx]
            if depth > 60:
                return None
            v = arr[idx]
            if isinstance(v, dict):
                d: dict = {}
                memo[idx] = d
                for k, x in v.items():
                    d[k] = res(x, depth + 1)
                return d
            if isinstance(v, list):
                lst: list = []
                memo[idx] = lst
                for x in v:
                    lst.append(res(x, depth + 1))
                return lst
            memo[idx] = v
            return v

        out.append(res(0))
    return out


def parse_target(text: Any) -> tuple[float | None, float | None]:
    """'350.33 (+3.75%)' -> (350.33, 3.75)."""
    if not isinstance(text, str):
        return None, None
    m = re.search(r"([0-9][0-9,\.]*)\s*\(([+-]?[0-9\.]+)%\)", text)
    if not m:
        val = parse_number(text)
        return val, None
    return parse_number(m.group(1)), parse_number(m.group(2))


# ---------------------------------------------------------------------------
# StockAnalysis: overview (/__data.json)
# ---------------------------------------------------------------------------

def parse_overview(payload: dict) -> dict:
    nodes = _resolve_nodes(payload)
    info = None
    data = None
    for n in nodes:
        if not isinstance(n, dict):
            continue
        inf = n.get("info")
        if info is None and isinstance(inf, dict) and "ticker" in inf:
            info = inf
        if data is None and "financialChart" in n and "revenueGrowth" in n:
            data = n
    if info is None or data is None:
        raise ProviderError("overview: payload inesperado")
    quote = info.get("quote") or {}
    table = {}
    for item in data.get("infoTable") or []:
        if isinstance(item, dict) and item.get("t"):
            table[item["t"]] = item.get("v")
    target_price, target_upside = parse_target(data.get("target"))
    chart = []
    for row in data.get("financialChart") or []:
        if isinstance(row, dict):
            chart.append({
                "year": row.get("year"),
                "revenue": row.get("revenue"),
                "earnings": row.get("earnings"),
                "revenue_growth": row.get("revenueGrowth"),
                "earnings_growth": row.get("earningsGrowth"),
            })
    return {
        "symbol": info.get("ticker") or info.get("symbol"),
        "name": info.get("name") or info.get("nameFull"),
        "name_full": info.get("nameFull") or info.get("name"),
        "exchange": info.get("exchange") or table.get("Stock Exchange"),
        "ipo_date": info.get("ipoDate"),
        "cik": info.get("cik"),
        "sector": table.get("Sector"),
        "industry": table.get("Industry"),
        "employees": parse_number(table.get("Employees")),
        "website": table.get("Website"),
        "market_cap": info.get("marketCap"),
        "price": quote.get("p"),
        "prev_close": quote.get("cl"),
        "change_pct": quote.get("cp"),
        "change_abs": quote.get("c"),
        "day_high": quote.get("h"),
        "day_low": quote.get("l"),
        "volume": quote.get("v"),
        "high_52": quote.get("h52"),
        "low_52": quote.get("l52"),
        "market_state": quote.get("ms"),
        "quote_time": quote.get("u"),
        "quote_date": quote.get("td"),
        "revenue_growth": data.get("revenueGrowth"),
        "net_income_growth": data.get("netIncomeGrowth"),
        "eps": data.get("eps"),
        "eps_growth": data.get("epsGrowth"),
        "pe_ratio": data.get("peRatio"),
        "forward_pe": data.get("forwardPE"),
        "beta": data.get("beta"),
        "dividend": data.get("dividend"),
        "analyst_rating": data.get("analysts"),
        "target_price": target_price,
        "target_upside": target_upside,
        "description": data.get("description"),
        "financial_chart": chart,
        "changes": data.get("changes") or {},
        "source": data.get("source"),
    }


def fetch_overview(symbol: str) -> dict:
    r = http_get(f"https://stockanalysis.com/stocks/{symbol.lower()}/__data.json", timeout=25)
    try:
        payload = r.json()
    except ValueError as exc:
        raise ProviderError(f"overview {symbol}: JSON invalido") from exc
    return parse_overview(payload)


# ---------------------------------------------------------------------------
# StockAnalysis: statistics (HTML -> etiqueta/valor)
# ---------------------------------------------------------------------------

# etiqueta ingles de la pagina -> clave canonica
STAT_LABELS = {
    "Market Cap": "market_cap",
    "Enterprise Value": "enterprise_value",
    "Shares Outstanding": "shares_outstanding",
    "Shares Change (YoY)": "shares_change_yoy",
    "Shares Change (QoQ)": "shares_change_qoq",
    "Owned by Insiders (%)": "insider_owned_pct",
    "Owned by Institutions (%)": "institution_owned_pct",
    "Float": "float_shares",
    "PE Ratio": "pe",
    "Forward PE": "forward_pe",
    "PS Ratio": "ps",
    "Forward PS": "forward_ps",
    "PB Ratio": "pb",
    "P/TBV Ratio": "p_tbv",
    "P/FCF Ratio": "p_fcf",
    "P/OCF Ratio": "p_ocf",
    "PEG Ratio": "peg",
    "EV / Earnings": "ev_earnings",
    "EV / Sales": "ev_sales",
    "EV / EBITDA": "ev_ebitda",
    "EV / EBIT": "ev_ebit",
    "EV / FCF": "ev_fcf",
    "Current Ratio": "current_ratio",
    "Quick Ratio": "quick_ratio",
    "Debt / Equity": "debt_equity",
    "Debt / EBITDA": "debt_ebitda",
    "Debt / FCF": "debt_fcf",
    "Interest Coverage": "interest_coverage",
    "Return on Equity (ROE)": "roe",
    "Return on Assets (ROA)": "roa",
    "Return on Invested Capital (ROIC)": "roic",
    "Return on Capital Employed (ROCE)": "roce",
    "WACC": "wacc",
    "Revenue Per Employee": "revenue_per_employee",
    "Profits Per Employee": "profits_per_employee",
    "Employee Count": "employee_count",
    "Asset Turnover": "asset_turnover",
    "Inventory Turnover": "inventory_turnover",
    "Beta (5Y)": "beta",
    "52-Week Price Change": "change_52w",
    "50-Day Moving Average": "ma50",
    "200-Day Moving Average": "ma200",
    "Relative Strength Index (RSI)": "rsi",
    "Average Volume (20 Days)": "avg_volume",
    "Short Interest": "short_interest",
    "Short % of Shares Out": "short_pct_out",
    "Short % of Float": "short_pct_float",
    "Short Ratio (days to cover)": "short_ratio",
    "Revenue": "revenue_ttm",
    "Gross Profit": "gross_profit",
    "Operating Income": "operating_income",
    "Pretax Income": "pretax_income",
    "Net Income": "net_income_ttm",
    "EBITDA": "ebitda",
    "EBIT": "ebit",
    "Earnings Per Share (EPS)": "eps",
    "Cash & Marketable Securities": "cash",
    "Total Debt": "total_debt",
    "Net Cash": "net_cash",
    "Net Cash Per Share": "net_cash_per_share",
    "Equity (Book Value)": "equity",
    "Book Value Per Share": "book_value_per_share",
    "Working Capital": "working_capital",
    "Operating Cash Flow": "ocf",
    "Capital Expenditures": "capex",
    "Depreciation & Amortization": "da",
    "Net Borrowing": "net_borrowing",
    "Free Cash Flow": "fcf",
    "FCF Per Share": "fcf_per_share",
    "Gross Margin": "gross_margin",
    "Operating Margin": "operating_margin",
    "Pretax Margin": "pretax_margin",
    "Profit Margin": "profit_margin",
    "EBITDA Margin": "ebitda_margin",
    "EBIT Margin": "ebit_margin",
    "FCF Margin": "fcf_margin",
    "Dividend Per Share": "dividend_per_share",
    "Dividend Yield": "dividend_yield",
    "Dividend Growth (YoY)": "dividend_growth",
    "Years of Dividend Growth": "dividend_growth_years",
    "Payout Ratio": "payout_ratio",
    "FCF Payout Ratio": "fcf_payout_ratio",
    "Buyback Yield": "buyback_yield",
    "Shareholder Yield": "shareholder_yield",
    "Earnings Yield": "earnings_yield",
    "FCF Yield": "fcf_yield",
    "Price Target": "price_target",
    "Price Target Difference": "target_upside",
    "Analyst Count": "analyst_count",
    "Revenue Growth Forecast (3Y)": "rev_growth_fcst_3y",
    "EPS Growth Forecast (3Y)": "eps_growth_fcst_3y",
    "Altman Z-Score": "altman_z",
    "Piotroski F-Score": "piotroski_f",
}

# campos que deben quedarse como texto (no numericos)
TEXT_STATS = {"analyst_consensus"}


def parse_statistics_html(html: str) -> dict:
    soup = BeautifulSoup(html, "lxml")
    raw: dict[str, str] = {}
    for table in soup.find_all("table"):
        for row in table.find_all("tr"):
            cells = row.find_all(["td", "th"])
            if len(cells) != 2:
                continue
            label = cells[0].get_text(" ", strip=True)
            value = cells[1].get_text(" ", strip=True)
            if label and label not in raw:
                raw[label] = value
    out: dict[str, Any] = {}
    for label, key in STAT_LABELS.items():
        if label in raw:
            out[key] = parse_number(raw[label])
    if "Analyst Consensus" in raw:
        out["analyst_consensus_text"] = raw["Analyst Consensus"]
    if "Earnings Date" in raw:
        out["earnings_date"] = raw["Earnings Date"]
    out["_raw_stats"] = {k: raw[k] for k in STAT_LABELS if k in raw}
    return out


def fetch_statistics(symbol: str) -> dict:
    r = http_get(f"https://stockanalysis.com/stocks/{symbol.lower()}/statistics/", timeout=25)
    return parse_statistics_html(r.text)


# ---------------------------------------------------------------------------
# Historial de precios
# ---------------------------------------------------------------------------

def fetch_history_5y(symbol: str) -> list:
    """Historial diario de 5 anos. Filas: [fecha, open, high, low, close, adj_close, volume]."""
    url = f"https://stockanalysis.com/api/symbol/s/{symbol.lower()}/history"
    r = http_get(url, params={"range": "5Y"}, timeout=35)
    try:
        payload = r.json()
    except ValueError as exc:
        raise ProviderError(f"history {symbol}: JSON invalido") from exc
    data = payload.get("data")
    rows = data.get("data") if isinstance(data, dict) else data
    if not rows:
        raise ProviderError(f"history {symbol}: sin datos")
    rows = sorted(rows, key=lambda x: x.get("t", ""))
    out = []
    for row in rows:
        c = row.get("c")
        if c is None or not row.get("t"):
            continue
        a = row.get("a")
        out.append([
            row["t"], row.get("o"), row.get("h"), row.get("l"),
            c, a if a is not None else c, row.get("v"),
        ])
    if not out:
        raise ProviderError(f"history {symbol}: filas vacias")
    # eliminar fechas duplicadas conservando la ultima
    dedup = {}
    for row in out:
        dedup[row[0]] = row
    return [dedup[k] for k in sorted(dedup)]


def _fnum(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f


def fetch_ipo_history(symbol: str) -> list:
    """Barras trimestrales desde el primer trimestre cotizado (CNBC). Ajustadas por splits."""
    url = "https://ts-api.cnbc.com/harmony/app/charts/ALL.json"
    r = http_get(url, params={"symbol": symbol.upper()}, timeout=25, retries=2)
    try:
        payload = r.json()
    except ValueError as exc:
        raise ProviderError(f"ipo history {symbol}: JSON invalido") from exc
    bars = (payload.get("barData") or {}).get("priceBars") or []
    if not bars:
        raise ProviderError(f"ipo history {symbol}: sin barras")
    rows = []
    for b in bars:
        t = str(b.get("tradeTime") or "")
        if len(t) < 8:
            continue
        date = f"{t[:4]}-{t[4:6]}-{t[6:8]}"
        o, h, l, c = _fnum(b.get("open")), _fnum(b.get("high")), _fnum(b.get("low")), _fnum(b.get("close"))
        if c is None or c <= 0 or h is None or l is None:
            continue
        rows.append([date, o if (o and o > 0) else None, h, l, c, _fnum(b.get("volume"))])
    if not rows:
        raise ProviderError(f"ipo history {symbol}: barras invalidas")
    dedup = {}
    for row in rows:
        dedup[row[0]] = row
    return [dedup[k] for k in sorted(dedup)]


def fetch_benchmark() -> dict:
    """Retornos y volatilidad del S&P 500 (SPY) usando CNBC."""
    result: dict[str, Any] = {"symbol": "SPY", "as_of": now_iso()}
    try:
        r = http_get("https://ts-api.cnbc.com/harmony/app/charts/1Y.json", params={"symbol": "SPY"}, timeout=25, retries=2)
        bars = (r.json().get("barData") or {}).get("priceBars") or []
        daily = []
        for b in bars:
            c = _fnum(b.get("close"))
            t = str(b.get("tradeTime") or "")
            if c and c > 0 and len(t) >= 8:
                daily.append((f"{t[:4]}-{t[4:6]}-{t[6:8]}", c))
        daily.sort()
        if len(daily) > 300:
            # 1Y.json devuelve ~2 anos de datos diarios
            from datetime import date as _date
            last_d = daily[-1][0]
            cutoff = f"{int(last_d[:4]) - 1}{last_d[4:]}"
            window = [x for x in daily if x[0] <= cutoff]
            base = window[-1][1] if window else daily[0][1]
            result["ret_1y"] = (daily[-1][1] / base - 1.0) * 100.0
            last250 = [x[1] for x in daily[-253:]]
            rets = [last250[i] / last250[i - 1] - 1.0 for i in range(1, len(last250)) if last250[i - 1] > 0]
            if len(rets) > 30:
                mean = sum(rets) / len(rets)
                var = sum((x - mean) ** 2 for x in rets) / (len(rets) - 1)
                result["volatility_1y"] = (var ** 0.5) * (252 ** 0.5) * 100.0
        result["price"] = daily[-1][1] if daily else None
    except Exception:
        pass
    try:
        r = http_get("https://ts-api.cnbc.com/harmony/app/charts/5Y.json", params={"symbol": "SPY"}, timeout=25, retries=2)
        bars = (r.json().get("barData") or {}).get("priceBars") or []
        weekly = []
        for b in bars:
            c = _fnum(b.get("close"))
            t = str(b.get("tradeTime") or "")
            if c and c > 0 and len(t) >= 8:
                weekly.append((f"{t[:4]}-{t[4:6]}-{t[6:8]}", c))
        weekly.sort()
        if len(weekly) > 60:
            last_date = weekly[-1][0]
            last_close = weekly[-1][1]

            def _back(years: float) -> float | None:
                from datetime import date as _date, timedelta as _td
                target = _date(int(last_date[:4]), int(last_date[5:7]), int(last_date[8:10])) - _td(days=int(365.25 * years))
                target_s = target.isoformat()
                eligible = [x for x in weekly if x[0] <= target_s]
                return eligible[-1][1] if eligible else None

            for label, yrs in (("ret_3y", 3), ("ret_5y", 5)):
                base = _back(yrs)
                if base:
                    result[label] = (last_close / base - 1.0) * 100.0
    except Exception:
        pass
    return result
