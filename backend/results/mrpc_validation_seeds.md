# MRPC validation: results from 30 seeds

Use this summary to compare TF-IDF, MiniLM and Hybrid. It replaces any conclusions based only on seed 42.
The full results are in `mrpc_validation_seeds.json`. Each pair's scores and predictions are in
`mrpc_validation_predictions.csv`. The original seed 42 results in `mrpc_validation.json` haven't changed.

## Why we used more seeds

A seed decides how the validation pairs are split into five folds for cross-validation. We chose seed 42
before seeing any results, but a review found that it was unusual. Compared with seeds 0-29, it gave
TF-IDF its highest F0.5 and MiniLM its lowest. **One seed wasn't enough to compare the methods.**

We report all 30 seeds, including the ones with worse results. **Replacing seed 42 with the seed that
looks best would be choosing the result we want.**

## What these results can't show

- **All 30 seeds use the same 408 validation pairs** (279 paraphrases and 129 non-paraphrases). They show
  how much the results depend on the split. **They aren't 30 independent tests, and don't prove that one
  method is better.**
- A few sentences appear in more than one pair, so the folds aren't completely independent.
- No MRPC test data was used. TF-IDF had already been run on the test data before this work.
- MRPC labels only say whether a pair is a paraphrase. They can't validate the Exact threshold, or show
  whether the app's three labels are correct.
- MRPC is news text. **Its false positive rate doesn't show how often students would be wrongly flagged.**

## Cross-validation results

For TF-IDF, MiniLM and Hybrid, each fold's threshold was chosen using F0.5. The app rule uses MiniLM's
thresholds for Paraphrase and the provisional 0.80 for Exact. Each cell shows the **median
(lowest-highest)** across the 30 seeds. These results are binary: paraphrase or not.

| Method | F0.5 | Precision | Recall | F1 | Accuracy |
|---|---|---|---|---|---|
| TF-IDF | 0.775 (0.752-0.789) | 0.790 (0.779-0.800) | 0.724 (0.627-0.778) | 0.755 (0.700-0.785) | 0.681 (0.632-0.708) |
| MiniLM | 0.793 (0.781-0.800) | 0.781 (0.771-0.791) | 0.846 (0.799-0.857) | 0.811 (0.792-0.814) | 0.732 (0.708-0.738) |
| **Hybrid** | **0.808 (0.797-0.818)** | **0.812 (0.798-0.825)** | 0.799 (0.778-0.817) | 0.806 (0.792-0.813) | 0.735 (0.721-0.745) |
| App rule | 0.801 (0.792-0.808) | 0.786 (0.776-0.795) | 0.867 (0.832-0.882) | 0.824 (0.808-0.829) | 0.746 (0.730-0.755) |

| Method | Wrongly flagged (of 129) | Share wrongly flagged | Missed (of 279) | Fold thresholds |
|---|---|---|---|---|
| TF-IDF | 53.5 (46-59) | 41.5% (35.7%-45.7%) | 77 (62-104) | 0.64 (0.61-0.74) |
| MiniLM | 66 (61-71) | 51.2% (47.3%-55.0%) | 43 (40-56) | 0.74 (0.68-0.79) |
| **Hybrid** | **51.5 (47-56)** | **39.9% (36.4%-43.4%)** | 56 (51-62) | 0.68 (0.64-0.71) |
| App rule | 66 (61-71) | 51.2% (47.3%-55.0%) | 37 (33-47) | As for MiniLM |

The JSON file also has the results for thresholds chosen using F1.

**Majority baseline:** it flags every pair, so its F0.5 is 0.730 and it wrongly flags all 129
non-paraphrases. Its result doesn't depend on the seed.

**ROC-AUC on all the validation pairs:** 0.756 for TF-IDF, 0.732 for MiniLM and 0.768 for Hybrid. These
don't depend on the seed. Hybrid's is slightly too high, because its weight was chosen using the same
pairs. The app rule doesn't have one, because it doesn't produce a single score.

## Corrected conclusions

1. **There's no clear winner between TF-IDF and MiniLM.**
   - MiniLM had a higher F0.5 in **29 of the 30 seeds**, and TF-IDF did in 1.
   - MiniLM's advantage comes from **higher recall**. TF-IDF has a higher ROC-AUC. Its median precision
     is also slightly higher, and it wrongly flagged fewer pairs (a median of 53.5, compared with 66).
   - The earlier conclusion that MiniLM did worse was based on seed 42, so it wasn't reliable.
2. **Hybrid had the best F0.5 in all 30 seeds.** It also had the highest median precision and the fewest
   wrongly flagged pairs (by median). This is more consistent, but all the seeds use the same pairs, so it
   **doesn't prove that Hybrid is better**. The app doesn't use the Hybrid score.
3. **Both methods' thresholds depend on the split.** MiniLM's ranged from 0.68 to 0.79, and TF-IDF's from
   0.61 to 0.74. The earlier conclusion that only MiniLM's varied a lot was based on seed 42.
4. **Choosing MiniLM's threshold by F0.5 gave a higher F0.5 than choosing it by F1** in all 30 seeds. The
   medians were 0.793 and 0.769. With seed 42, they were almost the same (0.7708 and 0.7706).
5. **Adding the provisional Exact rule to MiniLM found more paraphrases** (a median of 37 missed instead
   of 43). Both wrongly flagged a median of 66 pairs. This doesn't validate the Exact threshold.

## What this means for the thresholds

**Nothing changed. Both thresholds are still provisional.**

- **Paraphrase (0.74):** this is also the median of the thresholds chosen by the folds. That supports
  keeping it as a provisional setting, but **doesn't prove it's safe**. The app rule still wrongly flagged
  47.3%-55.0% of MRPC's non-paraphrases. **A flag only means that a teacher should review the match.**
- **Exact (0.80):** this is a design choice. Neither MRPC nor Clough can validate it for individual
  sentences.

## How to reproduce these results

From the `backend` folder, with the MRPC train and validation files and the MiniLM model already saved:

```powershell
python -m app.engine.evaluation.compare_seeds
```

The script never downloads MRPC, loads its test data or overwrites existing results. To run it again,
first move both of its result files to another folder. It also needs `mrpc_validation.json`, and stops
without saving anything if it can't reproduce those results. The JSON file lists the seeds, package
versions, dataset and model versions, and data fingerprints. The results were the same on Python 3.11
and 3.13, apart from the Python version saved in the JSON file.
