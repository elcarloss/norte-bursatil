"""Narrativa automatica del inversionista experto a partir de las metricas y puntuaciones."""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from . import config
from .scoring import ScoringEngine

HORIZON_META = {
    "long": {
        "key": "long",
        "title": "Largo plazo",
        "subtitle": "3 a 5 años",
        "focus": "Crecimiento del negocio, calidad, valoración y consistencia desde la salida a bolsa.",
    },
    "medium": {
        "key": "medium",
        "title": "Mediano plazo",
        "subtitle": "6 a 18 meses",
        "focus": "Momentum, tendencia, catalizadores de resultados, valoración relativa y riesgo.",
    },
}

DISCLAIMER = (
    "Este análisis es educativo y cuantitativo, elaborado con datos públicos de mercado; "
    "no constituye asesoría financiera personalizada ni una recomendación de compra o venta. "
    "Rentabilidades pasadas no garantizan resultados futuros y una acción individual puede perder "
    "valor. Invierte solo lo que puedas permitirte mantener en riesgo y, si lo necesitas, consulta "
    "a un asesor registrado."
)


# ---------------------------------------------------------------------------
# Formateadores
# ---------------------------------------------------------------------------

def _n(v: Any) -> float | None:
    try:
        if v is None:
            return None
        f = float(v)
        return f if f == f else None
    except (TypeError, ValueError):
        return None


def usd(v: Any) -> str:
    x = _n(v)
    if x is None:
        return "n/d"
    sign = "-" if x < 0 else ""
    a = abs(x)
    if a >= 1e12:
        return f"{sign}$" + f"{a / 1e12:,.2f} billones"
    if a >= 1e8:
        return f"{sign}$" + f"{a / 1e6:,.0f} millones"
    if a >= 1e6:
        return f"{sign}$" + f"{a / 1e6:,.1f} millones"
    if a >= 1000:
        return f"{sign}$" + f"{a:,.0f}"
    if a >= 1:
        return f"{sign}$" + f"{a:,.2f}"
    return f"{sign}$" + f"{a:,.4f}"


def pct(v: Any, sign: bool = True) -> str:
    x = _n(v)
    if x is None:
        return "n/d"
    return (f"{x:+.1f}%" if sign else f"{x:,.1f}%")


def money(v: Any) -> str:
    x = _n(v)
    return "n/d" if x is None else "$" + f"{x:,.2f}"


def num(v: Any, dec: int = 2) -> str:
    x = _n(v)
    return "n/d" if x is None else f"{x:,.{dec}f}"


def x_mult(v: Any) -> str:
    x = _n(v)
    if x is None:
        return "n/d"
    if x >= 100:
        return f"{x:,.0f}x"
    if x >= 10:
        return f"{x:,.1f}x"
    return f"{x:,.2f}x"


def _cap(v: Any) -> str:
    x = _n(v)
    if x is None:
        return "n/d"
    if x >= 1e12:
        return "$" + f"{x / 1e12:,.2f} billones"
    if x >= 1e9:
        return "$" + f"{x / 1e9:,.0f} mil millones"
    return "$" + f"{x / 1e6:,.0f} millones"


def _year(date_str: Any) -> str:
    return str(date_str)[:4] if date_str else "n/d"


def quarter_label(date_str: Any) -> str:
    s = str(date_str or "")
    if len(s) >= 7 and s[4] == "-" and s[5:7].isdigit():
        q = (int(s[5:7]) - 1) // 3 + 1
        return f"T{q} {s[:4]}"
    return s or "n/d"


# ---------------------------------------------------------------------------
# Accesos a la puntuacion
# ---------------------------------------------------------------------------

def _cat(score_rec: dict, key: str) -> dict | None:
    for c in score_rec["categories"]:
        if c["key"] == key:
            return c
    return None


def _fac(cat: dict | None, key: str) -> dict | None:
    if not cat:
        return None
    for f in cat["factors"]:
        if f["key"] == key:
            return f
    return None


# ---------------------------------------------------------------------------
# Textos por categoria
# ---------------------------------------------------------------------------

def _describe_category(cat: dict, m: dict, horizon: str) -> str:
    """Genera una frase rica en datos para una categoria."""
    key = cat["key"]
    parts: list[str] = []

    if key == "crecimiento":
        rg, eg = m.get("revenue_growth"), m.get("eps_growth")
        rc3, ec3, fc3 = m.get("rev_cagr_3y"), m.get("eps_cagr_3y"), m.get("eps_growth_fcst_3y")
        s = []
        if m.get("revenue_ttm") is not None:
            s.append(f"ingresos TTM de {usd(m['revenue_ttm'])}" + (f" ({pct(rg)} interanual)" if rg is not None else ""))
        if m.get("eps_ttm") is not None and m["eps_ttm"] > 0:
            s.append(f"BPA de {money(m['eps_ttm'])}" + (f" ({pct(eg)})" if eg is not None else ""))
        if s:
            parts.append("Factura " + " y ".join(s) + ".")
        extra = []
        if rc3 is not None:
            extra.append(f"los ingresos crecen {pct(rc3, sign=False)} anual compuesto a 3 años")
        if ec3 is not None:
            extra.append(f"el BPA lo hace al {pct(ec3, sign=False)}")
        if fc3 is not None:
            extra.append(f"el consenso espera {pct(fc3, sign=False)} anual de BPA a 3 años")
        if extra:
            parts.append("Más allá del último trimestre, " + "; ".join(extra) + ".")
        return " ".join(parts)

    if key == "calidad":
        s = []
        if m.get("gross_margin") is not None:
            s.append(f"margen bruto de {pct(m['gross_margin'], sign=False)}")
        if m.get("operating_margin") is not None:
            s.append(f"margen operativo de {pct(m['operating_margin'], sign=False)}")
        if m.get("fcf_margin") is not None:
            s.append(f"margen de flujo de caja libre de {pct(m['fcf_margin'], sign=False)}")
        if m.get("roic") is not None:
            s.append(f"ROIC de {pct(m['roic'], sign=False)}")
        txt = "Rentabilidad de primer nivel: " + ", ".join(s) + "." if s else ""
        if m.get("fcf") is not None:
            txt += f" En los últimos doce meses generó {usd(m['fcf'])} de flujo de caja libre."
        return txt.strip()

    if key == "solidez":
        s = []
        if m.get("net_cash") is not None:
            if m["net_cash"] >= 0:
                s.append(f"caja neta de {usd(m['net_cash'])}" + (f" ({pct(m['net_cash_to_mcap'], sign=False)} de la capitalización)" if m.get("net_cash_to_mcap") is not None else ""))
            else:
                s.append(f"deuda neta de {usd(abs(m['net_cash']))}")
        if m.get("debt_equity") is not None:
            s.append(f"Deuda/Patrimonio de {num(m['debt_equity'])}")
        if m.get("current_ratio") is not None:
            s.append(f"razón corriente de {num(m['current_ratio'])}")
        if m.get("profitable_years_share") is not None:
            s.append(f"beneficio positivo en el {pct(m['profitable_years_share'], sign=False)} de los últimos años reportados")
        return ("Balance sólido: " + ", ".join(s) + ".") if s else ""

    if key in ("valoracion", "catalizadores"):
        s = []
        if m.get("forward_pe") is not None:
            s.append(f"P/E proyectado de {num(m['forward_pe'])}x")
        if m.get("pe") is not None:
            s.append(f"P/E actual de {num(m['pe'])}x")
        if m.get("peg") is not None:
            s.append(f"PEG de {num(m['peg'])}")
        if m.get("ev_ebitda") is not None:
            s.append(f"EV/EBITDA de {num(m['ev_ebitda'])}x")
        if m.get("p_fcf") is not None:
            s.append(f"precio/FCF de {num(m['p_fcf'])}x")
        if m.get("fcf_yield") is not None:
            s.append(f"rendimiento de FCF de {pct(m['fcf_yield'], sign=False)}")
        val = ", ".join(s) if s else "múltiplos no disponibles"
        if key == "valoracion":
            score = cat["score"]
            if score >= 75:
                tone = "de las valoraciones más atractivas del universo en relación con su crecimiento"
            elif score >= 55:
                tone = "una valoración razonable frente a su crecimiento"
            elif score >= 40:
                tone = "múltiplos algo exigentes que obligan a que el crecimiento se cumpla"
            else:
                tone = "una valoración exigente: el mercado ya descuenta mucho crecimiento"
            return f"En valoración presenta {val}; es {tone} (puntuación {score:.0f}/100 en el factor)."
        s2 = []
        if m.get("target_upside") is not None and m.get("target_price") is not None:
            s2.append(f"el precio objetivo medio de los analistas es {money(m['target_price'])} ({pct(m['target_upside'])} de potencial)")
        if m.get("analyst_rating"):
            s2.append(f"el consenso es '{m['analyst_rating']}'")
        if m.get("eps_growth_fcst_3y") is not None:
            s2.append(f"se espera que el BPA crezca {pct(m['eps_growth_fcst_3y'], sign=False)} anual a 3 años")
        extra = (" Además, " + "; ".join(s2) + ".") if s2 else ""
        return f"Los catalizadores se leen en los múltiplos: {val}.{extra}"

    if key == "historia":
        s = []
        if m.get("years_listed") is not None:
            s.append(f"cotiza desde hace {num(m['years_listed'], 1)} años (salida a bolsa: {m.get('ipo_date') or _year(m.get('ipo_history_start'))})")
        if m.get("multiple_since_ipo") is not None:
            s.append(f"multiplica {x_mult(m['multiple_since_ipo'])} su primer cierre trimestral ({pct(m['total_return_since_ipo'])})")
        if m.get("cagr_since_ipo") is not None:
            s.append(f"CAGR de {pct(m['cagr_since_ipo'], sign=False)} anual")
        txt = "Historial: " + "; ".join(s) + ". " if s else ""
        if m.get("ath") is not None:
            dd = _n(m.get("drawdown_from_ath"))
            if dd is not None and dd < 0:
                rel = f"hoy cotiza un {abs(dd):.1f}% por debajo de ese techo"
            elif dd is not None:
                rel = f"hoy cotiza un {dd:.1f}% por encima de ese techo"
            else:
                rel = "hoy no hay referencia de precio"
            txt += f"Máximo histórico de {money(m['ath'])} ({quarter_label(m.get('ath_date'))}); {rel}. "
        if m.get("max_drawdown_ipo") is not None:
            txt += f"Su peor caída desde máximos previos fue de {abs(m['max_drawdown_ipo']):.1f}%. "
        if m.get("positive_years") is not None and m.get("total_years_counted"):
            txt += f"Cerró {m['positive_years']} de {m['total_years_counted']} años en positivo."
        return txt.strip()

    if key == "tendencia":
        s = []
        if m.get("ret_1y") is not None:
            txt = f"A 12 meses rinde {pct(m['ret_1y'])}"
            if m.get("spy_ret_1y") is not None:
                txt += f" frente a {pct(m['spy_ret_1y'])} del S&P 500 ({pct(m.get('alpha_1y'))} de diferencia)"
            s.append(txt)
        if m.get("ret_3y") is not None:
            s.append(f"a 3 años acumula {pct(m['ret_3y'])}")
        if m.get("ret_5y") is not None:
            s.append(f"a 5 años {pct(m['ret_5y'])}")
        txt = "; ".join(s) + "." if s else ""
        if m.get("ma200") is not None:
            if m.get("above_ma200"):
                txt += f" Cotiza por encima de su media de 200 sesiones ({money(m['ma200'])})"
                txt += ", con estructura de tendencia alcista." if m.get("golden_cross") else "."
            else:
                txt += f" Cotiza por debajo de su media de 200 sesiones ({money(m['ma200'])}): la tendencia primaria aún no es alcista."
        if m.get("dist_from_52w_high") is not None:
            txt += f" Está a {pct(m['dist_from_52w_high'])} de su máximo de 52 semanas."
        return txt.strip()

    if key == "analistas":
        s = []
        if m.get("analyst_count") is not None:
            s.append(f"{int(m['analyst_count'])} analistas")
        if m.get("analyst_rating"):
            s.append(f"consenso '{m['analyst_rating']}'")
        if m.get("target_price") is not None:
            s.append(f"precio objetivo medio {money(m['target_price'])}" + (f" ({pct(m['target_upside'])} de potencial)" if m.get("target_upside") is not None else ""))
        return ("Consenso: " + ", ".join(s) + ".") if s else ""

    if key == "momentum":
        s = []
        if m.get("ret_6m") is not None:
            s.append(f"{pct(m['ret_6m'])} a 6 meses")
        if m.get("ret_3m") is not None:
            s.append(f"{pct(m['ret_3m'])} a 3 meses")
        if m.get("ret_1y") is not None:
            s.append(f"{pct(m['ret_1y'])} a 12 meses")
        if m.get("momentum_12_1") is not None:
            s.append(f"momentum 12-1 de {pct(m['momentum_12_1'])}")
        txt = "Momentum: " + ", ".join(s) + "." if s else ""
        rsi = m.get("rsi")
        if rsi is not None:
            if rsi > 70:
                z = "zona de sobrecompra"
            elif rsi >= 55:
                z = "zona fuerte pero saludable"
            elif rsi >= 45:
                z = "zona neutral"
            elif rsi >= 30:
                z = "zona débil"
            else:
                z = "zona de sobreventa"
            txt += f" RSI(14) en {num(rsi, 1)} ({z})."
        return txt.strip()

    if key == "riesgo":
        s = []
        if m.get("volatility_1y") is not None:
            txt = f"volatilidad anualizada de {pct(m['volatility_1y'], sign=False)}"
            if m.get("spy_volatility_1y") is not None:
                txt += f" (S&P 500: {pct(m['spy_volatility_1y'], sign=False)})"
            s.append(txt)
        if m.get("max_drawdown_5y") is not None:
            s.append(f"máxima caída en 5 años de {pct(m['max_drawdown_5y'])}")
        if m.get("beta") is not None:
            s.append(f"beta de {num(m['beta'])}")
        if m.get("short_pct_float") is not None:
            s.append(f"cortos del {pct(m['short_pct_float'], sign=False)} del float")
        return ("Perfil de riesgo: " + ", ".join(s) + ".") if s else ""

    return ""


# ---------------------------------------------------------------------------
# Riesgos
# ---------------------------------------------------------------------------

def _risks(m: dict, score_rec: dict | None, horizon: str, limit: int = 5) -> list[dict]:
    risks: list[dict] = []
    val_cat = _cat(score_rec, "valoracion") if score_rec else None

    def add(title: str, text: str, priority: int) -> None:
        risks.append({"title": title, "text": text, "priority": priority})

    eps = _n(m.get("eps_ttm"))
    fcf = _n(m.get("fcf"))
    if eps is not None and eps <= 0:
        add("Sin beneficios", f"El BPA de los últimos doce meses es negativo ({money(eps)}). La valoración depende por completo de que el crecimiento futuro llegue a generar ganancias; si no, el precio puede ajustarse con fuerza.", 95)
    if fcf is not None and fcf < 0:
        add("Flujo de caja negativo", f"El flujo de caja libre TTM es de {usd(fcf)}. Quema caja o requiere inversión intensiva; conviene vigilar la financiación y la dilución (acciones {pct(m.get('shares_change_yoy'))} en un año).", 88)

    fpe, peg, ps = _n(m.get("forward_pe")), _n(m.get("peg")), _n(m.get("ps"))
    val_score = val_cat["score"] if val_cat else None
    if val_score is not None and val_score < 45:
        detail = []
        if fpe is not None:
            detail.append(f"P/E proyectado de {num(fpe)}x")
        if peg is not None:
            detail.append(f"PEG de {num(peg)}")
        if ps is not None:
            detail.append(f"P/S de {num(ps)}x")
        add("Valoración exigente", "Cotiza a " + ", ".join(detail) + f" y su puntuación de valoración es baja ({val_score:.0f}/100). El mercado ya descuenta alto crecimiento: cualquier desaceleración o decepción en resultados puede comprimir el múltiplo y provocar caídas desproporcionadas.", 82)
    elif fpe is not None and fpe < 12:
        add("Múltiplo bajo: posible trampa de valor", f"Cotiza a solo {num(fpe)}x beneficios proyectados. Antes de celebrarlo, hay que preguntarse si el beneficio actual es sostenible o refleja un pico cíclico del sector; en negocios cíclicos los P/E bajos suelen coincidir con máximos de beneficios.", 80)

    dd = _n(m.get("drawdown_from_ath"))
    if dd is not None and dd <= -15:
        add("Lejos de su máximo histórico", f"Cotiza un {abs(dd):.1f}% por debajo de su máximo histórico ({money(m.get('ath'))}, marcado en {quarter_label(m.get('ath_date'))}). Puede ser una oportunidad de entrada o una señal de que la tendencia de fondo se ha debilitado; conviene exigir confirmación.", 72)
    if m.get("above_ma200") is False and m.get("ma200") is not None:
        add("Tendencia primaria débil", f"El precio está por debajo de su media de 200 sesiones ({money(m.get('ma200'))}). Mientras no la recupere, los rebotes tienen más probabilidad de ser técnicos que el inicio de una nueva tendencia.", 70)

    rsi = _n(m.get("rsi"))
    if rsi is not None and rsi > 70:
        add("Sobrecompra de corto plazo", f"El RSI(14) está en {num(rsi, 1)}, en zona de sobrecompra. Comprar todo de golpe tras un tramo fuerte aumenta el riesgo de entrar en un retroceso; mejor escalonar.", 66)
    elif rsi is not None and rsi < 30:
        add("Sobreventa: cuchillo cayendo", f"El RSI(14) está en {num(rsi, 1)}, en zona de sobreventa. Puede haber rebotes, pero la debilidad puede persistir; no es una señal de compra por sí sola.", 64)

    vol = _n(m.get("volatility_1y"))
    if vol is not None and vol > 45:
        spy = _n(m.get("spy_volatility_1y"))
        extra = f" (frente al {pct(spy, sign=False)} del S&P 500)" if spy else ""
        add("Volatilidad elevada", f"Su volatilidad anualizada es del {pct(vol, sign=False)}{extra}. Movimientos del 20-30% en pocas semanas son normales en este perfil: exige posición moderada y horizonte amplio.", 60)

    mdd = _n(m.get("max_drawdown_ipo"))
    if mdd is not None and mdd <= -55:
        add("Historial de caídas severas", f"Desde la salida a bolsa ha llegado a caer un {pct(mdd)} desde máximos previos. Quien invierta aquí debe estar preparado psicológicamente para drawdowns profundos.", 56)

    spf = _n(m.get("short_pct_float"))
    if spf is not None and spf > 8:
        add("Interés en corto elevado", f"El {pct(spf, sign=False)} del float está vendido en corto. Refleja escepticismo del mercado y puede amplificar la volatilidad en ambas direcciones.", 54)

    beta = _n(m.get("beta"))
    if beta is not None and beta > 1.6:
        add("Beta alta", f"Beta de {num(beta)}: el valor amplifica los movimientos del mercado, tanto al alza como a la baja.", 50)

    yl = _n(m.get("years_listed"))
    if yl is not None and yl < 3:
        add("Historial cotizado corto", f"Lleva solo {num(yl, 1)} años en bolsa. Con tan poco historial, las métricas de consistencia (retorno desde IPO, años positivos, drawdown histórico) son menos fiables.", 58)

    de = _n(m.get("debt_equity"))
    cr = _n(m.get("current_ratio"))
    if (de is not None and de > 1.8) or (cr is not None and cr < 1.0):
        s = []
        if de is not None:
            s.append(f"Deuda/Patrimonio de {num(de)}")
        if cr is not None:
            s.append(f"razón corriente de {num(cr)}")
        add("Apalancamiento o liquidez ajustada", "Presenta " + " y ".join(s) + "; en un entorno de tasas altas o menores beneficios, el balance deja menos margen de maniobra.", 48)

    tu = _n(m.get("target_upside"))
    if tu is not None and tu < 0 and m.get("target_price") is not None:
        add("Potencial limitado según analistas", f"El precio objetivo medio ({money(m.get('target_price'))}) está {pct(tu)} por debajo del precio actual. El consenso ve el valor ya caro o con poco recorrido.", 46)

    if len(risks) < 2:
        add("Riesgo de ejecución y de mercado", "Incluso en negocios de calidad, una desaceleración del sector, la competencia o un episodio macroeconómico pueden afectar al precio más que a los fundamentales en el corto plazo.", 40)
        if horizon == "medium":
            add("Horizonte corto y ruido de mercado", "En ventanas de 6 a 18 meses, el precio puede moverse por noticias, tipos de interés o rotación sectorial aunque la tesis de fondo no cambie.", 38)

    risks.sort(key=lambda r: -r["priority"])
    return [{"title": r["title"], "text": r["text"]} for r in risks[:limit]]


# ---------------------------------------------------------------------------
# Plan de inversion
# ---------------------------------------------------------------------------

def _how_to_invest(m: dict, horizon: str) -> list[dict]:
    out: list[dict] = []
    price = _n(m.get("price"))
    rsi = _n(m.get("rsi"))
    dd = _n(m.get("drawdown_from_ath"))
    ma200, ma50 = _n(m.get("ma200")), _n(m.get("ma50"))
    near_high = dd is not None and dd > -3.0

    if (rsi is not None and rsi > 68) or near_high:
        entry = (
            "La acción está cerca de máximos o con el RSI elevado"
            + (f" (RSI {num(rsi, 1)})" if rsi is not None else "")
            + ". No perseguir el precio: construir la posición en 3 o 4 tramos durante varias semanas "
            "(promedio de costo en el tiempo) y reservar una parte para retrocesos."
        )
    elif (dd is not None and dd <= -15) or m.get("above_ma200") is False:
        below = m.get("above_ma200") is False
        txt = "El precio está castigado"
        if dd is not None and dd < 0:
            txt += f": cotiza un {abs(dd):.1f}% por debajo de su máximo histórico"
        if below and ma200:
            txt += f" y sigue por debajo de su media de 200 sesiones ({money(ma200)})"
        elif ma200:
            txt += f", aunque ya cotiza por encima de su media de 200 sesiones ({money(ma200)}), una señal de que la tendencia empieza a mejorar"
        entry = (
            txt
            + ". Si se decide entrar, hacerlo con tramos pequeños (25% de la posición por vez) y esperar una señal de "
            "estabilización —cierre por encima de la media de 200 sesiones o recuperación del máximo de 52 semanas— antes de completar."
        )
    else:
        ref = money(ma50) if ma50 else money(price)
        entry = (
            f"Construir la posición en 2 o 3 tramos: una parte inicial ahora y el resto aprovechando retrocesos hacia la "
            f"media de 50 sesiones ({ref}) o la de 200 sesiones ({money(ma200) if ma200 else 'n/d'}). Evitar comprar con apalancamiento."
        )

    vol = _n(m.get("volatility_1y"))
    size = "Para un inversor particular, plantearlo como posición satélite: entre 3% y 7% de la cartera en esta sola acción, según tolerancia al riesgo"
    if vol is not None and vol > 50:
        size += "; con esta volatilidad, mejor cerca del 3-5%"
    size += ". El resto de la cartera debería estar diversificado (índice amplio u otros sectores), porque una mala noticia puntual en una acción puede ser permanente."
    out.append({"title": "Entrada escalonada", "text": entry})
    out.append({"title": "Tamaño y diversificación", "text": size})

    if horizon == "long":
        rg = _n(m.get("revenue_growth"))
        om = _n(m.get("operating_margin"))
        triggers = []
        if rg is not None:
            thr = max(5.0, min(20.0, rg * 0.5))
            triggers.append(f"el crecimiento de ingresos cae por debajo de {thr:.0f}% durante dos trimestres consecutivos")
        if om is not None and om > 15:
            triggers.append(f"el margen operativo se deteriora más de 3 puntos o baja de {max(0.0, om - 5):.0f}%")
        if ma200:
            triggers.append(f"el precio pierde la media de 200 sesiones ({money(ma200)}) al cierre semanal")
        rev = "Revisar la tesis cada trimestre" + (f" (próxima entrega de resultados: {m.get('earnings_date')})" if m.get("earnings_date") else "") + "."
        if triggers:
            rev += " Señales para reducir o replantear: " + "; ".join(triggers[:3]) + "."
        out.append({"title": "Seguimiento de la tesis (3-5 años)", "text": rev})
    else:
        inv = []
        if ma200:
            inv.append(f"pérdida de la media de 200 sesiones ({money(ma200)})")
        inv.append("retorno a 6 meses negativo y por debajo del S&P 500")
        inv.append("recortes de estimados de beneficios por parte de los analistas")
        rev = "Horizonte de 6 a 18 meses: el precio manda más que la narrativa. "
        if m.get("earnings_date"):
            rev += f"Próxima entrega de resultados: {m.get('earnings_date')}. "
        rev += "Señales de salida o reducción: " + "; ".join(inv) + ". Fijar un límite de pérdida razonable (por ejemplo 15-20% desde la entrada) para no convertir una operación táctica en una inversión forzada."
        out.append({"title": "Disciplina de salida (6-18 meses)", "text": rev})
    return out


# ---------------------------------------------------------------------------
# Resumen en lenguaje sencillo (para quien no es experto en finanzas)
# ---------------------------------------------------------------------------

_MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
_MESES_EN = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}

# Como se nombra cada categoria del modelo en una frase normal.
_PLAIN_NAMES = {
    "crecimiento": "el crecimiento del negocio",
    "calidad": "la rentabilidad",
    "solidez": "la solidez financiera",
    "valoracion": "la valoración",
    "historia": "su historial en bolsa",
    "tendencia": "la tendencia del precio",
    "analistas": "la opinión de los analistas",
    "momentum": "el impulso reciente del precio",
    "catalizadores": "las expectativas de crecimiento",
    "riesgo": "el perfil de riesgo",
}


def _plain_name(item: dict) -> str:
    return _PLAIN_NAMES.get(item.get("key"), str(item.get("title", "")).lower())


def _sentence(parts: list[str]) -> str:
    """Une fragmentos en una frase: mayuscula inicial y punto final."""
    if not parts:
        return ""
    text = "; ".join(parts)
    return text[0].upper() + text[1:] + "."


def _join_es(items: list[str]) -> str:
    """Lista en español: 'a', 'a y b', 'a, b y c'."""
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " y " + items[-1]


def _times(v: float) -> str:
    """Multiplo en palabras sencillas: 35 en vez de 35.00."""
    return f"{v:,.0f}" if v >= 10 else f"{v:,.1f}"


def _pct_plain(v: float) -> str:
    """Porcentaje para el resumen: sin decimales a partir de 100."""
    return f"{v:,.0f}%" if abs(v) >= 100 else f"{v:.1f}%"


def _parse_date(value: Any) -> date | None:
    """Fecha a partir de 'Dec 17, 2026' o '2026-12-17', sin depender del idioma del sistema."""
    s = str(value or "").strip()
    parts = s.replace(",", " ").split()
    try:
        if len(parts) == 3 and parts[0][:3].lower() in _MESES_EN and parts[1].isdigit() and parts[2].isdigit():
            return date(int(parts[2]), _MESES_EN[parts[0][:3].lower()], int(parts[1]))
        if len(s) >= 10 and s[4] == "-" and s[7] == "-" and s[:4].isdigit() and s[5:7].isdigit() and s[8:10].isdigit():
            return date(int(s[:4]), int(s[5:7]), int(s[8:10]))
    except ValueError:
        return None
    return None


def _plain_business(m: dict) -> tuple[str, str]:
    parts: list[str] = []
    rg, eps, eg = _n(m.get("revenue_growth")), _n(m.get("eps_ttm")), _n(m.get("eps_growth"))
    om = _n(m.get("operating_margin"))
    if rg is not None:
        if rg >= 20:
            parts.append(f"las ventas crecen con fuerza ({_pct_plain(rg)} en un año)")
        elif rg >= 5:
            parts.append(f"las ventas crecen a buen ritmo ({_pct_plain(rg)} en un año)")
        elif rg >= 0:
            parts.append(f"las ventas crecen poco ({_pct_plain(rg)} en un año)")
        else:
            parts.append(f"las ventas están cayendo ({_pct_plain(rg)} en un año)")
    if eps is not None:
        if eps > 0:
            if eg is None:
                parts.append(f"gana {money(eps)} por acción")
            elif eg >= 0:
                parts.append(f"gana {money(eps)} por acción, un {_pct_plain(eg)} más que hace un año")
            else:
                parts.append(f"gana {money(eps)} por acción, un {_pct_plain(abs(eg))} menos que hace un año")
        else:
            parts.append(f"todavía pierde dinero: {money(abs(eps))} por acción en el último año")
    if om is not None:
        queda = f"{om:.1f}" if om < 1 else f"{om:.0f}"
        if om >= 20:
            parts.append(f"de cada 100 dólares que factura le quedan {queda} de beneficio operativo, un margen muy alto")
        elif om >= 10:
            parts.append(f"de cada 100 dólares que factura le quedan {queda} de beneficio operativo, un margen sano")
        elif om >= 0:
            parts.append(f"de cada 100 dólares que factura solo le quedan {queda} de beneficio operativo, un margen ajustado")
        else:
            parts.append("su negocio principal pierde dinero: los costes superan a las ventas")
    tone = "neutral"
    if (rg is not None and rg < 0) or (om is not None and om < 0) or (eps is not None and eps <= 0):
        tone = "bad"
    elif (rg is not None and rg >= 10) and (om is not None and om >= 10):
        tone = "good"
    return _sentence(parts), tone


def _plain_price(m: dict, score_rec: dict | None) -> tuple[str, str]:
    parts: list[str] = []
    fpe, pe = _n(m.get("forward_pe")), _n(m.get("pe"))
    fy, eps = _n(m.get("fcf_yield")), _n(m.get("eps_ttm"))
    val = _cat(score_rec, "valoracion") if score_rec else None
    vs = _n(val["score"]) if val else None
    if fpe is not None and fpe > 0:
        parts.append(f"por cada dólar de beneficio del próximo año pagas {_times(fpe)} dólares")
    elif pe is not None and pe > 0:
        parts.append(f"por cada dólar de beneficio actual pagas {_times(pe)} dólares")
    elif eps is not None and eps <= 0:
        parts.append("no hay beneficios con los que comparar el precio: la acción vale lo que el mercado espera que gane en el futuro")
    if vs is not None:
        if vs >= 75:
            parts.append("es un precio barato frente a la mayoría de las empresas analizadas")
        elif vs >= 55:
            parts.append("es un precio razonable frente a la mayoría")
        elif vs >= 40:
            parts.append("es algo caro: el precio ya da por hecho que el negocio seguirá creciendo")
        else:
            parts.append("es caro: el precio ya da por hecho un gran crecimiento y, si falla, la acción puede caer mucho")
    if fy is not None and fy > 0:
        parts.append(f"por cada 100 dólares invertidos, el negocio genera {fy:.1f} dólares de caja libre al año")
    tone = "neutral"
    if vs is not None:
        tone = "good" if vs >= 60 else ("bad" if vs < 45 else "neutral")
    elif eps is not None and eps <= 0:
        tone = "bad"
    return _sentence(parts), tone


def _plain_accounts(m: dict) -> tuple[str, str]:
    parts: list[str] = []
    nc, de, cr = _n(m.get("net_cash")), _n(m.get("debt_equity")), _n(m.get("current_ratio"))
    py = _n(m.get("profitable_years_share"))
    if nc is not None:
        if nc >= 0:
            parts.append(f"tiene más caja que deuda ({usd(nc)} netos)")
        else:
            parts.append(f"debe más de lo que tiene en caja ({usd(abs(nc))} de deuda neta)")
    deuda = pagos = None
    if de is not None:
        deuda = "su deuda es baja" if de < 0.5 else ("su deuda es moderada" if de <= 1.5 else "su deuda es alta")
    if cr is not None:
        if cr >= 1.5:
            pagos = "paga sus facturas a corto plazo con holgura"
        elif cr >= 1.0:
            pagos = "puede pagar sus facturas a corto plazo, pero sin mucho margen"
        else:
            pagos = "podría tener problemas para pagar sus facturas a corto plazo"
    if deuda and pagos:
        parts.append(f"{deuda} y {pagos}")
    elif deuda or pagos:
        parts.append(deuda or pagos)
    if py is not None:
        parts.append(f"ha dado beneficios el {py:.0f}% de los últimos años")
    tone = "neutral"
    if (de is not None and de > 1.5) or (cr is not None and cr < 1.0):
        tone = "bad"
    elif (de is not None and de < 0.5) and (cr is None or cr >= 1.5):
        tone = "good"
    return _sentence(parts), tone


def _plain_risk(m: dict) -> tuple[str, str]:
    parts: list[str] = []
    vol, spy = _n(m.get("volatility_1y")), _n(m.get("spy_volatility_1y"))
    mdd, dd = _n(m.get("max_drawdown_ipo")), _n(m.get("drawdown_from_ath"))
    yl = _n(m.get("years_listed"))
    if vol is not None:
        ref = f", frente al {spy:.0f}% del mercado en general" if spy else ""
        if vol >= 45:
            parts.append(f"el precio se mueve mucho: volatilidad anual del {vol:.0f}%{ref}")
        elif vol >= 25:
            parts.append(f"el precio se mueve de forma moderada: volatilidad anual del {vol:.0f}%{ref}")
        else:
            parts.append(f"el precio se mueve poco: volatilidad anual del {vol:.0f}%{ref}")
    if mdd is not None and mdd <= -30:
        parts.append(f"en el pasado llegó a caer un {abs(mdd):.0f}% desde un máximo")
    if dd is not None and dd <= -15:
        parts.append(f"hoy está un {abs(dd):.0f}% por debajo de su máximo histórico")
    if yl is not None and yl < 3:
        parts.append("cotiza desde hace poco tiempo, así que su historial es corto y poco fiable")
    tone = "neutral"
    if (vol is not None and vol >= 45) or (mdd is not None and mdd <= -55):
        tone = "bad"
    elif (vol is not None and vol < 25) and (mdd is None or mdd > -30):
        tone = "good"
    return _sentence(parts), tone


def _plain_analysts(m: dict) -> tuple[str, str]:
    parts: list[str] = []
    rating = m.get("analyst_rating")
    count, tp, tu = _n(m.get("analyst_count")), _n(m.get("target_price")), _n(m.get("target_upside"))
    if rating:
        who = f"los {int(count)} analistas que la siguen" if count else "los analistas que la siguen"
        parts.append(f"{who} opinan de media «{str(rating).lower()}»")
    if tp is not None and tu is not None:
        if tu >= 15:
            parts.append(f"calculan un precio objetivo de {money(tp)}, un {tu:.0f}% por encima del actual: ven recorrido al alza")
        elif tu >= -10:
            parts.append(f"calculan un precio objetivo de {money(tp)}, muy cerca del actual: la ven en su valor")
        else:
            parts.append(f"calculan un precio objetivo de {money(tp)}, un {abs(tu):.0f}% por debajo del actual: la ven cara")
    tone = "neutral"
    if tu is not None:
        tone = "good" if tu >= 15 else ("bad" if tu < -10 else "neutral")
    return _sentence(parts), tone


def _plain_lead(stance: dict, meta: dict, strengths: list[dict], weaknesses: list[dict]) -> str:
    plazo = f"{meta['title'].lower()} ({meta['subtitle']})"
    rank, total = stance.get("rank"), stance.get("total")
    where = f": puesto {rank} de {total} acciones analizadas" if rank and total else ""
    tone = stance.get("tone")
    if tone == "strong":
        head = f"El modelo la ve como una de las mejores candidatas para {plazo}{where}."
    elif tone == "positive":
        head = f"El modelo tiene una opinión favorable de esta acción para {plazo}{where}."
    elif tone == "neutral":
        head = f"El modelo no ve una ventaja clara en esta acción para {plazo}{where}."
    else:
        head = f"El modelo la ve poco atractiva para {plazo}{where}."
    if strengths and weaknesses:
        head += f" Lo mejor: {_plain_name(strengths[0])}. Lo peor: {_plain_name(weaknesses[0])}."
    return head


def _plain_balance(strengths: list[dict], weaknesses: list[dict], risks: list[dict]) -> str:
    parts: list[str] = []
    pros = {s.get("key") for s in strengths}
    if strengths:
        parts.append("A favor: " + _join_es([_plain_name(s) for s in strengths]) + ".")
    en_contra = [w for w in weaknesses if w.get("key") not in pros]
    if en_contra:
        parts.append("En contra: " + _join_es([_plain_name(w) for w in en_contra]) + ".")
    for w in weaknesses:
        if w.get("key") in pros:
            parts.append(f"{_plain_name(w).capitalize()} está en tablas ({w['score']:.0f}/100): ni destaca ni hunde la nota.")
    if risks:
        titles = _join_es(["«" + str(r["title"]) + "»" for r in risks[:3]])
        parts.append(("Riesgo detectado: " if len(risks) == 1 else "Riesgos detectados: ") + titles + ".")
    return " ".join(parts)


def _plain_decision(stance: dict, meta: dict, m: dict) -> str:
    plazo = meta["title"].lower()
    tone = stance.get("tone")
    if tone in ("strong", "positive"):
        text = (f"Con todo, el balance sale positivo para {plazo}: hay más puntos fuertes que débiles. "
                "Si te planteas entrar, hazlo poco a poco y con una parte pequeña de tus ahorros: "
                "ninguna acción es segura y una sola empresa puede salir mal.")
    elif tone == "neutral":
        text = ("El balance está equilibrado: hay puntos fuertes y débiles parecidos. "
                "Si te atrae el negocio, entra con poco dinero y vigila los puntos débiles; "
                "si prefieres ir a lo seguro, en el ranking hay acciones con mejor nota.")
    else:
        text = (f"El balance sale negativo para {plazo}: los puntos débiles pesan más que los fuertes. "
                "Si ya la tienes, vigílalos de cerca; si pensabas entrar, en el ranking hay alternativas "
                "con mejor relación entre lo bueno y lo malo.")
    vol, mdd = _n(m.get("volatility_1y")), _n(m.get("max_drawdown_ipo"))
    if (vol is not None and vol >= 45) or (mdd is not None and mdd <= -55):
        text += " Prepárate para verla caer con fuerza en algún momento: no es una acción para quien no pueda aguantar pérdidas temporales."
    return text


def _watch_for(key: str, m: dict) -> str | None:
    """Que vigilar de una categoria, en palabras sencillas."""
    rg, fpe = _n(m.get("revenue_growth")), _n(m.get("forward_pe"))
    om, de = _n(m.get("operating_margin")), _n(m.get("debt_equity"))
    vol, ma200 = _n(m.get("volatility_1y")), _n(m.get("ma200"))
    tp, mdd = _n(m.get("target_price")), _n(m.get("max_drawdown_ipo"))
    if key in ("crecimiento", "catalizadores") and rg is not None:
        if rg > 0:
            return f"Que las ventas no se frenen: ahora crecen {_pct_plain(rg)} al año."
        return f"Que las ventas dejen de caer: ahora bajan {_pct_plain(abs(rg))} al año."
    if key == "valoracion" and fpe is not None and fpe > 0:
        return f"Que el precio no se aleje más de los beneficios: hoy pagas {_times(fpe)} veces lo que ganará el próximo año."
    if key in ("tendencia", "momentum") and ma200:
        if m.get("above_ma200") is False:
            return f"Que el precio vuelva a superar su media de 200 sesiones ({money(ma200)}), señal de que la tendencia mejora."
        return f"Que el precio no pierda su media de 200 sesiones ({money(ma200)})."
    if key == "calidad" and om is not None:
        return f"Que el margen operativo no se apriete: ahora es del {_pct_plain(om)}."
    if key == "solidez" and de is not None:
        if de < 0.5:
            return f"Que la deuda siga baja: hoy equivale a {num(de)} veces su patrimonio."
        return f"Que la deuda no crezca: hoy equivale a {num(de)} veces su patrimonio."
    if key == "historia" and mdd is not None:
        return f"Que no vuelva a caer como en el pasado: su peor caída desde máximos fue del {abs(mdd):.0f}%."
    if key == "riesgo" and vol is not None:
        return f"Que la volatilidad no suba: ahora es del {_pct_plain(vol)} anual."
    if key == "analistas" and tp is not None:
        return f"Que los analistas no recorten su precio objetivo, hoy en {money(tp)}."
    return None


def _plain_watch(m: dict, weaknesses: list[dict]) -> list[str]:
    out: list[str] = []
    for w in weaknesses:
        item = _watch_for(str(w.get("key")), m)
        if item and item not in out:
            out.append(item)
    d = _parse_date(m.get("earnings_date"))
    if d is not None and d >= datetime.now(timezone.utc).date():
        out.append(f"La próxima entrega de resultados, el {d.day} de {_MESES[d.month - 1]} de {d.year}, dirá si el negocio sigue la senda esperada.")
    return out[:3]


def _plain_summary(m: dict, score_rec: dict | None, stance: dict, strengths: list[dict], weaknesses: list[dict],
                   risks: list[dict], horizon: str) -> dict:
    """Resumen breve y sin tecnicismos a partir de las metricas clave y de los comentarios a favor y en contra."""
    meta = HORIZON_META[horizon]
    points: list[dict] = []
    for label, (text, tone) in (
        ("El negocio", _plain_business(m)),
        ("El precio", _plain_price(m, score_rec)),
        ("Las cuentas", _plain_accounts(m)),
        ("El riesgo", _plain_risk(m)),
        ("Los analistas", _plain_analysts(m)),
    ):
        if text:
            points.append({"label": label, "tone": tone, "text": text})
    return {
        "title": "Resumen en lenguaje sencillo",
        "lead": _plain_lead(stance, meta, strengths, weaknesses),
        "points": points,
        "balance": _plain_balance(strengths, weaknesses, risks),
        "decision": _plain_decision(stance, meta, m),
        "watch": _plain_watch(m, weaknesses),
        "note": "No es asesoría financiera: es una lectura sencilla de los mismos datos y puntuaciones que se muestran arriba.",
    }


# ---------------------------------------------------------------------------
# Veredicto principal
# ---------------------------------------------------------------------------

def _brief_case(engine: ScoringEngine, symbol: str, horizon: str) -> dict:
    m = engine.metrics[symbol]
    sc = engine.score(symbol, horizon)
    cats = sorted(sc["categories"], key=lambda c: -c["score"])
    top2 = cats[:2]
    weakest = cats[-1]
    bits = []
    if m.get("revenue_growth") is not None:
        bits.append(f"ingresos {pct(m['revenue_growth'])}")
    if m.get("forward_pe") is not None:
        bits.append(f"P/E proyectado {num(m['forward_pe'])}x")
    elif m.get("pe") is not None:
        bits.append(f"P/E {num(m['pe'])}x")
    if m.get("cagr_since_ipo") is not None:
        bits.append(f"CAGR desde IPO {pct(m['cagr_since_ipo'], sign=False)}")
    if m.get("ret_6m") is not None:
        bits.append(f"6 meses {pct(m['ret_6m'])}")
    return {
        "symbol": symbol,
        "name": m.get("name"),
        "sector": m.get("sector"),
        "sector_es": m.get("sector_es"),
        "is_tech": m.get("is_tech"),
        "price": m.get("price"),
        "change_pct": m.get("change_pct"),
        "market_cap": m.get("market_cap"),
        "score": sc["score"],
        "rank": sc["rank"],
        "categories": [{"key": c["key"], "label": c["label"], "score": c["score"]} for c in cats],
        "top_strengths": [f"{c['label']} {c['score']:.0f}" for c in sorted(cats, key=lambda c: -(c["weight"] * c["score"]))[:2]],
        "weakness": {"label": weakest["label"], "score": weakest["score"]},
        "highlights": bits[:4],
    }


def _compare(engine: ScoringEngine, top: str, other: str, horizon: str) -> dict:
    a = engine.score(top, horizon)
    b = engine.score(other, horizon)
    wins, loses = [], []
    for ca in a["categories"]:
        cb = next(c for c in b["categories"] if c["key"] == ca["key"])
        diff = ca["score"] - cb["score"]
        if diff >= 3:
            wins.append({"label": ca["label"], "diff": round(diff, 1)})
        elif diff <= -3:
            loses.append({"label": ca["label"], "diff": round(diff, 1)})
    wins.sort(key=lambda x: -x["diff"])
    loses.sort(key=lambda x: x["diff"])
    mo = engine.metrics[other]
    return {
        "symbol": other,
        "name": mo.get("name"),
        "sector_es": mo.get("sector_es"),
        "score": b["score"],
        "gap": round(a["score"] - b["score"], 1),
        "wins": wins,
        "loses": loses,
    }


def build_verdict(engine: ScoringEngine, horizon: str, benchmark: dict | None = None) -> dict:
    meta = HORIZON_META[horizon]
    order = engine.order(horizon)
    if not order:
        return {"horizon": horizon, "meta": meta, "empty": True}
    n = len(order)
    tech_symbols = [s for s in order if engine.metrics[s].get("is_tech")]
    top_sym = order[0]
    m = engine.metrics[top_sym]
    sc = engine.score(top_sym, horizon)
    name = m["name"]
    ticker = top_sym
    other_horizon = "medium" if horizon == "long" else "long"
    other_sc = engine.score(top_sym, other_horizon)

    cats_sorted = sorted(sc["categories"], key=lambda c: -c["score"])
    top_cats = sorted(sc["categories"], key=lambda c: -(c["weight"] * c["score"]))[:3]
    weak_cat = cats_sorted[-1]

    lead = (
        f"Entre las {n} acciones estadounidenses analizadas, el modelo cuantitativo coloca a "
        f"{name} ({ticker}), del sector {m['sector_es']}, como la opción más idónea para un horizonte de "
        f"{meta['subtitle'].lower()}, con una puntuación de {sc['score']:.1f} sobre 100. "
        f"Su tesis se apoya en «{top_cats[0]['label']}» ({top_cats[0]['score']:.0f}/100), "
        f"«{top_cats[1]['label']}» ({top_cats[1]['score']:.0f}/100) y "
        f"«{top_cats[2]['label']}» ({top_cats[2]['score']:.0f}/100); su punto más flojo es "
        f"«{weak_cat['label']}» ({weak_cat['score']:.0f}/100)."
    )

    pillars = []
    for c in top_cats:
        text = _describe_category(c, m, horizon)
        if text:
            pillars.append({
                "key": c["key"],
                "title": c["label"],
                "score": c["score"],
                "weight": c["weight"],
                "text": text,
            })
    if all(p["key"] != "valoracion" for p in pillars):
        vc = _cat(sc, "valoracion")
        if vc and vc["score"] < 55:
            pillars.append({
                "key": "valoracion",
                "title": "La contrapartida: valoración exigente",
                "score": vc["score"],
                "weight": vc["weight"],
                "text": _describe_category(vc, m, horizon),
            })

    comparisons = []
    for other in order[1:4]:
        c = _compare(engine, top_sym, other, horizon)
        c["name"] = engine.metrics[other].get("name")
        comparisons.append(c)
    second = comparisons[0] if comparisons else None
    why_parts = []
    if second:
        gap = second["gap"]
        if gap <= 1.0:
            why_parts.append(
                f"El liderato es ajustado: solo {gap:.1f} puntos separan a {ticker} de {second['name']} ({second['score']:.1f}). "
                "Es un empate técnico que conviene mirar por sub-categorías antes de concentrar una posición."
            )
        else:
            why_parts.append(
                f"Su ventaja sobre el segundo clasificado, {second['name']} ({second['score']:.1f}), es de {gap:.1f} puntos."
            )
        if second["wins"] or second["loses"]:
            w = ", ".join(f"{x['label']} (+{x['diff']:.0f})" for x in second["wins"][:3]) or "ninguna categoría"
            l = ", ".join(f"{x['label']} ({x['diff']:.0f})" for x in second["loses"][:2])
            frag = f" Le saca ventaja en {w}"
            frag += f", aunque cede en {l}." if l else "."
            why_parts.append(frag)
    if len(comparisons) >= 2:
        third = comparisons[1]
        podio = f"El podio lo completan {third['name']} ({third['score']:.1f})"
        if len(comparisons) >= 3:
            podio += f" y {comparisons[2]['name']} ({comparisons[2]['score']:.1f})"
        why_parts.append(podio + ".")
    why_wins = " ".join(" ".join(why_parts).split())

    risks = _risks(m, sc, horizon, limit=5)
    how = _how_to_invest(m, horizon)

    top10 = order[:10]
    top10_tech = sum(1 for s in top10 if engine.metrics[s].get("is_tech"))
    top10_sectors: dict[str, int] = {}
    for s in top10:
        es = engine.metrics[s].get("sector_es", "Otros")
        top10_sectors[es] = top10_sectors.get(es, 0) + 1
    sector_avg: dict[str, list[float]] = {}
    for s in order:
        es = engine.metrics[s].get("sector_es", "Otros")
        sector_avg.setdefault(es, []).append(engine.score(s, horizon)["score"])
    sector_means = sorted(
        [(k, sum(v) / len(v), len(v)) for k, v in sector_avg.items() if len(v) >= 5],
        key=lambda x: -x[1],
    )
    tech_order = [s for s in order if engine.metrics[s].get("is_tech")]
    tech_leader = tech_order[0] if tech_order else None
    other_order = engine.order(other_horizon)
    overlap = [s for s in order[:10] if s in set(other_order[:10])]
    context = {
        "universe_size": n,
        "tech_count": len(tech_symbols),
        "top10_tech_count": top10_tech,
        "top10_sectors": [{"sector": k, "count": v} for k, v in sorted(top10_sectors.items(), key=lambda x: -x[1])],
        "sector_means": [{"sector": k, "avg_score": round(v, 1), "count": c} for k, v, c in sector_means[:5]],
        "tech_leader": None if not tech_leader else {
            "symbol": tech_leader,
            "name": engine.metrics[tech_leader].get("name"),
            "score": engine.score(tech_leader, horizon)["score"],
            "rank": engine.score(tech_leader, horizon)["rank"],
        },
        "top_symbol_other_rank": other_sc["rank"] if other_sc else None,
        "top_symbol_other_score": other_sc["score"] if other_sc else None,
        "other_horizon": other_horizon,
        "overlap_top10": overlap,
        "spy_ret_1y": (benchmark or {}).get("ret_1y"),
    }
    if top10_tech:
        context_text = f"El top 10 de {meta['title'].lower()} incluye {top10_tech} valores tecnológicos o de comunicaciones de cada diez plazas en el ranking general."
    else:
        context_text = f"El top 10 de {meta['title'].lower()} no incluye valores tecnológicos: el liderazgo es de otros sectores."
    if tech_leader:
        ts = engine.score(tech_leader, horizon)
        context_text += (
            f" El mejor valor tecnológico es {engine.metrics[tech_leader]['name']} ({tech_leader}), "
            f"puesto {ts['rank']} del ranking general con {ts['score']:.1f} puntos."
        )
    if sector_means:
        context_text += " Por puntuación media, los sectores más fuertes son " + ", ".join(
            f"{k} ({v:.1f})" for k, v, c in sector_means[:3]
        ) + "."
    if other_sc:
        context_text += (
            f" En el horizonte de {HORIZON_META[other_horizon]['subtitle'].lower()}, {ticker} ocupa el puesto "
            f"{other_sc['rank']} ({other_sc['score']:.1f} puntos), lo que "
            + ("confirma" if other_sc["rank"] <= 50 else "matiza")
            + " su atractivo en el otro plazo."
        )
    if overlap:
        context_text += " Repiten en el top 10 de ambos horizontes: " + ", ".join(overlap) + "."
    else:
        context_text += " Ningún valor coincide en el top 10 de ambos horizontes: momentum y calidad-fundamentos miran cosas distintas."

    runner_ups = [_brief_case(engine, s, horizon) for s in order[:5]]
    laggards = []
    for s in list(reversed(order))[:5]:
        mm = engine.metrics[s]
        ss = engine.score(s, horizon)
        weak = sorted(ss["categories"], key=lambda c: c["score"])[:2]
        laggards.append({
            "symbol": s,
            "name": mm.get("name"),
            "sector_es": mm.get("sector_es"),
            "score": ss["score"],
            "rank": ss["rank"],
            "weaknesses": [f"{c['label']} {c['score']:.0f}" for c in weak],
        })

    return {
        "horizon": horizon,
        "meta": meta,
        "empty": False,
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "universe_size": n,
        "headline": f"{name} ({ticker}) lidera la selección de {meta['title'].lower()} con {sc['score']:.1f}/100",
        "lead": lead,
        "top": _brief_case(engine, top_sym, horizon),
        "pillars": pillars,
        "why_wins": why_wins,
        "comparisons": comparisons,
        "risks": risks,
        "how_to_invest": how,
        "context": context,
        "context_text": context_text,
        "runner_ups": runner_ups,
        "laggards": laggards,
        "category_leaders": engine.category_leaders(horizon),
        "weights": [
            {"label": c[1], "weight": c[2]}
            for c in (config.LONG_CATEGORIES if horizon == "long" else config.MEDIUM_CATEGORIES)
        ],
        "disclaimer": DISCLAIMER,
        "benchmark": benchmark or {},
    }


# ---------------------------------------------------------------------------
# Veredicto resumido por accion (para la ficha de detalle)
# ---------------------------------------------------------------------------

def stance_for(engine: ScoringEngine, symbol: str, horizon: str) -> dict:
    sc = engine.score(symbol, horizon)
    n = len(engine.order(horizon))
    if not sc:
        return {}
    pctile = 100.0 * (1.0 - (sc["rank"] - 1) / max(1, n - 1))
    if sc["score"] >= 72:
        label, tone = "Candidata fuerte", "strong"
    elif sc["score"] >= 60:
        label, tone = "Constructiva", "positive"
    elif sc["score"] >= 48:
        label, tone = "Neutral: solo con paciencia", "neutral"
    else:
        label, tone = "Poco atractiva en este horizonte", "negative"
    return {"label": label, "tone": tone, "percentile": round(pctile, 1), "score": sc["score"], "rank": sc["rank"], "total": n}


def build_stock_narrative(engine: ScoringEngine, symbol: str, horizon: str) -> dict:
    symbol = symbol.upper()
    m = engine.metrics.get(symbol)
    sc = engine.score(symbol, horizon)
    if not m or not sc:
        return {}
    meta = HORIZON_META[horizon]
    stance = stance_for(engine, symbol, horizon)
    cats = sorted(sc["categories"], key=lambda c: -(c["weight"] * c["score"]))
    strengths = []
    for c in cats[:3]:
        txt = _describe_category(c, m, horizon)
        strengths.append({"key": c["key"], "title": c["label"], "score": c["score"], "text": txt or f"Puntuación de {c['score']:.0f}/100."})
    weaknesses = []
    for c in sorted(sc["categories"], key=lambda c: c["score"])[:2]:
        factors = sorted(c["factors"], key=lambda f: f["score"])
        worst = factors[0]
        weaknesses.append({
            "key": c["key"],
            "title": c["label"],
            "score": c["score"],
            "text": f"Es su punto más flojo ({c['score']:.0f}/100). El factor que más pesa en contra es {worst['label'].lower()} ({worst['raw_display']}).",
        })
    other_h = "medium" if horizon == "long" else "long"
    other = engine.score(symbol, other_h)
    risks = _risks(m, sc, horizon, limit=4)
    headline = f"{m['name']} ({symbol}): {stance['label'].lower()} para {meta['title'].lower()} ({sc['score']:.1f}/100, puesto {sc['rank']} de {stance['total']})"
    summary = (
        f"En el modelo de {meta['title'].lower()} ({meta['subtitle'].lower()}), {m['name']} se sitúa en el puesto {sc['rank']} de {stance['total']} "
        f"con {sc['score']:.1f} puntos (percentil {stance['percentile']:.0f}). "
        f"En {HORIZON_META[other_h]['title'].lower()} ocupa el puesto {other['rank']} con {other['score']:.1f}."
    )
    return {
        "symbol": symbol,
        "horizon": horizon,
        "meta": meta,
        "stance": stance,
        "headline": headline,
        "summary": summary,
        "strengths": strengths,
        "weaknesses": weaknesses,
        "risks": risks,
        "how_to_invest": _how_to_invest(m, horizon)[:2],
        "plain_summary": _plain_summary(m, sc, stance, strengths, weaknesses, risks, horizon),
        "disclaimer": DISCLAIMER,
    }
