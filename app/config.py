"""Configuracion central: rutas, universos, pesos de puntuacion y textos."""
from __future__ import annotations

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
CACHE_DIR = DATA_DIR / "cache"
UNIVERSE_FILE = DATA_DIR / "universe.json"
STATIC_DIR = BASE_DIR / "static"
BENCHMARK_FILE = CACHE_DIR / "_benchmark.json"

# TTL de cache (segundos)
TTL_OVERVIEW = 6 * 3600
TTL_STATS = 6 * 3600
TTL_HISTORY = 6 * 3600
TTL_IPO = 24 * 3600
TTL_BENCHMARK = 6 * 3600

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

# Sectores GICS que consideramos "foco tecnologico"
TECH_SECTORS = {"Technology", "Communication Services"}

SECTOR_ES = {
    "Technology": "Tecnología",
    "Communication Services": "Comunicaciones",
    "Healthcare": "Salud",
    "Health Care": "Salud",
    "Financials": "Financiero",
    "Financial Services": "Financiero",
    "Consumer Cyclical": "Consumo cíclico",
    "Consumer Discretionary": "Consumo discrecional",
    "Consumer Defensive": "Consumo básico",
    "Consumer Staples": "Consumo básico",
    "Industrials": "Industrial",
    "Energy": "Energía",
    "Utilities": "Servicios públicos",
    "Real Estate": "Inmobiliario",
    "Basic Materials": "Materiales",
    "Materials": "Materiales",
    "Other": "Otros",
}

# ---------------------------------------------------------------------------
# Pesos del modelo. Cada bloque: (clave_categoria, nombre, peso, [(factor, peso_rel)])
# Los pesos relativos de cada categoria suman 1.0.
# ---------------------------------------------------------------------------

LONG_CATEGORIES = [
    ("crecimiento", "Crecimiento", 0.25, [
        ("rev_growth_ttm", 0.20),
        ("eps_growth_ttm", 0.15),
        ("rev_cagr_3y", 0.20),
        ("eps_cagr_3y", 0.15),
        ("eps_growth_fcst_3y", 0.30),
    ]),
    ("calidad", "Calidad y rentabilidad", 0.20, [
        ("gross_margin", 0.25),
        ("operating_margin", 0.25),
        ("fcf_margin", 0.25),
        ("roic", 0.25),
    ]),
    ("solidez", "Solidez financiera", 0.10, [
        ("debt_equity", 0.30),
        ("net_cash_to_mcap", 0.25),
        ("current_ratio", 0.15),
        ("profitable_years_share", 0.30),
    ]),
    ("valoracion", "Valoración", 0.15, [
        ("peg", 0.25),
        ("forward_pe", 0.25),
        ("ev_ebitda", 0.15),
        ("p_fcf", 0.20),
        ("ps", 0.15),
    ]),
    ("historia", "Retorno y consistencia desde IPO", 0.15, [
        ("cagr_since_ipo", 0.35),
        ("max_drawdown_ipo", 0.25),
        ("positive_years_share", 0.20),
        ("drawdown_from_ath", 0.20),
    ]),
    ("tendencia", "Tendencia y fuerza relativa", 0.10, [
        ("ret_5y", 0.25),
        ("ret_3y", 0.20),
        ("alpha_1y", 0.25),
        ("above_ma200", 0.15),
        ("dist_from_52w_high", 0.15),
    ]),
    ("analistas", "Sentimiento de analistas", 0.05, [
        ("analyst_consensus", 0.55),
        ("target_upside", 0.45),
    ]),
]

MEDIUM_CATEGORIES = [
    ("momentum", "Momentum", 0.30, [
        ("ret_6m", 0.30),
        ("ret_3m", 0.25),
        ("ret_12m", 0.20),
        ("momentum_12_1", 0.15),
        ("rsi_zone", 0.10),
    ]),
    ("tendencia", "Tendencia y fuerza relativa", 0.20, [
        ("above_ma50", 0.20),
        ("golden_cross", 0.20),
        ("above_ma200", 0.15),
        ("alpha_1y", 0.25),
        ("dist_from_52w_high", 0.20),
    ]),
    ("catalizadores", "Catalizadores y crecimiento", 0.20, [
        ("rev_growth_ttm", 0.30),
        ("eps_growth_ttm", 0.25),
        ("eps_growth_fcst_3y", 0.25),
        ("target_upside", 0.20),
    ]),
    ("valoracion", "Valoración relativa", 0.10, [
        ("forward_pe", 0.30),
        ("peg", 0.30),
        ("ev_ebitda", 0.20),
        ("p_fcf", 0.20),
    ]),
    ("riesgo", "Riesgo", 0.10, [
        ("volatility_1y", 0.35),
        ("max_drawdown_5y", 0.25),
        ("beta_balance", 0.20),
        ("short_pct_float", 0.20),
    ]),
    ("calidad", "Calidad", 0.10, [
        ("operating_margin", 0.35),
        ("fcf_margin", 0.35),
        ("roic", 0.30),
    ]),
]

# Factores donde un valor mas bajo es mejor
LOWER_IS_BETTER = {
    "forward_pe", "ev_ebitda", "p_fcf", "ps", "peg",
    "debt_equity", "max_drawdown_ipo", "max_drawdown_5y", "volatility_1y",
    "short_pct_float", "drawdown_from_ath", "dist_from_52w_high",
}

# Factores que se calculan con logaritmo antes de rankear (colas muy largas)
LOG_FACTORS = {
    "rev_growth_ttm", "eps_growth_ttm", "rev_cagr_3y", "eps_cagr_3y",
    "eps_growth_fcst_3y", "ret_6m", "ret_3m", "ret_12m", "ret_5y", "ret_3y",
    "ret_1y", "alpha_1y", "cagr_since_ipo", "momentum_12_1",
}

FACTOR_LABELS = {
    "rev_growth_ttm": "Crecimiento de ingresos (TTM, interanual)",
    "eps_growth_ttm": "Crecimiento del beneficio por acción (TTM)",
    "rev_cagr_3y": "CAGR de ingresos a 3 años",
    "eps_cagr_3y": "CAGR del BPA a 3 años",
    "eps_growth_fcst_3y": "Crecimiento esperado del BPA a 3 años",
    "gross_margin": "Margen bruto",
    "operating_margin": "Margen operativo",
    "fcf_margin": "Margen de flujo de caja libre",
    "roic": "Retorno sobre capital invertido (ROIC)",
    "debt_equity": "Deuda / Patrimonio",
    "net_cash_to_mcap": "Caja neta sobre capitalización",
    "current_ratio": "Razón corriente",
    "profitable_years_share": "Años con beneficio positivo (últimos 5 años)",
    "peg": "PEG",
    "forward_pe": "P/E proyectado",
    "ev_ebitda": "EV / EBITDA",
    "p_fcf": "Precio / FCF",
    "ps": "Precio / Ventas",
    "cagr_since_ipo": "CAGR desde la salida a bolsa",
    "max_drawdown_ipo": "Máxima caída desde la salida a bolsa",
    "positive_years_share": "Años con retorno positivo",
    "drawdown_from_ath": "Distancia al máximo histórico",
    "ret_5y": "Retorno a 5 años (total)",
    "ret_3y": "Retorno a 3 años (total)",
    "ret_1y": "Retorno a 12 meses (total)",
    "alpha_1y": "Retorno relativo a 12 meses vs S&P 500",
    "above_ma200": "Precio sobre media móvil de 200 sesiones",
    "above_ma50": "Precio sobre media móvil de 50 sesiones",
    "golden_cross": "Cruce dorado (media 50 > media 200)",
    "dist_from_52w_high": "Distancia al máximo de 52 semanas",
    "analyst_consensus": "Consenso de analistas",
    "target_upside": "Potencial a precio objetivo",
    "ret_6m": "Retorno a 6 meses",
    "ret_3m": "Retorno a 3 meses",
    "ret_12m": "Retorno a 12 meses",
    "momentum_12_1": "Momentum 12-1",
    "rsi_zone": "RSI (14) en zona saludable",
    "volatility_1y": "Volatilidad anualizada (12 meses)",
    "max_drawdown_5y": "Máxima caída en 5 años",
    "beta_balance": "Beta (riesgo de mercado)",
    "short_pct_float": "Interés en corto (% del float)",
}

# Unidades para mostrar en el detalle
FACTOR_FORMAT = {
    "rev_growth_ttm": "pct", "eps_growth_ttm": "pct", "rev_cagr_3y": "pct",
    "eps_cagr_3y": "pct", "eps_growth_fcst_3y": "pct", "gross_margin": "pct",
    "operating_margin": "pct", "fcf_margin": "pct", "roic": "pct",
    "debt_equity": "ratio", "net_cash_to_mcap": "pct", "current_ratio": "ratio",
    "profitable_years_share": "pct", "peg": "ratio", "forward_pe": "ratio",
    "ev_ebitda": "ratio", "p_fcf": "ratio", "ps": "ratio",
    "cagr_since_ipo": "pct", "max_drawdown_ipo": "negpct",
    "positive_years_share": "pct", "drawdown_from_ath": "negpct",
    "ret_5y": "pct", "ret_3y": "pct", "ret_1y": "pct", "alpha_1y": "pct",
    "above_ma200": "bool", "above_ma50": "bool", "golden_cross": "bool",
    "dist_from_52w_high": "negpct", "analyst_consensus": "score5",
    "target_upside": "pct", "ret_6m": "pct", "ret_3m": "pct",
    "ret_12m": "pct", "momentum_12_1": "pct", "rsi_zone": "ratio",
    "volatility_1y": "pct", "max_drawdown_5y": "negpct",
    "beta_balance": "ratio", "short_pct_float": "pct",
}
