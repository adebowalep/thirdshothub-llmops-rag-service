# Udacity workspace runbook

Run the stages in order. Commands are run from the project root, the folder
that contains `Makefile`. Expected API spend for one clean pass is a few
dollars at most; the Vocareum key has a $10 lifetime cap, so run the
evaluations (Stage I) once.

## Stage A — Transfer the project

1. Upload `ThirdShotHub-LLMOps-Udacity-Ready.zip` into the workspace.
2. Extract and enter the folder (the ZIP holds exactly one top-level folder):

```bash
unzip ThirdShotHub-LLMOps-Udacity-Ready.zip
```

```bash
cd ThirdShotHub-LLMOps-Capstone
```

```bash
ls Makefile src tests data
```

3. Start version control (needed for the branch and commit SHA):

```bash
git init && git checkout -b capstone && git add -A && git commit -m "ThirdShotHub LLMOps capstone: implementation"
```

If git asks who you are, set `git config user.name` and `git config user.email`.

## Stage B — Configure credentials

```bash
cp .env.example .env
```

Open `.env` in the workspace editor and set `OPENAI_API_KEY` to the `voc-...`
key from the course resources panel. Leave
`OPENAI_BASE_URL=https://openai.vocareum.com/v1`. Do not `cat` the file or
paste the key anywhere else. Run `cp` only once: it overwrites your edits.

## Stage C — Install dependencies

```bash
make setup
```

```bash
make install-guardrails-models
```

The second command downloads several hundred MB of models into the workspace.
Without it the first request stalls while they download.

## Stage D — Populate the vector database

```bash
make load-data
```

Expect `35 chunks upserted`.

## Stage E — Start the service (terminal A)

```bash
make clear-cache
```

```bash
make serve-proxy
```

Browser URLs: `https://<workspace-host>/proxy/8080/docs` (API) and
`https://<workspace-host>/proxy/6006/` (Phoenix). Commands in the workspace
terminal use `http://localhost:8080` directly.

## Stage F — Tests (terminal B)

```bash
make test
```

```bash
make verify
```

Need: at least 195 passed, and `0 failed`. If anything fails, stop and fix it
before spending API budget.

## Stage G — Collect API evidence

With the server from Stage E still running:

```bash
make evidence
```

This covers deliverables 1, 2 (structured response), 3, 4, 6, 7, 8 and 9 and
prints PASS / REVIEW / FAIL for each. Read every REVIEW and FAIL:

| Result | What to do |
|---|---|
| `d3_routing` REVIEW, "cache hit" | Stop server, `make clear-cache`, restart, `uv run python migration/collect_evidence.py --only routing` |
| `d3_routing` REVIEW, "(blocked)" | The hallucination judge rejected that answer. Re-run `--only routing` after clearing the cache |
| `d6_guardrails` REVIEW | Open `evidence/sections/d6.md`. A legitimate question blocked by `risk_score=` is the DeBERTa model, not the new regex: report it as a false positive or rephrase that question in `migration/collect_evidence.py` |
| `d7_traces` FAIL | See Stage J |

## Stage H — Ingestion demonstration

`make evidence` already did this. To repeat it alone (server running):

```bash
make evidence-ingest
```

By hand instead:

```bash
cp data/inbox-demo/*.json data/inbox/
```

```bash
ls data/inbox/failed/ && cat data/inbox/failed/*.error.txt
```

A file already in `data/inbox/` is not re-processed by copying over it; delete
it first.

## Stage I — RAGAS evaluation

Takes about 12 minutes, then about 75 minutes for the sweep. `TimeoutError`
warnings are retried automatically.

```bash
make eval
```

```bash
make eval-report
```

```bash
make eval-topk-sweep
```

Results land in `reports/`. If a metric shows many missing values, re-run that
step once. `make eval-gate` later checks a new `make eval` against the floors.

## Stage J — Tracing evidence

```bash
make show-traces
```

The output must contain a "Stage breakdown" table and a "Slowest step" line.
`make evidence` saved the same thing to `evidence/trace_summary.md`. Optional:
open Phoenix, pick project **llm-ops-capstone**, expand a `query_request`
trace and screenshot it as `evidence/phoenix_trace.png`.

If the export finds no traces, check `TRACING_BACKEND=phoenix` in `.env` and
that the server was started after that setting.

## Stage K — Cost evidence

1. Open `https://<workspace-host>/proxy/8080/cost-dashboard`, screenshot it and
   save it as `evidence/cost_dashboard.png`.
2. Refresh the captured section so it includes the screenshot:

```bash
uv run python migration/collect_evidence.py --only cost
```

```bash
make cost-report
```

Only if the log has fewer than 50 entries: `make seed-cost-log`. Seeded rows
are marked `"synthetic": true` and reported separately.

### Optional stand-out experiments

Cache (stop the server, `make clear-cache`, restart it first):

```bash
make cache-experiment
```

```bash
make ttft
```

```bash
make cost-projection
```

Third routing tier. First confirm the endpoint serves the model:

```bash
uv run python -c "from openai import OpenAI; from src.config import settings as s; print(OpenAI(api_key=s.openai_api_key, base_url=s.openai_base_url).chat.completions.create(model='gpt-4.1-nano', messages=[{'role':'user','content':'hi'}], max_tokens=1).model)"
```

If that errors, leave the tier off. If it works, add
`MODEL_BUDGET=gpt-4.1-nano` to `.env`, restart, ask one question per tier and
paste the three responses under "Third Routing Tier" in `WRITEUP.md`.

## Stage L — Final submission

1. Fill the writeup from the captured files:

```bash
make writeup
```

2. Open `WRITEUP.md`. Read each evidence block, then replace every remaining
   `PENDING UDACITY EXECUTION` line with your own conclusion. Check that the
   written analysis matches the numbers.
3. Check everything:

```bash
uv run python migration/preflight.py --strict
```

   Optional experiments you skipped stay PENDING; delete their blocks from the
   appendix if you want a clean run.
4. Trim and commit (the log and `.env` are git-ignored; add only the log):

```bash
tail -n 200 data/cost_log.jsonl > data/cost_log.trim && mv data/cost_log.trim data/cost_log.jsonl
```

```bash
git add -A && git add -f data/cost_log.jsonl && git commit -m "Add execution evidence and writeup"
```

```bash
git ls-files .env
```

(must print nothing)

```bash
git rev-parse --abbrev-ref HEAD && git rev-parse HEAD
```

5. Put that branch name and commit SHA in your submission notes. Push to your
   own repository, or build an archive:

```bash
uv run python migration/package.py --include-cost-log
```
