# Demo script (two to three minutes)

A storyboard for a screen recording. **No video has been recorded.** Real captures from one run:
[terminal output](../reports/demo/run_demo.txt),
[Phoenix trace](../docs/assets/demo/phoenix_trace_request.jpg) and
[model call](../docs/assets/demo/phoenix_trace_model_call.jpg). Run it as described in
[DEMO_RUNBOOK.md](DEMO_RUNBOOK.md).

| Time | Screen | Say |
|---|---|---|
| 0:00–0:15 | README architecture diagram | A product question-answering service for a fictional pickleball shop, built on a Udacity starter. I added the catalog query path, safety controls, tracing policy and evaluation. |
| 0:15–0:40 | Terminal: scenario 1 | Lists and superlatives are answered from catalog records. The model field says `catalog`, the cost is zero, and the sources show what was compared. |
| 0:40–1:05 | Terminal: scenario 2 | A descriptive comparison goes through retrieval and a routed model. It returns sources, cost and a trace id. |
| 1:05–1:30 | Terminal: scenario 3 | I drop a synthetic product file into the inbox, it becomes the cheapest ball, and a delete event removes it. |
| 1:30–1:45 | Terminal: scenario 4 | A direct injection attempt is refused before any model call, with `blocked_by` set. This layer does not catch every attack. |
| 1:45–2:20 | Phoenix: the scenario 2 trace | One span per stage with latency, model, tokens and cost. Open the attributes: there is no question or answer text. |
| 2:20–2:45 | Terminal: `make test`, then docs/EVALUATION.md | The tests use fakes and check logic. Model quality comes from separate live runs, with their limits written next to them. |

## What to point at, and what not to claim

- Say "answered from the catalog", not "the model got it right".
- The input filters miss some attacks. Do not say the service is protected against prompt injection.
- If you show evaluation, include a weak result: the judge accepts about 1 in 3 unsupported test
  answers.
- Quote only figures that appear in the documentation, with their date and sample size.
- Do not show `.env`, API keys, or a terminal with them in history.
