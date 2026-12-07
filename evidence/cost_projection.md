**Estimate** for 10,000 questions/day from 44 observed uncached queries.

Assumptions: routing mix simple 75%, complex 25%; observed token counts and judge calls; 2% of queries retried once; cache hits cost ~0 (embedding only); one $0.03 evaluation per day; 30-day month.

| cache-hit rate | tiered / day | tiered / month | all-gpt-4o / month | monthly saving |
|---|---|---|---|---|
| 0% | $17.82 | $534.62 | $1,416.08 | $881.46 |
| 20% | $14.26 | $427.88 | $1,133.04 | $705.17 |
| 40% | $10.70 | $321.13 | $850.01 | $528.87 |
| 60% | $7.15 | $214.39 | $566.97 | $352.58 |

Average load is 0.12 questions/s, but each uncached question makes about five API calls (embeddings, classifier, generation, judge), and peaks matter more than averages for rate limits.

Operational risks: provider rate limits and tail latency at peak; a single-process embedded Chroma and file-based cost log that don't scale horizontally; stale cached answers; judge fail-open hiding errors during an outage; no hard spend ceiling in the service.
