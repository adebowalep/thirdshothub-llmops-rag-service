# Recording guide (about 2 minutes 50 seconds)

**No video has been recorded.** This is everything needed to record one. Setup is in
[DEMO_RUNBOOK.md](DEMO_RUNBOOK.md).

## Before pressing record

1. Run the setup in the runbook and send one generated question, so the first request on camera is
   not the slow cold start.
2. Open four tabs: the README at the architecture diagram, the terminal, Phoenix, and
   [the comparison report](../reports/fact_checker/COMPARISON.md).
3. Make the terminal font large (18 pt or more) and clear the screen and history. Close anything
   showing `.env`, keys, email or your name.
4. Recorder: on macOS press Shift+Cmd+5, choose "Record Selected Portion" around the browser window,
   and pick your microphone under Options. Press Stop in the menu bar when done.

## Scenes, in order

### 1. What it is (0:00–0:15)

- **Show:** README architecture diagram.
- **Say:** "This is a question-answering service for a fictional pickleball shop, built on a Udacity
  starter. I added exact catalog queries, safety controls, tracing, evaluation, and a check of the
  model's claims against the product records."

### 2. A question that needs no model (0:15–0:35)

```bash
python demo/run_demo.py --only 1
```

- **Show:** the answer to "Which paddles cost less than $150?", with `model=catalog`, `cost_usd=0.0`.
- **Say:** "Lists like this come straight from the catalog. No model call, no cost, nothing to invent."

### 3. A comparison that does need one (0:35–1:00)

```bash
python demo/run_demo.py --only 2
```

- **Show:** the answer, the model name, cost, sources and trace id.
- **Say:** "A descriptive comparison goes through retrieval and a routed model, and returns its
  sources."

### 4. Catching a wrong answer (1:00–1:30)

```bash
python demo/fact_check_scene.py
```

- **Show:** the recorded answer ("there are no paddles… over 8.35 oz", next to an 8.4 oz paddle),
  then `CONTRADICTED`, the catalog evidence, and the corrected output.
- **Say:** "This is a real answer my service gave in an earlier test. The AI judge passed it. Code
  that compares claims with product records catches it. This replays the recorded answer; it is not
  a new model call."

### 5. The catalog changes while it runs (1:30–1:50)

```bash
python demo/run_demo.py --only 3
```

- **Show:** the cheapest ball before, after adding a demo product, and after deleting it.
- **Say:** "Dropping in a file updates the answers without a restart."

### 6. A prompt injection (1:50–2:00)

```bash
python demo/run_demo.py --only 4
```

- **Show:** the refusal and `blocked_by`.
- **Say:** "This direct attempt is refused before any model call. The filters do not catch every
  attack."

### 7. The trace (2:00–2:25)

- **Show:** in Phoenix, the trace whose id scene 3 printed. Open the spans, including
  `output_guard.fact_check`, then the attributes.
- **Say:** "Each stage has its latency, model, tokens and cost. The question and answer text are
  deliberately not stored."

### 8. What was measured (2:25–2:50)

- **Show:** the comparison report, sections 2, 3, 4 and "What this does not show".
- **Say:** "On 107 prepared answers the checker blocked 47 of 54 false ones and no correct ones, and
  left the rest to the judge. With the judge added, false answers let through fell from 17% to 2%. I
  wrote those cases myself. On 314 recorded live answers it would have withheld 19, all with real errors.
  It only checks facts in the catalog."

Read the numbers from the report on the day; if they differ from this script, the report wins.

## Do not say

- "Production-ready", "prevents hallucinations" or "secure against prompt injection".
- "Cheaper" or "faster" without the sample size and date from the documentation.
- That the labels or results were independently reviewed.

## Thumbnail

1280 × 720 PNG, under 2 MB. Left: the title "Catching a confident wrong answer". Right: a real
screenshot of scene 4 showing `CONTRADICTED`. Plain background, no generated images.

## After recording

Watch it once for keys and personal data. Upload it, then add one line under the README overview:

```markdown
**[▶ Watch the 3-minute demo](VIDEO_URL)**
```

and delete the "no video" sentence under Limitations. Do not host the service itself publicly
([licensing](../docs/LICENSING.md)).
