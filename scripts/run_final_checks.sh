#!/usr/bin/env bash
# The checks that need the guard models, Phoenix or a real model. Run from the
# project root, where the course environment exists.
#
#   bash scripts/run_final_checks.sh                  # free parts only
#   bash scripts/run_final_checks.sh --approve-spend  # also the judge experiment
#                                                     # (capped at $1.50) and the demo
#
# CAP is a project directory that already has .env and .venv. Finished steps are
# skipped, so it is safe to run again after an interruption.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
if [ -z "${CAP:-}" ]; then
  for CAP in /workspace/code/ThirdShotHub-LLMOps-Capstone /workspace/code/starter "$ROOT"; do
    [ -f "$CAP/.env" ] && [ -d "$CAP/.venv" ] && break
  done
fi
PY="$CAP/.venv/bin/python"
[ -f "$CAP/.env" ] || { echo "No project with .env and .venv found"; exit 1; }
"$PY" -c 'import phoenix' >/dev/null 2>&1 || { command -v uv >/dev/null && uv python install 3.11; }
"$PY" -c 'import phoenix' || { echo "The environment at $CAP is not usable"; exit 1; }
export PYTHONPATH="$ROOT"
[ "$CAP" = "$ROOT" ] || { cp "$CAP/.env" "$ROOT/.env"; trap 'rm -f "${ROOT:?}/.env"' EXIT; }
mkdir -p reports/security reports/judge reports/demo

step() { echo "== $(date +%T) $1"; }

if [ ! -f reports/security/privacy_run.json ]; then
  step "trace privacy and streaming (fake model, free)"
  "$PY" scripts/verify_privacy_live.py > reports/security/privacy_run.log 2>&1 \
    || { tail -20 reports/security/privacy_run.log; exit 1; }
fi
if [ ! -f reports/security/injection_run.json ]; then
  step "injection layers (local models, free)"
  "$PY" scripts/injection_evaluation.py > reports/security/injection_run.log 2>&1 \
    || { tail -20 reports/security/injection_run.log; exit 1; }
fi
if [ ! -f reports/judge/scanners.json ]; then
  step "non-judge output checks on the judge cases (free)"
  "$PY" scripts/judge_experiment.py scanners > reports/judge/scanners.log 2>&1 \
    || { tail -20 reports/judge/scanners.log; exit 1; }
fi
if [ ! -f reports/demo/tests.txt ]; then
  step "test suite (free)"
  env -u OPENAI_API_KEY "$PY" -m pytest -q -p no:cacheprovider > reports/demo/tests.txt 2>&1 || true
  tail -1 reports/demo/tests.txt
fi

if [ "${1:-}" = "--approve-spend" ]; then
  step "judge experiment (PAID, capped at \$1.50)"
  export OPENAI_API_KEY="$(grep -E '^OPENAI_API_KEY=' "$CAP/.env" | cut -d= -f2- | tr -d "\"'\r")"
  export OPENAI_BASE_URL="$(grep -E '^OPENAI_BASE_URL=' "$CAP/.env" | cut -d= -f2- | tr -d "\"'\r")"
  "$PY" scripts/judge_experiment.py run --approve-spend
  "$PY" scripts/judge_experiment.py report > /dev/null

  if [ ! -f reports/demo/run_demo.txt ]; then
    step "demo against the real model (PAID, a few cents)"
    [ "$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8080/health)" = 000 ] \
      || { echo "Port 8080 is busy; stop that server first"; exit 1; }
    export CHROMA_PATH=data/chroma_demo COST_LOG_PATH=data/cost_log_demo.jsonl
    export TRACING_BACKEND=phoenix PHOENIX_WORKING_DIR=data/phoenix_demo TRACE_CONTENT=false
    export ALLOW_UNAUTHENTICATED=true PHOENIX_HOST_ROOT_PATH=/proxy/6006
    "$PY" scripts/load_data.py > reports/demo/load.log 2>&1
    # Left running afterwards so the Phoenix UI (port 6006) can be inspected.
    nohup "$PY" -m uvicorn src.gateway.app:app --port 8080 > reports/demo/server.log 2>&1 &
    for _ in $(seq 150); do curl -sf http://127.0.0.1:8080/health >/dev/null && break; sleep 3; done
    "$PY" demo/run_demo.py --base-url http://127.0.0.1:8080 > reports/demo/run_demo.partial
    mv reports/demo/run_demo.partial reports/demo/run_demo.txt
  fi
fi

"$PY" -m zipfile -c "${ZIP:-/workspace/code/final_results.zip}" reports/security reports/judge reports/demo
echo "ALL DONE"
