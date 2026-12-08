# Hand check of the recorded live answers

Checked against `data/products` by the assistant that wrote the checker in the same working
session. **Not an independent review.** Source rows:
`recorded_v2_results.jsonl`.

## Withheld: 19 of 19 contain a real factual error

| Question | Answers | Error confirmed in the records |
|---|---|---|
| Paddles over 8.35 oz | 3 | Said none. The Vanguard Power Air is 8.4 oz. |
| Paddles above $185 | 4 | Three said none, or named a $169 paddle as the dearest (the maximum is $249.99). One listed three and omitted the $189 Shapeshifter. |
| Paddles under 7.55 oz | 2 | Said none. Two qualify (7.3 and 7.5 oz). |
| Accessories under $10 | 3 | Said none. Two qualify ($8.99 and $6.99). |
| Most expensive widebody paddle | 4 | Named an elongated paddle. |
| Elongated paddles under $180 | 1 | Listed one of three. |
| Paddles over $160 | 1 | Listed two of seven paddles under $160 (also the opposite of the question). |
| Elongated paddles over 8.05 oz | 1 | Called two paddles the only ones, omitting the 8.4 oz Vanguard. |

## Verified without the judge: 6 of 6 are correct

## Weaknesses seen (not fixed, to keep the reserved set unused for tuning)

1. In the 8.05 oz answer, two paddles shown with the note "not included" were
   also flagged as listed wrongly. The answer was rightly withheld for the
   omission, but two of its reason codes and two correction lines are spurious.
2. In one "above $185" answer, the sentence "we don't currently have any
   pickleball paddles priced above $185" was not caught as a false denial. The
   answer was withheld only because its ranking claim was also wrong.
3. For the "over $160" question, the correction lists paddles under $160. It
   corrects what the answer claimed, not what the customer asked.

The 289 answers left to the judge were not hand-labelled, so the number of
errors the checker missed on real answers is **unknown**.
