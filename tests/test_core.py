"""Pruebas de Norte Bursatil. Usan la cache local en data/cache (sin descargas)."""
from __future__ import annotations

import unittest
from unittest import mock

from fastapi.testclient import TestClient

from app import config, metrics as metrics_mod, narrative as nar
from app.main import app
from app.service import service
from app.universe import load_universe


class TestUniverso(unittest.TestCase):
    def test_universo_cargado(self):
        uni = load_universe()
        self.assertGreaterEqual(len(uni), 500)
        syms = [u["symbol"] for u in uni]
        self.assertEqual(len(syms), len(set(syms)))
        self.assertTrue(all(s for s in syms))


class TestMetricas(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = service.ensure_loaded()
        cls.sym = "MU" if "MU" in cls.engine.symbols else sorted(cls.engine.symbols)[0]
        cls.metrics = service.detail(cls.sym)["metrics"]

    def test_metricas_basicas(self):
        m = self.metrics
        self.assertEqual(m["symbol"], self.sym)
        self.assertTrue(m["name"])
        self.assertIsNotNone(m["price"])
        self.assertGreater(m["price"], 0)
        self.assertTrue(m["sector_es"])
        if m.get("max_drawdown_ipo") is not None:
            self.assertLessEqual(m["max_drawdown_ipo"], 0)
        if m.get("cagr_since_ipo") is not None:
            self.assertGreater(m["cagr_since_ipo"], -100)
        for key in ("ret_1y", "volatility_1y", "rsi", "cagr_3y", "cagr_5y"):
            self.assertIn(key, m)

    def test_factores_chart(self):
        raw = service.raws[self.sym]
        m = metrics_mod.compute_metrics(raw, service.benchmark)
        fv = metrics_mod.factor_values(m)
        self.assertIn("forward_pe", fv)
        self.assertIn("cagr_since_ipo", fv)
        self.assertIsInstance(fv, dict)

    def test_consenso_traducido(self):
        self.assertEqual(metrics_mod.consensus_label_es("Strong Buy"), "Compra fuerte")
        self.assertEqual(metrics_mod.consensus_label_es("hold"), "Mantener")
        self.assertEqual(metrics_mod.consensus_label_es("Sell"), "Venta")
        self.assertEqual(metrics_mod.consensus_label_es("Etiqueta rara"), "Etiqueta rara")
        self.assertIsNone(metrics_mod.consensus_label_es(None))
        self.assertEqual(metrics_mod.consensus_to_number("buy"), 4.0)
        self.assertEqual(metrics_mod.consensus_to_number("strong sell"), 1.0)


class TestScoring(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = service.ensure_loaded()

    def test_pesos_suman_uno(self):
        for cats in (config.LONG_CATEGORIES, config.MEDIUM_CATEGORIES):
            self.assertAlmostEqual(sum(c[2] for c in cats), 1.0, places=6)
            for c in cats:
                self.assertAlmostEqual(sum(f[1] for f in c[3]), 1.0, places=6)

    def test_rankings_ordenados(self):
        for horizon in ("long", "medium"):
            res = service.rankings(horizon, limit=10)
            self.assertGreaterEqual(res["total"], 500)
            self.assertEqual(len(res["rows"]), 10)
            scores = [r["score"] for r in res["rows"]]
            self.assertEqual(scores, sorted(scores, reverse=True))
            self.assertEqual([r["rank"] for r in res["rows"]], list(range(1, 11)))
            for r in res["rows"]:
                self.assertGreaterEqual(r["score"], 0)
                self.assertLessEqual(r["score"], 100)
                self.assertTrue(0 <= r["other_score"] <= 100)

    def test_filtros(self):
        tech = service.rankings("long", tech_only=True, limit=10)
        self.assertTrue(tech["rows"])
        self.assertTrue(all(r["is_tech"] for r in tech["rows"]))
        self.assertLess(tech["total"], 545 + 100)
        q = service.rankings("long", query="NV", limit=50)
        self.assertTrue(q["rows"])
        for r in q["rows"]:
            self.assertTrue("NV" in r["symbol"] or "NV" in r["name"].upper())
        page = service.rankings("long", limit=5, offset=5)
        self.assertEqual([r["rank"] for r in page["rows"]], [6, 7, 8, 9, 10])


class TestNarrativa(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = service.ensure_loaded()
        cls.verdict = service.verdict("long")

    def test_veredicto(self):
        v = self.verdict
        self.assertEqual(v["horizon"], "long")
        self.assertTrue(v["top"]["symbol"])
        self.assertGreaterEqual(len(v["lead"]), 80)
        self.assertEqual(len(v["runner_ups"]), 5)
        self.assertGreaterEqual(len(v["pillars"]), 3)
        self.assertIn("no constituye asesoría", v["disclaimer"].lower())
        self.assertTrue(v["category_leaders"])
        text = " ".join([v["headline"], v["lead"], v["why_wins"]] + [p.get("text", "") for p in v["pillars"]])
        self.assertNotIn("None", text)
        self.assertNotIn("{", text)
        self.assertNotIn("}", text)

    def test_ficha_completa(self):
        for horizon in ("long", "medium"):
            sym = service.rankings(horizon, limit=1)["rows"][0]["symbol"]
            d = service.detail(sym)
            self.assertEqual(d["symbol"], sym)
            for hz in ("long", "medium"):
                sc = d["scores"][hz]
                self.assertIn("score", sc)
                self.assertTrue(sc["categories"])
                nr = d["narratives"][hz]
                self.assertTrue(nr["summary"])
                self.assertTrue(nr["plain_summary"]["lead"])
                self.assertIsInstance(nr["strengths"], list)
                self.assertIsInstance(nr["weaknesses"], list)
                self.assertTrue(nr["stance"]["label"])
            self.assertIn("chart", d)
            self.assertTrue(d["chart"]["ipo"] or d["chart"]["daily"])
            self.assertTrue(d["disclaimer"])

    def test_resumen_sencillo_en_todo_el_universo(self):
        for horizon in ("long", "medium"):
            for sym in self.engine.order(horizon):
                ps = nar.build_stock_narrative(self.engine, sym, horizon)["plain_summary"]
                self.assertTrue(ps["lead"], sym)
                self.assertGreaterEqual(len(ps["points"]), 3, sym)
                for p in ps["points"]:
                    self.assertTrue(p["label"] and p["text"], sym)
                    self.assertIn(p["tone"], ("good", "neutral", "bad"), sym)
                self.assertTrue(ps["balance"] and ps["decision"], sym)
                self.assertLessEqual(len(ps["watch"]), 3, sym)
                texto = " ".join([ps["lead"], ps["balance"], ps["decision"], ps["note"]]
                                 + [p["text"] for p in ps["points"]] + ps["watch"])
                for malo in ("None", "{", "}", "n/d", "NaN"):
                    self.assertNotIn(malo, texto, sym + " " + horizon)

    def test_resumen_sencillo_sin_datos(self):
        stance = {"label": "Neutral", "tone": "neutral", "rank": 10, "total": 100, "score": 50.0, "percentile": 90.0}
        ps = nar._plain_summary({}, None, stance, [], [], [], "long")
        self.assertTrue(ps["lead"])
        self.assertEqual(ps["points"], [])
        self.assertTrue(ps["decision"])
        self.assertEqual(ps["watch"], [])
        self.assertIn("no es asesoría financiera", ps["note"].lower())

    def test_resumen_sencillo_empresa_sin_beneficios(self):
        m = {"revenue_growth": -12.0, "eps_ttm": -1.5, "operating_margin": -8.0, "volatility_1y": 70.0,
             "spy_volatility_1y": 16.0, "forward_pe": None, "pe": None, "net_cash": -500e6,
             "debt_equity": 2.4, "current_ratio": 0.8, "earnings_date": "Dec 17, 2026"}
        sc = {"categories": [{"key": "valoracion", "label": "Valoración", "score": 12.0}]}
        stance = {"tone": "negative", "rank": 500, "total": 545}
        strengths = [{"key": "historia", "title": "Retorno y consistencia desde IPO", "score": 44.0}]
        weaknesses = [{"key": "calidad", "title": "Calidad y rentabilidad", "score": 11.0},
                      {"key": "valoracion", "title": "Valoración", "score": 12.0}]
        risks = [{"title": "Sin beneficios", "text": "x"}]
        ps = nar._plain_summary(m, sc, stance, strengths, weaknesses, risks, "long")
        texto = " ".join(p["text"] for p in ps["points"])
        self.assertIn("Las ventas están cayendo", texto)
        self.assertIn("pierde dinero", texto)
        self.assertIn("deuda es alta", texto)
        self.assertIn("se mueve mucho", texto)
        self.assertIn("Riesgo detectado: «Sin beneficios»", ps["balance"])
        self.assertIn("poco atractiva", ps["lead"])
        self.assertEqual(nar._parse_date("Dec 17, 2026").isoformat(), "2026-12-17")
        self.assertEqual(nar._parse_date("2027-02-02").isoformat(), "2027-02-02")
        self.assertIsNone(nar._parse_date("pronto"))
        self.assertIsNone(nar._parse_date(None))


class TestAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.sym = service.verdict("long")["top"]["symbol"]

    def test_status_y_rankings(self):
        r = self.client.get("/api/status")
        self.assertEqual(r.status_code, 200)
        d = r.json()
        self.assertGreaterEqual(d["analyzed"], 500)
        self.assertIn("refresh", d)
        r = self.client.get("/api/rankings", params={"horizon": "medium", "limit": 5})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.json()["rows"]), 5)

    def test_veredicto_metodologia_y_ficha(self):
        r = self.client.get("/api/verdict", params={"horizon": "medium"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["top"]["symbol"])
        r = self.client.get("/api/methodology")
        self.assertEqual(r.status_code, 200)
        meth = r.json()
        self.assertEqual(len(meth["horizons"]), 2)
        self.assertGreaterEqual(len(meth["how_it_works"]), 3)
        r = self.client.get("/api/stock/" + self.sym)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["symbol"], self.sym)

    def test_busqueda_local_sin_red(self):
        with mock.patch.object(service, "_remote_search", return_value=[]):
            r = self.client.get("/api/search", params={"q": "NVDA"})
        self.assertEqual(r.status_code, 200)
        res = r.json()["results"]
        self.assertTrue(res)
        self.assertEqual(res[0]["symbol"], "NVDA")
        self.assertTrue(res[0]["analyzed"])

    def test_errores(self):
        self.assertEqual(self.client.get("/api/stock/NOEXISTE123").status_code, 404)
        r = self.client.post("/api/analyze", json={"ticker": "AAAAAAAAAAAAA"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.client.get("/api/rankings", params={"horizon": "invalido"}).status_code, 422)


class TestGrafico(unittest.TestCase):
    """El grafico tiene que llevar los valores de cada dia, no solo el cierre."""

    @classmethod
    def setUpClass(cls):
        cls.simbolo = service.verdict("long")["top"]["symbol"]
        cls.detalle = service.detail(cls.simbolo)

    def test_la_serie_diaria_manda_apertura_y_volumen(self):
        diario = self.detalle["chart"]["daily"]
        for clave in ("t", "c", "a", "h", "l", "o", "v"):
            self.assertIn(clave, diario)
        for clave in ("t", "c", "a", "h", "l", "o", "v"):
            self.assertEqual(len(diario["t"]), len(diario[clave]))
        ultimo = len(diario["t"]) - 1
        self.assertIsNotNone(diario["o"][ultimo])
        self.assertLessEqual(diario["l"][ultimo], diario["c"][ultimo])
        self.assertGreaterEqual(diario["h"][ultimo], diario["c"][ultimo])
        self.assertIsNotNone(diario["v"][ultimo])

    def test_la_serie_desde_ipo_manda_apertura_y_volumen(self):
        ipo = self.detalle["chart"]["ipo"]
        self.assertTrue(ipo)
        for fila in ipo[:5]:
            self.assertIn("o", fila)
            self.assertIn("v", fila)
            self.assertIsNotNone(fila["c"])
            self.assertIsNotNone(fila["h"])
            self.assertIsNotNone(fila["l"])


if __name__ == "__main__":
    unittest.main()
