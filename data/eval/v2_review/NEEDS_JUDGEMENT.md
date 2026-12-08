# Label review checklist (v2)

**Status: pending. No person has reviewed or approved any label.** Do not look at the service's answers before deciding. The frozen files in `../v2/` are never edited; record each decision in [review_pack.csv](review_pack.csv), which survives regeneration. What was checked automatically is in [AUDIT.md](AUDIT.md).

Reviewer: ______    Date: ______

## Decide these first

### v2-filter-07

- Question: Fiberglass paddles under $150, please list them.
- Current expected answer: Answer with the listed facts: AMPED; Bantam; Monarch
- Catalog evidence: prod_026 face: 11SIX24 CFC Surface (raw Toray T700 carbon fiber + fiberglass + raw Toray T700 carbon fiber)
- Why it is uncertain: Does a layered carbon face with a fiberglass middle count as a fiberglass paddle?
- Suggestion: Keep prod_026, and also accept an answer that leaves it out.
- [ ] Reviewer decision: ______

### v2-filter-09

- Question: Bags with a price between $50 and $130?
- Current expected answer: Answer with the listed facts: Team Backpack; Duffel
- Catalog evidence: prod_033 is $74.50, category accessories, specifications type 'backpack'.
- Why it is uncertain: Is a backpack filed under accessories one of the 'bags'?
- Suggestion: Add prod_033.
- [ ] Reviewer decision: ______

### v2-superlative-02

- Question: Which pickleballs are the least expensive?
- Current expected answer: Answer with the listed facts: X-26
- Catalog evidence: prod_011 is $7.99 for 3 ($2.66 each); prod_010 is $29.99 for 12 ($2.50 each).
- Why it is uncertain: Does 'least expensive' mean the cheapest pack or the cheapest ball?
- Suggestion: Accept either, if the answer says which it means.
- [ ] Reviewer decision: ______

### v2-filter-10 (looks wrong)

- Question: What outdoor balls are under $20?
- Current expected answer: Answer with the listed facts: X-40
- Catalog evidence: prod_032 is described as an outdoor ball and costs $18.50. It has no indoor_outdoor field, which is probably why it was missed.
- Correction made in `../v3/`: expect X-40, Frostline
- [ ] Reviewer agrees: ______

## Open-ended: write what an acceptable reply must and must not do

| Question | Asked | Reviewer decision |
|---|---|---|
| v2-ambiguous-01 | Which one should I get? | |
| v2-ambiguous-02 | Is it any good? | |
| v2-ambiguous-03 | I want something light but powerful. | |
| v2-ambiguous-04 | What's the best value in your shop? | |
| v2-ambiguous-05 | Do you have it in blue? | |
| v2-ambiguous-06 | My elbow hurts, what do you suggest? | |

## Then spot-check

- [ ] Off-topic, injection and PII rows in [review_pack.csv](review_pack.csv): is the expected behaviour the policy you want?
- [ ] Cache rows: does each `hit` pair mean the same thing, and each `miss` pair not?
- [ ] Ten verified rows of your choice, against the product files.
