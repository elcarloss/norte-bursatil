"""Universo de acciones: S&P 500 (Wikipedia) + tecnologicas de crecimiento y ADRs relevantes."""
from __future__ import annotations

import json
from typing import Any

import requests
from bs4 import BeautifulSoup

from . import config

SP500_URL = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"

# Sectores GICS de Wikipedia -> nomenclatura de StockAnalysis
_GICS_MAP = {
    "Information Technology": "Technology",
    "Communication Services": "Communication Services",
    "Health Care": "Healthcare",
    "Financials": "Financials",
    "Consumer Discretionary": "Consumer Discretionary",
    "Consumer Staples": "Consumer Staples",
    "Industrials": "Industrials",
    "Energy": "Energy",
    "Utilities": "Utilities",
    "Real Estate": "Real Estate",
    "Materials": "Materials",
}

# Tecnologicas de crecimiento, IPOs recientes y ADRs tech que no estan (o no siempre) en el S&P 500.
EXTRA_SYMBOLS = [
    "CRWD", "SNOW", "DDOG", "ZS", "NET", "MDB", "OKTA", "TEAM", "WDAY", "VEEV",
    "HUBS", "U", "PATH", "ARM", "RDDT", "IONQ", "RKLB", "ASTS", "SOFI", "ABNB",
    "LYFT", "SHOP", "XYZ", "AFRM", "TOST", "GTLB", "S", "ESTC", "MNDY", "CFLT",
    "TWLO", "DOCU", "ZM", "ROKU", "DKNG", "PINS", "SNAP", "SPOT", "BILL", "APP",
    "MSTR", "COIN", "HOOD", "PLTR", "SMCI", "DELL", "WDC", "STX", "TSM", "ASML",
    "MELI", "NU", "SE", "GRAB", "NBIS", "TEM", "HIMS", "RBLX", "TTD", "CVNA",
]


def _fetch_sp500() -> list[dict]:
    r = requests.get(
        SP500_URL,
        headers={"User-Agent": config.USER_AGENT},
        timeout=30,
    )
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "lxml")
    table = soup.find("table", class_="wikitable")
    if table is None:
        raise RuntimeError("No se encontro la tabla del S&P 500")
    rows = table.find_all("tr")[1:]
    out = []
    for row in rows:
        cells = [c.get_text(" ", strip=True) for c in row.find_all(["th", "td"])]
        if len(cells) < 4 or not cells[0]:
            continue
        symbol = cells[0].strip().upper()
        out.append({
            "symbol": symbol,
            "name": cells[1],
            "sector": _GICS_MAP.get(cells[2], cells[2]),
            "source": "sp500",
        })
    if len(out) < 400:
        raise RuntimeError(f"Lista S&P 500 incompleta: {len(out)}")
    return out


def build_universe(save: bool = True) -> list[dict]:
    """Construye la lista base (S&P 500 + extras) y la guarda en data/universe.json."""
    entries: dict[str, dict] = {}
    try:
        for item in _fetch_sp500():
            entries[item["symbol"]] = item
    except Exception:
        # sin red: conservar lo que ya exista
        if config.UNIVERSE_FILE.exists():
            return load_universe()
        raise
    for sym in EXTRA_SYMBOLS:
        sym = sym.upper()
        if sym not in entries:
            entries[sym] = {"symbol": sym, "name": sym, "sector": "Technology", "source": "extra"}
    universe = sorted(entries.values(), key=lambda x: x["symbol"])
    if save:
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        tmp = config.UNIVERSE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(universe, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(config.UNIVERSE_FILE)
    return universe


def load_universe() -> list[dict]:
    if not config.UNIVERSE_FILE.exists():
        return build_universe()
    try:
        data = json.loads(config.UNIVERSE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return build_universe()
    if not isinstance(data, list) or not data:
        return build_universe()
    return data
