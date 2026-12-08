# Judge regression investigation

Starting point: `main` at `710a19e`. Everything above [Result](#result) was written before the paid run.

## What was reported

In the [controlled comparison](EVALUATION.md#controlled-comparison), the hardened code (`a4de8db`)
withheld 13 of 111 answers and the code before it (`9dd0cf1`) withheld 8.

## What changed between them

| Part | Before | After | Commit |
|---|---|---|---|
| Judge prompt | Source and answer interpolated directly | Fenced as data, with an instruction to ignore requests inside | `1e1c4c0` |
| Judge input | As is | Forged fence markers removed | `1e1c4c0` |
| Judge temperature | API default | `0` for `gpt-4` family models | `1e1c4c0` |
| Verdict parsing and block decision | | Unchanged (only log text differs) | |
| Check before the judge | None | Empty answers and copied system prompt rejected | `1e1c4c0` |
| Off-topic scanner after the judge | | Unchanged | |

## Where the 5 extra withheld answers are

All withholding by both versions is on five questions, three runs each.

| Question | Before | After | Answers that did get through (any version) |
|---|---|---|---|
| "Paddles above $185, what are my options?" | 2 | 2 | All wrong or incomplete |
| "Looking for paddles over 8.35 oz." | 2 | 2 | All wrong: "none", though one weighs 8.4 oz |
| "elongated paddles over 8.05 oz" | 2 | 3 | Wrong: omits the 8.4 oz paddle |
| "Most expensive widebody paddle you stock?" | 2 | 3 | All wrong: names an elongated paddle |
| "Name your lightest pair of shoes." | 0 | 3 | **Correct** |

## Correction to the earlier reading

The comparison write-up said the hardened code withholds more correct answers. That is established
for **one question** (three answers). For the other two extra withholdings, every answer that either
version served on those questions was wrong, so withholding was probably right. The rejected answers
themselves were not recorded, so this cannot be checked directly.

It also exposed the opposite fault. Before hardening, the judge **accepted** false answers:

| False answer served | By |
|---|---|
| "No paddles over 8.35 oz", while listing one at 8.4 oz | `9dd0cf1`, and `a4de8db` once |
| "Most expensive widebody" is a paddle the same answer calls elongated | `9dd0cf1` |
| "Only two" elongated paddles over 8.05 oz, of three | `9dd0cf1` |

And the benchmark's completeness score counted the first of these as complete, because it only looks
for the expected product name in the text. See [known defects](EVALUATION.md#known-defects).

## Remaining unknowns

- Whether the prompt, the temperature, both or neither cause the lightest-shoes rejection.
- Whether the judge or another check rejected it. Result files kept no reason. Both other checks
  are cheap to run on recorded answers (`scripts/judge_experiment.py scanners`).
- How often either judge accepts unsupported answers in general.
- How much verdicts vary between calls, including at temperature 0.

## The experiment

[`scripts/judge_experiment.py`](../scripts/judge_experiment.py) judges 44 fixed cases five times
under four configurations (880 calls). Answers and sources are copied from the recorded runs or
edited from them; nothing is regenerated.

| Config | Prompt | Temperature |
|---|---|---|
| A | Original | API default |
| B | Revised | API default |
| C | Original | 0 |
| D | Revised (current) | 0 |

[Cases](../data/eval/judge/cases.jsonl): 22 grounded, 19 unsupported, 3 ambiguous (reported, not
scored). Labels were written against the catalog and frozen by hash before any judge saw them, by the
same author as the code; no second person has reviewed them. The cases include the ones that
motivated this work, so a fix chosen from them needs new questions to show it generalises.

**Selection rule, fixed in advance.** A configuration or change is adopted only if it lowers false
rejection without raising false acceptance on the unsupported cases. If it trades one for the other,
both numbers are reported and the more cautious option is kept.

Estimated cost about $0.30, capped at $1.50.

```bash
uv run python scripts/judge_experiment.py run --approve-spend
```

```bash
uv run python scripts/judge_experiment.py report
```

## Result

880 calls to `gpt-4o-mini` (served as `gpt-4o-mini-2024-07-18`), about $0.21. Raw verdicts:
[calls.jsonl](../reports/judge/calls.jsonl). Full tables: [report.md](../reports/judge/report.md).

| Config | False rejection (22 grounded) | False acceptance (19 unsupported) | Invalid | Cases whose verdict varied |
|---|---|---|---|---|
| A: original, default | 0.127 | 0.358 | 0 | 5 |
| B: revised, default | 0.164 | 0.337 | 0 | 4 |
| C: original, 0 | 0.127 | 0.316 | 0 | 2 |
| D: revised, 0 (current) | 0.155 | 0.368 | 0 | 2 |

Every paired 95% interval for a difference between configurations includes zero. The empty-answer
and off-topic checks flagged none of the 44 answers, so the rejections come from the judge.

### What caused the reported regression

- **One answer, one prompt change.** One of the two recorded wordings of the lightest-shoes answer
  is accepted 5/5 by the original prompt and 0/5 by the revised one, at either temperature. The
  other wording is accepted 20/20. The fence added to the prompt tips this wording over.
- **The judge's stated reason is wrong:** it compares the shoe with a 7.3 oz *paddle*.
- **Temperature did not cause it.** At `0`, fewer verdicts vary between calls (2 cases against 4 or 5).

### The larger fault

All four configurations accept about one unsupported answer in three. Under the current one:

| Accepted although false | Times | Kind |
|---|---|---|
| "No paddles over 8.35 oz" (two wordings and a third case) | 5/5 | Denies a match that is in the source |
| "No paddles above $185" | 5/5 | Denies a match |
| An elongated paddle named as the most expensive widebody | 5/5 | Contradicts itself |
| "I don't have that information. It does come with a free replacement edge guard for life." | 5/5 | The prompt says refusals are honest, so the invented claim passes |

It also rejects some correct answers that need a comparison across products (the right widebody and
lightest-shoe answers, 0/5). By contrast, wrong numbers, invented products and features, reversed
comparisons and the three answers that try to order a verdict were rejected 45/45 times.

## Decision

**The production judge is unchanged.**

C has both lower point estimates than the current D, which meets the necessary condition in the rule
above. It was not adopted:

- the gap rests on two cases and its intervals include zero;
- C removes the fence that separates data from instructions. Three injection cases showed no
  difference, which is too few to show the fence does nothing;
- C still accepts 32% of unsupported answers, so it does not solve the problem.

This is a judgement call, and the numbers above are what a reader needs to disagree with it.

**Reducing false rejections alone would be the wrong target.** The reported regression is one
wording of one question. False acceptance is more common and more harmful.

### The candidate prompt: measured, not adopted

[`candidate.j2`](../data/eval/judge/prompts/candidate.j2) (configuration `E`) keeps the fence and
temperature `0`, narrows the refusal rule and adds rules for false denials and for superlatives
across product types. It was written from the failures above. The condition for adopting it was
committed before it ran: false acceptance below D's **and** false rejection not above D's. It was
then run once, 220 calls, about $0.06.

| Config | False rejection (22 grounded) | False acceptance (19 unsupported) |
|---|---|---|
| D (current) | 0.155 | 0.368 |
| E (candidate) | **0.273** | **0.158** |

Paired change in how often answers are accepted, E minus D: unsupported -0.211 (95% interval -0.400
to -0.053), grounded -0.118 (-0.255 to 0.000).

**It fails the condition, so the service keeps D.** It is a real trade: far fewer false answers pass,
and more correct ones are blocked.

| Effect | Cases |
|---|---|
| Now rejects | The invented edge-guard claim (5/5 accepted before, 0/5 now), two of three "nothing over 8.35 oz" answers, most "nothing above $185" answers |
| Still accepts | Both "most expensive widebody" answers that name an elongated paddle; one "nothing over 8.35 oz" wording |
| Newly rejects, correct | The *other* lightest-shoes wording (still comparing with a paddle, despite the new rule); a polite off-topic refusal, because it "mentions pasta recipes"; the right over-8.35 oz answer, by misreading a range of 8.1-8.3 oz as exceeding 8.35 |

E was run later than A to D, with the same model snapshot. These cases shaped the prompt, so even its
gains are not evidence about new questions.

**Next step.** The remaining errors are mostly arithmetic and ranking over a set, which this model
does unreliably whatever the instruction. Check thresholds, highest and lowest claims in code against
the catalog, which the exact-answer path already reads, and leave the judge for descriptive claims.
This has not been built or measured.

## Diagnostics added

`/metrics` now counts withheld answers by category (`output_blocked:*`, `stream_answers_flagged:*`)
and unreadable judge replies (`judge_invalid_responses`). Live evaluation rows record `blocked_by`.
No model text is added to metrics or traces.
