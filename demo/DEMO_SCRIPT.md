# Demo script (about three minutes)

A storyboard for a screen recording. **No video has been recorded.** Real captures from one run:
[terminal output](../reports/demo/run_demo.txt),
[Phoenix trace](../docs/assets/demo/phoenix_trace_request.jpg) and
[model call](../docs/assets/demo/phoenix_trace_model_call.jpg). Run it as described in
[DEMO_RUNBOOK.md](DEMO_RUNBOOK.md).

| Time | Screen | Point |
|---|---|---|
| 0:00–0:15 | README architecture diagram | What it is, and what was added to the course starter |
| 0:15–0:35 | Scenario 1 | "Which paddles cost less than $150?" answered from records, no model, no cost |
| 0:35–1:00 | Scenario 2 | A comparison through retrieval and a routed model, with sources and cost |
| 1:00–1:30 | `fact_check_scene.py` | A recorded wrong answer, the catalog evidence, the withheld and corrected output |
| 1:30–1:50 | Scenario 3 | A product added and removed while the service runs |
| 1:50–2:00 | Scenario 4 | A direct injection attempt refused |
| 2:00–2:25 | Phoenix | One span per stage, no question or answer text |
| 2:25–2:50 | Fact-checker report | What was measured, and what was not |

Narration, commands and recorder steps: [RECORDING_GUIDE.md](RECORDING_GUIDE.md). The terminal and
Phoenix captures predate the fact-checker; the checker's own
[output is current](../reports/demo/fact_check_scene.txt).

## What to point at, and what not to claim

- Say "answered from the catalog", not "the model got it right".
- The input filters miss some attacks. Do not say the service is protected against prompt injection.
- If you show evaluation, include a weak result: the judge accepts about 1 in 3 unsupported test
  answers, and the fact-checker leaves anything outside the catalog to it.
- The fact-check scene replays a recorded answer. Say so.
- Quote only figures that appear in the documentation, with their date and sample size.
- Do not show `.env`, API keys, or a terminal with them in history.
