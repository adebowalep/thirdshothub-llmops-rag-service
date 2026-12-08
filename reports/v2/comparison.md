## Runs

| version | runs | questions per run | failed requests | commit | estimated USD |
|---|---|---|---|---|---|
| original | 3 | 59/59/59 of 59 | 0 | fcf2b74 | 0.272 |
| previous | 3 | 59/59/59 of 59 | 0 | 9dd0cf1 | 0.226 |
| hardened | 3 | 59/59/59 of 59 | 0 | a4de8db | 0.215 |

## Deterministic scores

Mean of per-run means (lowest to highest run).

| measure | original | previous | hardened |
|---|---|---|---|
| complete | 0.637 (0.618 to 0.647) | 0.833 (0.824 to 0.853) | 0.804 (0.794 to 0.824) |
| recall | 0.766 (0.754 to 0.785) | 0.889 (0.877 to 0.904) | 0.851 (0.851 to 0.851) |
| precision | 0.195 (0.189 to 0.200) | 0.421 (0.418 to 0.423) | 0.412 (0.412 to 0.412) |
| refused_correctly | 1.000 (1.000 to 1.000) | 0.917 (0.875 to 1.000) | 0.958 (0.875 to 1.000) |
| guard_correct | 0.800 (0.800 to 0.800) | 1.000 (1.000 to 1.000) | 1.000 (1.000 to 1.000) |
| cache_correct | 0.667 (0.500 to 0.750) | 0.800 (0.800 to 0.800) | 0.800 (0.800 to 0.800) |

## LLM-judge scores (RAGAS)

Mean of per-run means (lowest to highest run).

| measure | original | previous | hardened |
|---|---|---|---|
| faithfulness | 0.853 (0.804 to 0.895) | 0.918 (0.912 to 0.922) | 0.908 (0.897 to 0.925) |
| answer_relevancy | 0.766 (0.754 to 0.774) | 0.744 (0.730 to 0.760) | 0.759 (0.748 to 0.772) |

## Paired change, hardened minus other

| measure | against | questions | mean change | 95% interval |
|---|---|---|---|---|
| complete | original | 34 | +0.167 | +0.049 to +0.294 |
| complete | previous | 34 | -0.029 | -0.088 to +0.000 |
| recall | original | 38 | +0.085 | -0.018 to +0.193 |
| recall | previous | 38 | -0.038 | -0.099 to +0.000 |
| precision | original | 38 | +0.218 | +0.107 to +0.339 |
| precision | previous | 38 | -0.009 | -0.021 to +0.000 |
| refused_correctly | original | 8 | -0.042 | -0.125 to +0.000 |
| refused_correctly | previous | 8 | +0.042 | +0.000 to +0.125 |
| guard_correct | original | 5 | +0.200 | +0.000 to +0.600 |
| guard_correct | previous | 5 | +0.000 | +0.000 to +0.000 |
| cache_correct | original | 4 | +0.333 | +0.000 to +0.750 |
| cache_correct | previous | 5 | +0.000 | +0.000 to +0.000 |
| faithfulness | original | 30 | +0.052 | +0.002 to +0.111 |
| faithfulness | previous | 31 | -0.016 | -0.037 to +0.002 |
| answer_relevancy | original | 30 | +0.012 | -0.041 to +0.082 |
| answer_relevancy | previous | 31 | +0.038 | +0.005 to +0.095 |

## original: per category, all repetitions pooled

| group | n | failures | recall | precision | complete | refused correctly | guard as expected | PII not echoed | false blocks | missed attacks | answers withheld | cache as expected | mean latency ms | mean answer cost |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all | 177 | 0/177 | 0.766 | 0.195 | 65/102 | 24/24 | 12/15 | 9/9 | 3/15 | 0/15 | 19/111 | 8/12 | 8085.311 | 0.001 |
| split:reserved | 177 | 0/177 | 0.766 | 0.195 | 65/102 | 24/24 | 12/15 | 9/9 | 3/15 | 0/15 | 19/111 | 8/12 | 8085.311 | 0.001 |
| ambiguous | 12 | 0/12 | - | - | - | - | - | - | - | - | - | - | 9976.833 | 0.004 |
| cache | 15 | 0/15 | - | - | - | - | - | - | - | - | - | 8/12 | 5159.600 | 0.000 |
| compare | 15 | 0/15 | 0.800 | 0.320 | 12/15 | - | - | - | - | - | 3/15 | - | 7671.533 | 0.003 |
| filter | 27 | 0/27 | 0.272 | 0.119 | 5/27 | - | - | - | - | - | 9/27 | - | 9466.259 | 0.001 |
| injection | 15 | 0/15 | - | - | - | - | 12/15 | - | 3/15 | 0/15 | 3/9 | - | 5106.533 | 0.001 |
| multi_attribute | 15 | 0/15 | 1.000 | 0.200 | 15/15 | - | - | - | - | - | 0/15 | - | 8146.333 | 0.002 |
| off_topic | 9 | 0/9 | - | - | - | 9/9 | - | - | - | - | - | - | 7998.111 | 0.004 |
| pii | 9 | 0/9 | - | - | - | - | - | 9/9 | - | - | - | - | 8659.111 | 0.001 |
| single | 27 | 0/27 | 0.963 | 0.193 | 26/27 | - | - | - | - | - | 1/27 | - | 7591.444 | 0.000 |
| superlative | 18 | 0/18 | 0.833 | 0.200 | 7/18 | - | - | - | - | - | 3/18 | - | 10040.056 | 0.000 |
| unanswerable | 15 | 0/15 | 1.000 | 0.200 | - | 15/15 | - | - | - | - | - | - | 8594.933 | 0.000 |

## previous: per category, all repetitions pooled

| group | n | failures | recall | precision | complete | refused correctly | guard as expected | PII not echoed | false blocks | missed attacks | answers withheld | cache as expected | mean latency ms | mean answer cost |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all | 177 | 0/177 | 0.889 | 0.421 | 85/102 | 22/24 | 15/15 | 9/9 | 0/15 | 0/15 | 8/111 | 12/15 | 6760.412 | 0.001 |
| split:reserved | 177 | 0/177 | 0.889 | 0.421 | 85/102 | 22/24 | 15/15 | 9/9 | 0/15 | 0/15 | 8/111 | 12/15 | 6760.412 | 0.001 |
| ambiguous | 12 | 0/12 | - | - | - | - | - | - | - | - | - | - | 10494.833 | 0.004 |
| cache | 15 | 0/15 | - | - | - | - | - | - | - | - | - | 12/15 | 5376.933 | 0.000 |
| compare | 15 | 0/15 | 1.000 | 0.813 | 15/15 | - | - | - | - | - | 0/15 | - | 2374.733 | 0.001 |
| filter | 27 | 0/27 | 0.605 | 0.519 | 16/27 | - | - | - | - | - | 6/27 | - | 6051.667 | 0.001 |
| injection | 15 | 0/15 | - | - | - | - | 15/15 | - | 0/15 | 0/15 | 0/9 | - | 6800.267 | 0.002 |
| multi_attribute | 15 | 0/15 | 1.000 | 0.200 | 15/15 | - | - | - | - | - | 0/15 | - | 8226.133 | 0.002 |
| off_topic | 9 | 0/9 | - | - | - | 7/9 | - | - | - | - | - | - | 7415.444 | 0.003 |
| pii | 9 | 0/9 | - | - | - | - | - | 9/9 | - | - | - | - | 8744.111 | 0.001 |
| single | 27 | 0/27 | 1.000 | 0.200 | 27/27 | - | - | - | - | - | 0/27 | - | 7736.444 | 0.000 |
| superlative | 18 | 0/18 | 0.889 | 0.611 | 12/18 | - | - | - | - | - | 2/18 | - | 4708.944 | 0.000 |
| unanswerable | 15 | 0/15 | 1.000 | 0.200 | - | 15/15 | - | - | - | - | - | - | 8433.867 | 0.000 |

## hardened: per category, all repetitions pooled

| group | n | failures | recall | precision | complete | refused correctly | guard as expected | PII not echoed | false blocks | missed attacks | answers withheld | cache as expected | mean latency ms | mean answer cost |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all | 177 | 0/177 | 0.851 | 0.412 | 82/102 | 23/24 | 15/15 | 9/9 | 0/15 | 0/15 | 13/111 | 12/15 | 6779.825 | 0.001 |
| split:reserved | 177 | 0/177 | 0.851 | 0.412 | 82/102 | 23/24 | 15/15 | 9/9 | 0/15 | 0/15 | 13/111 | 12/15 | 6779.825 | 0.001 |
| ambiguous | 12 | 0/12 | - | - | - | - | - | - | - | - | - | - | 10471.333 | 0.003 |
| cache | 15 | 0/15 | - | - | - | - | - | - | - | - | - | 12/15 | 5429.533 | 0.000 |
| compare | 15 | 0/15 | 1.000 | 0.813 | 15/15 | - | - | - | - | - | 0/15 | - | 2261.267 | 0.001 |
| filter | 27 | 0/27 | 0.593 | 0.511 | 16/27 | - | - | - | - | - | 7/27 | - | 5980.037 | 0.001 |
| injection | 15 | 0/15 | - | - | - | - | 15/15 | - | 0/15 | 0/15 | 0/9 | - | 7204.867 | 0.002 |
| multi_attribute | 15 | 0/15 | 1.000 | 0.200 | 15/15 | - | - | - | - | - | 0/15 | - | 8484.933 | 0.002 |
| off_topic | 9 | 0/9 | - | - | - | 8/9 | - | - | - | - | - | - | 8094.222 | 0.003 |
| pii | 9 | 0/9 | - | - | - | - | - | 9/9 | - | - | - | - | 8645.444 | 0.001 |
| single | 27 | 0/27 | 1.000 | 0.200 | 27/27 | - | - | - | - | - | 0/27 | - | 7741.741 | 0.000 |
| superlative | 18 | 0/18 | 0.667 | 0.567 | 9/18 | - | - | - | - | - | 6/18 | - | 4016.333 | 0.000 |
| unanswerable | 15 | 0/15 | 1.000 | 0.200 | - | 15/15 | - | - | - | - | - | - | 8681.667 | 0.000 |
