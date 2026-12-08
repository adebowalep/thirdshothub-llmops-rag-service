# Trace privacy and streaming verification

Run in the course workspace with Phoenix 13.21.0, the real OpenAI SDK and its instrumentation, the
real guard models and a **fake model server**. Free. It says nothing about answer quality.
Raw record: [privacy_run.md](privacy_run.md), [privacy_run.json](privacy_run.json).

## Four levels of evidence

| Level | What it shows | Status |
|---|---|---|
| 1. Unit tests | The span filter drops content, with invented values | Passing (`tests/security/`) |
| 2. OpenTelemetry export | Spans from the SDK, read from an in-memory exporter | Passing |
| 3. Running Phoenix | Values read back through Phoenix's own API after real requests | Verified, below |
| 4. Phoenix screen | A person-visible trace inspected in the browser | Inspected for one real-model trace |

## Level 3: six invented values, twelve requests per launch

Email, phone, IBAN, postal address, API key and person name.

| Launch | Spans in Phoenix | Values found in Phoenix | Values found in server log |
|---|---|---|---|
| Interactive streaming (default) | 127 | none | none |
| Strict streaming | 127 | none | none |
| Control: span filter and hide settings off | 127 | all six | none |

The control matters: without a visible leak there, a clean result would only mean the check could
not see. The requests included judge rejection, judge failure, an unreadable verdict, a provider
error and a stream cut off midway.

**Conditions.** The input injection check was switched off in all three launches. With it on, the
classifier blocked all twelve requests (risk score 1.000) before any model was called. Those messages
carried personal data and test tags; which of the two triggered it was not isolated. It may be a
false positive on messages containing personal details.

**Two earlier attempts did not count.** The first read the wrong database: embedded Phoenix keeps it
in a temporary directory whatever `PHOENIX_WORKING_DIR` says, so even the control showed nothing. The
second was blocked by the classifier. The script now reads Phoenix's API and reports `INVALID` if the
control shows no leak. The valid run used a launch wrapper typed in the workspace; the committed
script was then updated to match it and has not been re-run in that form.

## Level 4: the screen

One request from the demo against the real model (scenario 2, 18.3 s):

![Phoenix trace of a request](../../docs/assets/demo/phoenix_trace_request.jpg)

![Phoenix model call](../../docs/assets/demo/phoenix_trace_model_call.jpg)

Stages, timings, models and token counts are shown. The input and output columns are empty; the
request span carries only `rag.prompt_version` and `guard.decision`. This is one trace, inspected by
Claude through the browser, not an audit of every screen or by an independent reviewer.

## What the caller receives while streaming

The fake model answered with all six values.

| Case | Interactive (default) | Strict (`STREAM_BUFFER_UNTIL_CHECKED=true`) |
|---|---|---|
| Answer passes the checks | Address, name and key reached the caller | Same: it passed |
| Judge rejects | Text already sent, then flagged | Nothing sent |
| Judge call fails | Text sent, not flagged | Nothing sent |
| Judge reply unreadable | Text sent, not flagged | Nothing sent |
| Provider error | Nothing sent | Nothing sent |
| Stream cut off | Partial text sent | Nothing sent |

Email, phone and IBAN were redacted in every case.

- **The key passed through in this run.** Redaction of `sk-`, GitHub and AWS key formats was added
  afterwards and is covered by unit tests only.
- **Names and postal addresses in answers are still not redacted**, in either mode. Strict mode
  checks support, not personal data.
- **Interactive mode is not as safe as strict mode.** A rejected answer has already been read.
- Strict mode gives up the streaming benefit: nothing arrives until generation and checks finish.
  Time to first token was not measured. For scale, one non-streaming generated request took 18.3 s,
  of which generation was 3.3 s; one trace is not a latency estimate.

To repeat (needs the guard models and Phoenix, no API spend):

```bash
python scripts/verify_privacy_live.py
```
