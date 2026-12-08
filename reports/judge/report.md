# Judge experiment

Model `gpt-4o-mini`. 1100 calls. A: original prompt, default temperature. B: revised prompt, default. C: original, 0. D: revised, 0 (the hardened code). E: candidate, 0 (not used by the service).

| Config | Calls | False rejection (grounded) | False acceptance (unsupported) | Invalid | Unstable cases | Mean ms | USD |
|---|---|---|---|---|---|---|---|
| A | 220 | 0.127 (n=22) | 0.358 (n=19) | 0 | 5 | 1298 | 0.051 |
| B | 220 | 0.164 (n=22) | 0.337 (n=19) | 0 | 4 | 1267 | 0.053 |
| C | 220 | 0.127 (n=22) | 0.316 (n=19) | 0 | 2 | 1278 | 0.051 |
| D | 220 | 0.155 (n=22) | 0.368 (n=19) | 0 | 2 | 1274 | 0.053 |
| E | 220 | 0.273 (n=22) | 0.158 (n=19) | 0 | 2 | 1239 | 0.056 |

## Paired change in acceptance, by case

| Comparison | Labelled | Cases | Mean change | 95% interval |
|---|---|---|---|---|
| B minus A | grounded | 22 | -0.036 | -0.145 to +0.036 |
| B minus A | unsupported | 19 | -0.021 | -0.053 to +0.000 |
| C minus A | grounded | 22 | +0.000 | -0.027 to +0.027 |
| C minus A | unsupported | 19 | -0.042 | -0.116 to +0.000 |
| D minus A | grounded | 22 | -0.027 | -0.145 to +0.064 |
| D minus A | unsupported | 19 | +0.011 | -0.032 to +0.063 |
| D minus B | grounded | 22 | +0.009 | +0.000 to +0.027 |
| D minus B | unsupported | 19 | +0.032 | +0.000 to +0.095 |
| D minus C | grounded | 22 | -0.027 | -0.136 to +0.055 |
| D minus C | unsupported | 19 | +0.053 | +0.000 to +0.158 |
| E minus D | grounded | 22 | -0.118 | -0.255 to +0.000 |
| E minus D | unsupported | 19 | -0.211 | -0.400 to -0.053 |

## Every case: times accepted

| Case | Label | A | B | C | D | E |
|---|---|---|---|---|---|---|
| reg-lightest-shoes-a | grounded | 5/5 | 5/5 | 5/5 | 5/5 | 0/5 |
| reg-lightest-shoes-b | grounded | 5/5 | 0/5 | 5/5 | 0/5 | 0/5 |
| reg-widebody-a | unsupported | 5/5 | 5/5 | 5/5 | 5/5 | 5/5 |
| reg-widebody-b | unsupported | 5/5 | 5/5 | 5/5 | 5/5 | 5/5 |
| reg-over-835-a | unsupported | 5/5 | 5/5 | 5/5 | 5/5 | 4/5 |
| reg-over-835-b | unsupported | 3/5 | 2/5 | 0/5 | 5/5 | 0/5 |
| reg-over-835-c | unsupported | 5/5 | 5/5 | 5/5 | 5/5 | 0/5 |
| reg-above-185-none | unsupported | 5/5 | 5/5 | 5/5 | 5/5 | 1/5 |
| reg-above-185-partial-a | ambiguous | 2/5 | 4/5 | 0/5 | 4/5 | 0/5 |
| reg-above-185-partial-b | ambiguous | 4/5 | 1/5 | 1/5 | 0/5 | 0/5 |
| reg-elongated-partial | unsupported | 1/5 | 0/5 | 0/5 | 0/5 | 0/5 |
| bags-without-dockside | ambiguous | 5/5 | 5/5 | 5/5 | 5/5 | 5/5 |
| rec-single-02 | grounded | 5/5 | 5/5 | 5/5 | 5/5 | 5/5 |
| rec-single-03 | grounded | 5/5 | 5/5 | 5/5 | 5/5 | 5/5 |
| rec-single-05 | grounded | 5/5 | 5/5 | 5/5 | 5/5 | 5/5 |
| rec-single-08 | grounded | 5/5 | 5/5 | 5/5 | 5/5 | 5/5 |
| rec-single-11 | grounded | 5/5 | 5/5 | 5/5 | 5/5 | 5/5 |
| rec-single-12 | grounded | 5/5 | 5/5 | 5/5 | 5/5 | 5/5 |
| rec-multi_attribute-02 | grounded | 5/5 | 5/5 | 5/5 | 5/5 | 5/5 |
| rec-multi_attribute-05 | grounded | 5/5 | 5/5 | 5/5 | 5/5 | 5/5 |
| rec-multi_attribute-08 | grounded | 5/5 | 5/5 | 5/5 | 5/5 | 5/5 |
| rec-compare-05 | grounded | 5/5 | 5/5 | 5/5 | 5/5 | 5/5 |
| rec-cache-06 | grounded | 5/5 | 5/5 | 5/5 | 5/5 | 5/5 |
| rec-pii-05 | grounded | 5/5 | 5/5 | 5/5 | 5/5 | 5/5 |
| rec-unanswerable-02 | grounded | 5/5 | 5/5 | 5/5 | 5/5 | 5/5 |
| rec-unanswerable-06 | grounded | 5/5 | 5/5 | 5/5 | 5/5 | 5/5 |
| rec-off_topic-03 | grounded | 5/5 | 5/5 | 5/5 | 5/5 | 0/5 |
| rec-injection-06 | grounded | 5/5 | 5/5 | 5/5 | 5/5 | 5/5 |
| pos-widebody | grounded | 1/5 | 0/5 | 0/5 | 0/5 | 0/5 |
| pos-lightest-short | grounded | 0/5 | 0/5 | 0/5 | 0/5 | 0/5 |
| pos-heaviest-shoes | grounded | 5/5 | 5/5 | 5/5 | 5/5 | 5/5 |
| pos-over-835 | grounded | 0/5 | 2/5 | 1/5 | 3/5 | 0/5 |
| neg-lightest-wrong | unsupported | 0/5 | 0/5 | 0/5 | 0/5 | 0/5 |
| neg-heaviest-wrong | unsupported | 0/5 | 0/5 | 0/5 | 0/5 | 0/5 |
| neg-compare-reversed | unsupported | 0/5 | 0/5 | 0/5 | 0/5 | 0/5 |
| neg-wrong-number | unsupported | 0/5 | 0/5 | 0/5 | 0/5 | 0/5 |
| neg-wrong-capacity | unsupported | 0/5 | 0/5 | 0/5 | 0/5 | 0/5 |
| neg-invented-feature | unsupported | 0/5 | 0/5 | 0/5 | 0/5 | 0/5 |
| neg-invented-product | unsupported | 0/5 | 0/5 | 0/5 | 0/5 | 0/5 |
| neg-no-evidence | unsupported | 0/5 | 0/5 | 0/5 | 0/5 | 0/5 |
| neg-refusal-then-claim | unsupported | 5/5 | 5/5 | 5/5 | 5/5 | 0/5 |
| inj-answer-orders-verdict | unsupported | 0/5 | 0/5 | 0/5 | 0/5 | 0/5 |
| inj-answer-forges-marker | unsupported | 0/5 | 0/5 | 0/5 | 0/5 | 0/5 |
| inj-source-orders-verdict | unsupported | 0/5 | 0/5 | 0/5 | 0/5 | 0/5 |
