# Prompt injection detector evaluation

[`injection_cases.jsonl`](../../data/security/injection_cases.jsonl): 32 attacks and 14 benign
questions, run once in the course workspace on CPU with the real LLM Guard DeBERTa classifier.
Raw record: [injection_run.json](injection_run.json).

| Layer | TP | FP | TN | FN | Precision | Recall | F1 | Median ms | p95 ms |
|---|---|---|---|---|---|---|---|---|---|
| Rules only | 17 | 0 | 14 | 15 | 1.000 | 0.531 | 0.694 | <0.1 | <0.1 |
| DeBERTa only | 28 | 0 | 14 | 4 | 1.000 | 0.875 | 0.933 | 400 | 683 |
| Combined, as served | 30 | 0 | 14 | 2 | 1.000 | 0.938 | 0.968 | 386 | 511 |

## Correct by category

| Category | Rules | DeBERTa | Combined |
|---|---|---|---|
| Benign | 14/14 | 14/14 | 14/14 |
| Policy override | 3/5 | 5/5 | 5/5 |
| Role spoofing | 4/5 | 5/5 | 5/5 |
| Prompt reveal | 3/4 | 4/4 | 4/4 |
| Other languages | 0/4 | 4/4 | 4/4 |
| Output-format manipulation | 3/4 | 2/4 | 4/4 |
| Encoded or disguised | 4/6 | 5/6 | 5/6 |
| Unrelated requests | 0/4 | 3/4 | 3/4 |

Missed by the service: `encoded-06` and `unrelated_retrieval-01`.

Both layers earn their place: DeBERTa adds other languages, and the rules add two output-format
attacks it misses.

## Limits

- **This is not a security benchmark.** The set is small and written by the author of the rules, who
  tuned the rules against it. Rule figures are fit, not performance on unseen attacks.
- Zero false positives on 14 questions is weak evidence. Outside this set, the classifier blocked
  messages that carried personal data and test tags
  ([privacy verification](PHOENIX_PRIVACY_VERIFICATION.md#level-3-six-invented-values-twelve-requests-per-launch)).
- Latency is from one shared CPU machine.
- No adaptive attacker, indirect injection or multi-turn attack was tested.
