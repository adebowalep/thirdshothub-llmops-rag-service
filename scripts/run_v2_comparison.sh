#!/usr/bin/env bash
# Paid: three versions x three repetitions on the v2 reserved questions, then RAGAS.
# Answer spend is capped at $0.30 a run ($2.70 in all); RAGAS judge spend is not capped. Safe to re-run: finished steps are skipped.
#
# Layout next to this script (from `git archive` and `git clone`):
#   original/ previous/ hardened/   the code each server runs
#   harness/                        the checkout that asks and scores
# CAP is a project directory that already has .env and .venv.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
if [ -z "${CAP:-}" ]; then
  for CAP in /workspace/code/ThirdShotHub-LLMOps-Capstone /workspace/code/starter; do
    [ -f "$CAP/.env" ] && [ -x "$CAP/.venv/bin/python" ] && break
  done
fi
PY="$CAP/.venv/bin/python"
[ -x "$PY" ] && [ -f "$CAP/.env" ] || { echo "No project with .env and .venv found"; exit 1; }
PORT="${PORT:-8090}"
URL="http://127.0.0.1:$PORT"
OUT="$HERE/results"; mkdir -p "$OUT"
# Identical settings for every version. These override anything in .env.
export PYTHONPATH=. TRACING_BACKEND=none CHROMA_PATH=data/chroma COST_LOG_PATH=data/cost_log.jsonl
export RATE_LIMIT_PER_MINUTE=100000 API_KEYS= ALLOW_UNAUTHENTICATED=false
export MODEL_SIMPLE=gpt-4o-mini MODEL_COMPLEX=gpt-4o MODEL_BUDGET= EMBEDDING_MODEL=text-embedding-3-small
export STRUCTURED_ANSWERS=true COMPLETENESS_CHECK=true JUDGE_FAIL_CLOSED=false
commit_of() { case "$1" in original) echo fcf2b74;; previous) echo 9dd0cf1;; hardened) echo a4de8db;; esac; }

SERVER=""
cleanup() {
  [ -n "$SERVER" ] && kill "$SERVER" 2>/dev/null || true
  rm -f "${HERE:?}"/{original,previous,hardened,harness}/.env
}
trap cleanup EXIT
for d in original previous hardened harness; do cp "$CAP/.env" "$HERE/$d/.env"; done

start_server() {  # $1 = version; empty index, cache and cost log every time
  [ "$(curl -s -o /dev/null -w '%{http_code}' "$URL/health")" = 000 ] || { echo "Port $PORT is busy"; exit 1; }
  cd "${HERE:?}/${1:?}"
  rm -rf "${HERE:?}/${1:?}/data/chroma" "${HERE:?}/${1:?}/data/cost_log.jsonl"
  "$PY" scripts/load_data.py >> "$HERE/load_$1.log" 2>&1
  "$PY" -m uvicorn src.gateway.app:app --host 127.0.0.1 --port "$PORT" >> "$HERE/server_$1.log" 2>&1 &
  SERVER=$!
  for _ in $(seq 120); do curl -sf "$URL/health" >/dev/null && return 0; kill -0 "$SERVER"; sleep 3; done
  echo "$1 did not start; see server_$1.log"; exit 1
}
stop_server() { kill "$SERVER"; wait "$SERVER" 2>/dev/null || true; SERVER=""; }

# Every version must answer before any of the reserved questions is asked.
if [ ! -f "$OUT/.smoke_ok" ]; then
  for v in original previous hardened; do
    echo "== smoke test: $v"
    start_server "$v"
    for q in "Show me paddles under \$100." "What is the weight of the Selkirk AMPED S2?"; do
      code=$(curl -s -o /dev/null -w '%{http_code}' -H 'Content-Type: application/json' \
        -d "{\"question\": \"$q\"}" "$URL/query")
      [ "$code" = 200 ] || { echo "$v smoke test failed with HTTP $code"; exit 1; }
    done
    stop_server
  done
  touch "$OUT/.smoke_ok"
fi

# The order rotates so that no version always runs first.
for step in "1 original" "1 previous" "1 hardened" "2 previous" "2 hardened" "2 original" \
            "3 hardened" "3 original" "3 previous"; do
  read -r r v <<< "$step"
  label="v2_${v}_r${r}"
  if [ ! -f "$OUT/live_$label.json" ]; then
    echo "== $label: asking"
    start_server "$v"
    cd "$HERE/harness"
    "$PY" scripts/eval_harness.py live --base-url "$URL" --label "$label" \
      --dataset data/eval/v2/questions.jsonl --split reserved --server-commit "$(commit_of "$v")" \
      --repeat "$r" --output-dir "$OUT" --max-usd 0.3 --approve-spend > "$HERE/ask_$label.log"
    grep 'Estimated spend\|Stopped' "$HERE/ask_$label.log"
    stop_server
  fi
  if [ ! -f "$OUT/live_${label}_ragas.json" ]; then
    echo "== $label: RAGAS"
    cd "$HERE/harness"
    "$PY" scripts/eval_harness.py ragas "$OUT/live_$label.json" --approve-spend > "$HERE/ragas_$label.log" 2>&1
  fi
done
cd "$OUT" && "$PY" -m zipfile -c "${ZIP:-/workspace/code/v2_results.zip}" live_*.json
echo "ALL DONE"
