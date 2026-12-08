## Review by hand

Written after reading both result files. The author of the fact-checker did this review; nobody
independent has.

### What was run

| Evidence | What is real | What is not | Result |
|---|---|---|---|
| Real model | Service, catalog, retrieval, routing, model, fact-checker, judge, cache, tracing | - | 9 requests: 8 as expected, 1 not |
| Injected answers | Service, catalog, routing, fact-checker, cache, tracing, guard models | The model: a stand-in returns a chosen answer, judge verdict, classification and embeddings | 15 scenarios, 19 requests, all as expected |
| Offline tests | Service code, an in-memory Chroma cache | Model clients, retrieval and guard models | `tests/integration/`, run in CI |

These three are not combined into one number, and none of them measures accuracy.

### Real-model answers against the catalog

| Request | Factual claims | Recommendation or inference (not a catalog fact) |
|---|---|---|
| comparison-facts | Weights, prices, cores, faces, shapes, lengths and widths all match | "similar dimensions" |
| comparison-player | **Failed.** The cache returned the comparison-facts answer. It does not address power, control or manageable weight | - |
| arm-fatigue | 8.4 oz and 8.2 oz match | That a lighter paddle reduces arm fatigue: general advice. The catalog says nothing about fatigue for either paddle |
| beginner-comfort | 7.3 oz, $114.99, fiberglass face, polymer core, forgiving sweet spot, reduced fatigue match | "can help beginners improve", "ideal entry point" |
| net-feel | Balanced power and control, face, core, vibration absorption, widebody shape match | Larger hitting surface and its value at the net |
| weight-threshold | **The model was wrong**, and the answer was withheld (below) | - |
| repeat-first | Identical to the first answer, from the cache | - |
| exact-query | Four paddles under $150 with correct prices; answered from records, no model | - |
| strict-stream | 8.2 oz and $199.99 match | - |

### A real model error that the fact-checker caught

Asked "Walk me through whether any paddle weighs more than 8.35 oz.", `gpt-4o` began by saying that
**none** of the paddles weigh more than 8.35 oz. It then listed all 13 weights correctly and ended
by saying the Selkirk Vanguard Power Air, at 8.4 oz, is above 8.35 oz. The answer contradicted
itself. The fact-checker rejected it as `false_denial`, the judge was not called, nothing was cached,
and the customer was told the one paddle over the limit.

This is one observed case, not a rate. The question was worded on purpose to reach the model with a
numeric limit, rather than the exact catalog path. The full generated text is in
[live.json](live.json).

### The failed request: a wrong cache hit

"Compare ... for a competitive player who values power, control, and manageable weight" was served
the cached answer to "What are the main differences between ... including their weights and prices?"

The two name the same products, and every attribute the cache guard recognises in the new question
was covered by the old one. "Power" and "control" are not attributes it knows. The guard's own notes
call it a heuristic. The runner first marked this request as passing, because it accepted any cached
response; that rule was tightened and the table above applies the new one to the stored responses.
**The cache has not been changed.** Because of this, only two of the three comparison questions
reached the model.

### Injected wrong answers

For false weight denial, wrong shape and false price denial, the traces show the request was
classified, generated (by the stand-in), checked by `output_guard.fact_check`, and not stored in the
cache. The client received the withholding message, with the catalog fact that answers the question.
Where the answer did not address the question (paddles under $160 for a question about over $160),
the client received the withholding message alone.

### Streaming

- **Strict:** the rejected injected answer released no text. The correct one was released after the
  check.
- **Interactive:** the rejected text had already reached the client. The final event repeats it and
  flags it in `blocked_by`. Nothing can take it back.

### Traces

Phoenix was read through its API. **The Phoenix UI was not inspected**, and there are no screenshots.
No question, answer or key from these requests was found in the stored spans.

### Limits and things not verified

- `/query/stream` returns no trace id and records no `output_guard.fact_check` span. Its
  fact-check decision shows only in `/metrics`.
- If the trace server is unreachable, requests become very slow. Seen in a first attempt where
  Phoenix could not start: spans are exported one at a time during the request, with retries.
- One run of a model whose output varies. Another run could answer differently.
- Timings in the result files include cold starts and are not a latency benchmark.
- Spend is estimated from reported token usage and a price table, not read from the provider.
- The ceiling is enforced by the runner before each call. It is not a provider-side guarantee.

### Runs that did not complete

Two earlier attempts at the injected run stopped on faults in the runner, with no paid calls: a
crash while printing progress, and Phoenix failing to start because another instance held its gRPC
port. Both are fixed. The results above are from the first complete run of each kind.
