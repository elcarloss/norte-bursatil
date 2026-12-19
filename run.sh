#!/usr/bin/env bash
# Norte Bursatil: arranque local, ingesta y pruebas.
set -euo pipefail
cd "$(dirname "$0")"

HOST="${HOST:-127.0.0.1}"
PORT="${PORT:-8095}"
WORKERS="${WORKERS:-6}"

case "${1:-serve}" in
  serve)
    count=$(ls data/cache/*.json 2>/dev/null | wc -l || true)
    if [ "$count" -lt 50 ]; then
      echo "Cache vacia: descargando datos iniciales (puede tardar ~2 minutos)..."
      python3 -m app.ingest --all --workers "$WORKERS"
    fi
    echo "Norte Bursatil disponible en http://${HOST}:${PORT}/"
    exec python3 -m uvicorn app.main:app --host "$HOST" --port "$PORT"
    ;;
  ingest)
    shift || true
    exec python3 -m app.ingest --all --workers "$WORKERS" "$@"
    ;;
  test)
    exec python3 -m unittest discover -s tests -v
    ;;
  *)
    echo "Uso: ./run.sh [serve|ingest|test]"
    exit 1
    ;;
esac
