"""Ingesta y cache en disco de los datos crudos por simbolo."""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import threading
import time
from pathlib import Path
from typing import Any, Callable

from . import config, dataprovider as dp
from .universe import load_universe


def cache_path(symbol: str) -> Path:
    return config.CACHE_DIR / (symbol.upper().replace("/", "_") + ".json")


def load_raw(symbol: str) -> dict | None:
    p = cache_path(symbol)
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def save_raw(symbol: str, data: dict) -> None:
    config.CACHE_DIR.mkdir(parents=True, exist_ok=True)
    p = cache_path(symbol)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(p)


def _age(iso: str | None) -> float:
    if not iso:
        return 1e12
    try:
        from datetime import datetime, timezone
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - dt).total_seconds()
    except Exception:
        return 1e12


def _fresh(entry: dict | None, ttl: int) -> bool:
    return bool(entry) and _age(entry.get("fetched_at")) < ttl


def fetch_symbol(symbol: str, force: bool = False) -> dict:
    """Actualiza el cache de un simbolo respetando TTL. Devuelve el registro crudo."""
    symbol = symbol.upper()
    old = load_raw(symbol) or {}
    rec: dict[str, Any] = {
        "symbol": symbol,
        "fetched_at": dp.now_iso(),
        "overview": old.get("overview"),
        "stats": old.get("stats"),
        "history": old.get("history"),
        "ipo_history": old.get("ipo_history"),
        "components": dict(old.get("components") or {}),
        "errors": {},
    }
    comps = rec["components"]
    jobs = [
        ("overview", "overview", dp.fetch_overview, config.TTL_OVERVIEW),
        ("stats", "stats", dp.fetch_statistics, config.TTL_STATS),
        ("history", "history", dp.fetch_history_5y, config.TTL_HISTORY),
        ("ipo", "ipo_history", dp.fetch_ipo_history, config.TTL_IPO),
    ]
    for name, field, fn, ttl in jobs:
        if not force and _fresh(comps.get(name), ttl) and rec.get(field) is not None:
            continue
        try:
            value = fn(symbol)
            rec[field] = value
            comps[name] = {"fetched_at": dp.now_iso(), "ok": True}
        except Exception as exc:
            rec["errors"][name] = str(exc)[:300]
            comps[name] = {"fetched_at": dp.now_iso(), "ok": False, "error": str(exc)[:200]}
    if rec.get("stats"):
        rec["stats"].pop("_raw_stats", None)
    rec["fetched_at"] = dp.now_iso()
    # No guardar registros completamente vacios
    if rec.get("overview") or rec.get("history") or old:
        save_raw(symbol, rec)
    return rec


def fetch_benchmark(force: bool = False) -> dict:
    if not force and config.BENCHMARK_FILE.exists():
        try:
            old = json.loads(config.BENCHMARK_FILE.read_text(encoding="utf-8"))
            if _age(old.get("as_of")) < config.TTL_BENCHMARK and old.get("ret_1y") is not None:
                return old
        except Exception:
            pass
    try:
        bm = dp.fetch_benchmark()
    except Exception:
        if config.BENCHMARK_FILE.exists():
            try:
                return json.loads(config.BENCHMARK_FILE.read_text(encoding="utf-8"))
            except Exception:
                pass
        bm = {"symbol": "SPY", "as_of": dp.now_iso()}
    config.CACHE_DIR.mkdir(parents=True, exist_ok=True)
    config.BENCHMARK_FILE.write_text(json.dumps(bm, ensure_ascii=False, indent=1), encoding="utf-8")
    return bm


def fetch_many(symbols: list[str], force: bool = False, workers: int = 6,
               progress: Callable[[int, int, str], None] | None = None) -> dict[str, str]:
    """Descarga varios simbolos en paralelo. Devuelve {symbol: 'ok'|'error'}."""
    results: dict[str, str] = {}
    total = len(symbols)
    done = 0
    lock = threading.Lock()

    def work(sym: str) -> tuple[str, str]:
        try:
            rec = fetch_symbol(sym, force=force)
            if rec.get("overview") is None and rec.get("history") is None:
                return sym, "error"
            return sym, "ok"
        except Exception:
            return sym, "error"

    with cf.ThreadPoolExecutor(max_workers=workers) as ex:
        futures = {ex.submit(work, s): s for s in symbols}
        for fut in cf.as_completed(futures):
            sym, status = fut.result()
            with lock:
                results[sym] = status
                done += 1
                if progress:
                    progress(done, total, sym)
    return results


def main() -> None:
    ap = argparse.ArgumentParser(description="Ingesta de datos de acciones")
    ap.add_argument("--all", action="store_true", help="todo el universo")
    ap.add_argument("--tickers", default="", help="lista separada por comas")
    ap.add_argument("--force", action="store_true", help="ignorar TTL y recargar todo")
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()

    if args.tickers:
        symbols = [s.strip().upper() for s in args.tickers.split(",") if s.strip()]
    elif args.all:
        symbols = [x["symbol"] for x in load_universe()]
    else:
        ap.error("Indica --all o --tickers")

    t0 = time.time()

    def progress(done: int, total: int, sym: str) -> None:
        if done == total or done % 10 == 0:
            elapsed = time.time() - t0
            rate = done / elapsed if elapsed > 0 else 0
            eta = (total - done) / rate if rate > 0 else 0
            print(f"[{done}/{total}] {sym} ok={done - errors['n']} err={errors['n']} ({rate:.1f}/s, ETA {eta:.0f}s)", flush=True)

    errors = {"n": 0}

    def wrapped(done: int, total: int, sym: str) -> None:
        progress(done, total, sym)

    results = fetch_many(symbols, force=args.force, workers=args.workers, progress=wrapped)
    bad = [s for s, st in results.items() if st != "ok"]
    bm = fetch_benchmark(force=args.force)
    print(f"Listo en {time.time() - t0:.1f}s: {len(symbols) - len(bad)} ok, {len(bad)} con error")
    if bad:
        print("Con error:", ", ".join(bad[:80]))
    print("Benchmark:", {k: bm.get(k) for k in ("ret_1y", "volatility_1y", "ret_3y", "ret_5y")})


if __name__ == "__main__":
    main()
