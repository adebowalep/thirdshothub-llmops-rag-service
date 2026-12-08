# Demo runbook

For narration and screen recording see [RECORDING_GUIDE.md](RECORDING_GUIDE.md).

Run this where the project already has its environment and key, such as the course workspace. It
needs no GPU. Do not host it publicly: see [licensing](../docs/LICENSING.md).

## Prepare

```bash
make setup
```

```bash
make load-data
```

```bash
make serve
```

Leave the server running and open a second terminal. Phoenix is at `http://localhost:6006` (in the
Udacity workspace start the server with `make serve-proxy`).

## Run

Scenarios 1 and 4 call no model:

```bash
python demo/run_demo.py --only 1 4
```

Everything, including one paid model answer (scenario 2) and the embeddings used by ingestion:

```bash
python demo/run_demo.py
```

Scenario 3 asks a catalog question before and after, so it costs only the two embedding calls.

| Scenario | Check |
|---|---|
| 1 Exact catalog query | `model=catalog`, `cost_usd=0.0`, product sources listed |
| 2 Generated answer | A `gpt-4o` or `gpt-4o-mini` model, non-zero cost, a 32-character `trace_id` |
| 3 Ingestion | The demo ball appears as cheapest, then disappears after the delete |
| 4 Guardrail | Refusal text and `blocked_by=prompt_injection: ...` |

## Fact-check scene

No key, server or spend needed:

```bash
python demo/fact_check_scene.py
```

It runs the real checker on a wrong answer recorded in `reports/v2`. Check: two `CONTRADICTED`
lines, `blocked_by: catalog_contradiction: false_denial`, and a correction naming the 8.4 oz paddle.

## Scenario 5: observability

In Phoenix, open the trace whose id scenario 2 printed. Expect the stage spans (`retrieval`,
`generation`, `output_guard.fact_check`, `output_guard.hallucination` and others) with durations, `llm.model_name`, token counts
and `rag.cost_usd`.

Then confirm the policy: no span should have `input.value`, `output.value` or message attributes.
**If any text appears, stop recording and report it.** The
[verification](../reports/security/PHOENIX_PRIVACY_VERIFICATION.md) found none with invented values.
The first generated request in a fresh process was slow (18 s); send one before recording.

## Scenario 6: evaluation

```bash
make test
```

```bash
make eval-offline
```

```bash
python scripts/injection_report.py
```

These three cost nothing and use no model. Live evaluation is paid and described in
[EVALUATION.md](../docs/EVALUATION.md).

## Scenario 7: streaming modes

No API spend: a fake model answers with invented personal values.

```bash
python scripts/verify_privacy_live.py
```

Show the two "what the caller received" tables: when the judge rejects or fails, interactive mode has
already sent the text and strict mode sends none.

## Screenshots

Save real captures under `docs/assets/demo/`. Check each one for keys and personal data first.

## Clean up

Stop the server with Ctrl+C. If scenario 3 was interrupted, drop this file into `data/inbox/`:

```json
{"action": "delete", "product_id": "prod_demo_lantern"}
```
