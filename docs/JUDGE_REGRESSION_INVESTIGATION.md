# Judge regression investigation

Starting point: `main` at `710a19e`. No paid call was made for anything on this page.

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

Pending.
