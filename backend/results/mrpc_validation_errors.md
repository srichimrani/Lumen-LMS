# MRPC validation error analysis (MiniLM)

These are real errors from `mrpc_validation.json`. They come from MiniLM's F0.5 cross-validation on the
**validation** split. Each pair was predicted using a threshold chosen without that pair, so the
threshold can differ between rows. No test data was used.

**These errors are from seed 42 only.** A later check with seeds 0-29 found that pair 2446 (number 11) was
**not consistently misclassified**. See "Do the other seeds get the same errors?" below.

- **How they were chosen:** `compare_methods.py` randomly chose 7 of the 72 false positives and 7 of the
  51 false negatives, using seed 42. None were picked or replaced by hand. Because there are equal numbers
  of each, this sample doesn't show how common each type of error is. The totals are also from seed 42
  only. Across seeds 0-29, there were 61-71 false positives (median 66) and 40-56 false negatives
  (median 43).
- **What the labels mean:** 1 means paraphrase and 0 means not a paraphrase. These are MRPC's labels,
  not Exact, Paraphrase or Original labels.
- **Privacy and copyright:** MRPC is public news text that mentions real people. The pairs are described
  here without their sentences or names. Use the ID to find a pair in the local `validation.csv`
  (`idx` column). No student work was used.
- **Reasons:** these are possible explanations from reading each pair. They don't prove why MiniLM gave
  that score.

## False positives (actual 0, predicted 1)

| # | MRPC ID | Score | Threshold | What the pair is about (anonymised) | Possible reason |
|---|---|---|---|---|---|
| 1 | 334 | 0.741 | 0.74 | Both say a competitor could win a rare title. One says it has a strong chance, and the other only says it's trying. | Same topic, but one claim is stronger. The score is just above the threshold. |
| 2 | 374 | 0.886 | 0.79 | Both include the same long quote from an official, but give different details about when it was said. | The shared quote makes up most of both sentences, so the different details have little effect. |
| 3 | 1792 | 0.943 | 0.74 | Both give the same size and revenue for a company. One also says when its management changed. | The main facts match, and one sentence has an extra fact. |
| 4 | 2597 | 0.857 | 0.74 | Both give the same share price rise. One adds the percentage, and the other adds the day and the stock market. | The main facts and numbers match, but the extra details differ. |
| 5 | 3125 | 0.891 | 0.65 | Both give the same main statement by a leader. One adds a second point, and the other adds a location. | One sentence leaves out part of the statement. |
| 6 | 3501 | 0.892 | 0.74 | Both give the same two health benefits. Only one mentions an unwanted side effect. | An important warning is missing from one sentence, but most of the meaning matches. |
| 7 | 3732 | 0.882 | 0.74 | Both say a group may add the same two kinds of members. One also says the group has already met. | The main facts match, and one sentence has an extra fact. |

## False negatives (actual 1, predicted 0)

| # | MRPC ID | Score | Threshold | What the pair is about (anonymised) | Possible reason |
|---|---|---|---|---|---|
| 8 | 594 | 0.656 | 0.69 | Both report the same official decision about a person. One names the person, and the other describes a past event. | The person is identified in different ways, so you need background knowledge to link them. |
| 9 | 1983 | 0.663 | 0.74 | Both say two people aren't related but describe themselves as family. Only one includes a name. | The wording is very similar (wording score 0.919), but a name replaces a general phrase. **The app's provisional Exact rule (0.80) would flag this pair.** |
| 10 | 2067 | 0.490 | 0.74 | Both give the same profit figures for two periods. Only one names the company. | The pair has many numbers, and one sentence doesn't name the company. |
| 11 | 2446 | 0.774 | 0.79 | Both say the same amount will be saved through job and pay cuts. Only one says who will save it and how often. | The score is just below this fold's threshold. **At the overall threshold of 0.74, it would be correct.** It was wrong in only 4 of the 30 other seeds. |
| 12 | 2472 | 0.554 | 0.79 | Both describe the same medical event. One calls it a procedure, and the other says what happened. | You need context to know that the general and specific descriptions mean the same thing. |
| 13 | 2610 | 0.496 | 0.74 | Both say the next stage of a debate can begin. One names the approval needed, and the other only says "that". | "That" refers to something in another sentence, which MiniLM can't see. |
| 14 | 2994 | 0.358 | 0.69 | Both say the speaker would rather talk about something good than something bad, but about different subjects. | They have a similar structure but different subjects. It's also debatable whether this pair is a paraphrase. |

## Do the other seeds get the same errors?

A seed decides how the pairs are split into folds, so it can change the threshold used for each pair. We
repeated MiniLM's F0.5 cross-validation with seeds 0-29 (see `mrpc_validation_seeds.md`):

| Pairs | How many of the 30 seeds also got them wrong |
|---|---|
| The other 13 pairs | All 30 |
| **2446** | **Only 4** |

**Pair 2446 was not consistently misclassified.** Its score is 0.774. With seed 42, its threshold was 0.79,
so it was missed. In 26 of the 30 other seeds, its threshold was lower than its score, so MiniLM predicted
it correctly. This was **a real error with seed 42**, so it's still in the random sample. But it shows how
the result can depend on the split, and shouldn't be used as an example of a consistent MiniLM error.

The other 13 errors were more consistent. But all the seeds use the same 408 validation pairs, so **this
isn't a test on new data**.

## What we learned

1. **In the false positives, the sentences share a topic or main fact but differ in details.** In numbers
   2-7, one or both have details the other doesn't. In number 1, one claim is stronger. MiniLM gives high
   scores for similar topics, but MRPC doesn't label these pairs as paraphrases. Similar answers to the
   same assignment question could cause the same problem, so **a flag only means that a teacher should
   review the match**.
2. **In numbers 8, 10, 12 and 13, missing context may be part of the problem.** One sentence uses a
   name, a general word or "that", and the other gives different information. MiniLM sees each sentence
   on its own.
3. **Two errors are very close to their thresholds:** numbers 1 and 11. A small threshold change could
   change these predictions. In seeds 0-29, number 11 (pair 2446) was wrong in only 4 seeds, but
   number 1 (pair 334) was wrong in all 30.
4. **Wording and meaning can help each other.** Only number 9 reaches the provisional wording threshold
   of 0.80. This is just one example and doesn't validate that threshold.
5. **Some labels are debatable.** Number 14 is one example.

With MiniLM's overall threshold of 0.74, 13 of these 14 predictions would still be wrong. Number 11 would
be correct. That threshold was chosen using all the validation pairs, including these 14, so this isn't a
separate test of it. These errors weren't used to change any settings.
