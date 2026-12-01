# Protocol for the final MRPC test

**Status:** written on 1 December 2026, before the evaluation script. When this was written, the project
had no copy of the test data, and no Module C script had loaded it.

This document sets the rules before the test. The results won't change the settings, main results or
comparisons. Any other analysis done afterwards must be labelled **"decided after the test"**.

## 1. What this test can and can't show

**Question:** using settings fixed on validation, how well does each method tell paraphrases from
non-paraphrases on MRPC's test split?

This is a **binary** test: paraphrase (1) or not (0). It can't show:
- **whether the app's three labels are correct.** MRPC doesn't have Exact, Paraphrase and Original labels.
- **whether the Exact label or its 0.80 threshold is valid.**
- **whether a student plagiarised.** MRPC is news text, so its false positive rate doesn't show how often
  students would be wrongly flagged.
- **how well the whole app works.** Each pair has only one possible match, but the app considers up to
  five for each sentence. This test doesn't use Module A's text extraction and cleaning, or ChromaDB.

## 2. Earlier use of the test set

**We don't claim that the test set was completely unseen.**

| Method | Used on the test set before? |
|---|---|
| TF-IDF, with its F1 threshold (0.41) | **Yes, twice:** by Hafsa, and again during the Module A review. The results were the same. |
| TF-IDF, with its F0.5 threshold (0.64) | Not with this threshold. But TF-IDF's test results had already been seen. |
| MiniLM, Hybrid and the app rule | No |
| Majority baseline | **Yes.** Its saved results come from the same TF-IDF runs. |

- **Test results seen before Module C was planned:** TF-IDF's saved test accuracy and F1, and the saved
  majority baseline. F0.5 was then suggested because the team plan says that wrongly accusing a student
  is costly.
- **Test results worked out after F0.5 was suggested:** TF-IDF's test confusion matrix, from its saved
  accuracy and F1. It showed many false positives. This was before the thresholds were chosen on
  validation.
- **How the settings were chosen:** no threshold or Hybrid weight was chosen using test labels. But
  because some test results had already been seen, **we can't say that all our planning was blind**.
- **Other uses:** the same earlier TF-IDF runs also compared the sentences in the three splits. Their
  saved overlap counts are in section 4.

This will be **at least the third TF-IDF run** on the test set. For the other three methods, it will be
the first. Reports must explain this difference.

## 3. Data

| | |
|---|---|
| Dataset | `nyu-mll/glue`, MRPC |
| Version | `bcdcba79d07bc864c1c254ccfcedcce55bcc9a8c` |
| Train | 3,668 pairs (1,194 non-paraphrases and 2,474 paraphrases) |
| Validation | 408 pairs (129 non-paraphrases and 279 paraphrases) |
| Test | 1,725 pairs |

**Source of the splits:** the original MRPC has 4,076 training pairs and 1,725 test pairs. The test split
is the official one. **GLUE made the validation split** from the original training pairs
(3,668 + 408 = 4,076), so reports must say "GLUE's MRPC splits".

**How each split is used:**
- **Train:** TF-IDF learns its n-grams and IDF weights from the train sentences, without their labels. The
  train labels are only used to choose the majority baseline's answer.
- **Validation:** already used to choose the settings. This script only uses it to practise and to check
  for overlap. It isn't added to train.
- **Test:** only used once the checks in section 7 pass. It's never used to fit or choose anything.

**MiniLM is pretrained.** We don't train or fine-tune it. We haven't checked whether its original training
data included MRPC.

### Fingerprints

| File | SHA-256 |
|---|---|
| Train | `50b7055ad68f32806a6b572c84e5800102f98ce846913e820b67107168203769` |
| Validation | `a51d1281dfe1d15cb3fa1e6e4b3cc3ca4df4f07d8eab36d9f49c79588e5586b8` |
| Test CSV (raw bytes) | `e7af84dbcd962b2299bb68fd24ddf41ef8faf1b1213bae195394090a678a3dac` |
| Test loaded table (canonical) | `e7af84dbcd962b2299bb68fd24ddf41ef8faf1b1213bae195394090a678a3dac` |
| `mrpc_validation.json` | `441ff96470b6abe173af5912588342fae68bdc4a7ec9a1ec24d0b99f753a8839` |
| `mrpc_validation_predictions.csv` | `61031d5283f08e420d02c327074918fe441406119a96fdbe7830f91d151d76c1` |
| `tfidf_baseline.json` | `7793f1a921affb58ba1887e4cbd05768d9fb1475af9cd15f18bdce9000dd7b29` |

Train and validation fingerprints are taken from the loaded tables using the canonical `data_sha256`
serialization. The test has two fingerprints: the raw CSV SHA-256 covers its exact bytes, including line
endings, while the loaded-table fingerprint uses the same canonical serialization as train and validation.
These two test fingerprints may differ. Both must match before the run record is saved. JSON fingerprints use
the content with its keys sorted and no extra spaces.

## 4. Duplicates and overlap

**Two kinds of match:**
- **Exact:** the text is the same after removing spaces at each end.
- **Loose:** also ignores capital letters, punctuation and spacing. It applies Unicode NFKC and case
  folding, then keeps only letters, digits and underscores, with one space between words. If nothing is
  left, it uses the exact text.

A pair counts as repeated whichever way round its sentences are.

### Known before the test

| Check | Train | Validation |
|---|---|---|
| Missing values or repeated IDs | 0 | 0 |
| Repeated pairs (exact) | 0 | 0 |
| Repeated pairs (loose) | **11** | 0 |
| Repeated pairs with conflicting labels (loose) | **2** | 0 |
| Pairs where both sentences are the same (exact) | 0 | 0 |
| Pairs where both sentences are the same (loose) | 2 | 2 |

| Splits | Shared pairs | Shared sentences | Source |
|---|---|---|---|
| Train and validation | 0 | 43 | Checked again before this protocol: exact and loose, with pairs in either order |
| Train and test | 0 | **244** | Saved in `tfidf_baseline.json`: exact, with pairs in the same order only |
| Validation and test | 0 | **24** | Saved in `tfidf_baseline.json`: exact, with pairs in the same order only |

The 43 sentences shared by train and validation are in 43 validation pairs. They're in 51 train pairs
using the exact check, and 53 using the loose check. **The saved checks that include test would miss
swapped pairs and small differences in the text. They also don't look for repeated pairs within test.**

### What this affects
- **Train labels:** TF-IDF doesn't use them, so conflicting labels can't affect it. Two conflicting
  labels also can't change the majority answer.
- **Train sentences:** repeated ones, and those that are also in validation or test, can slightly affect
  TF-IDF's IDF weights.
- **Validation and test:** they share sentences, so they aren't completely independent.
- **Pairs that share a sentence:** they aren't independent either. The bootstrap keeps them together
  (section 6).

### During the test
- Check each split for repeated pairs and conflicting labels. Check every two splits for shared pairs and
  sentences. Use both exact and loose matching.
- **Keep all 1,725 test pairs in the main results,** including repeated pairs and those with conflicting
  labels, so the complete official test split is used. No labels are changed.
- **As an extra check,** evaluate the same predictions without test pairs that share at least one sentence
  with train or validation, using loose matching. Report how many pairs are left. **These aren't the main
  results.** Nothing is fitted or chosen again.

## 5. Fixed settings

| Method | F0.5 threshold (main) | F1 threshold (extra) |
|---|---|---|
| TF-IDF | 0.64 | 0.41 |
| MiniLM | 0.74 | 0.57 |
| Hybrid: `0.7 x TF-IDF + 0.3 x MiniLM` | 0.68 | 0.52 |
| App rule | Exact **0.80**, Paraphrase **0.74** | Not used |
| Majority baseline | Always predicts the most common train label | Not used |

- **Where they came from:** the Hybrid weight and thresholds were chosen on validation, as saved in
  `mrpc_validation.json`. Exact 0.80 is a **provisional design choice** that hasn't been validated. The
  app's Paraphrase threshold is MiniLM's F0.5 threshold, and is also provisional.
- **Scores:** TF-IDF, MiniLM and wording scores are kept from 0 to 1 and rounded to six decimal places, as
  in the app. Hybrid scores are also rounded to six. A score equal to the threshold counts as a paraphrase.
- **App rule:** it uses Module C's real `label_sentences()` function. The first sentence is checked
  against the second, which is its only possible match. Exact or Paraphrase counts as 1, and Original
  counts as 0.
- **The app's current settings must match.** If a setting in `.env` is different, the script stops.
- **The script has no code that chooses a weight or threshold.**

## 6. Results

### Main and extra results
- **Main:** all 1,725 test pairs. TF-IDF, MiniLM and Hybrid with their F0.5 thresholds, the app rule and
  the majority baseline.
- **Extra:** TF-IDF, MiniLM and Hybrid with their F1 thresholds, ROC-AUC, and the results without
  overlapping pairs (section 4).

### Metrics
**Every row reports:** precision, recall, F1, F0.5, accuracy, the confusion matrix (TN, FP, FN and TP),
false positives and false negatives. The positive class is 1 (paraphrase). If precision, recall, F1 or
F0.5 can't be calculated, it's reported as 0.

**Every row also reports the false positive rate:** FP / (FP + TN), the share of non-paraphrases that were
wrongly flagged. It's null if there are no non-paraphrases.

**ROC-AUC** is calculated for TF-IDF, MiniLM and Hybrid, using their scores. It's null if only one class
is present. It's fixed at 0.5 for the majority baseline. The app rule doesn't have one, because it doesn't
produce a single score.

**The main measure is F0.5,** reported with precision and the false positive rate. Choosing F0.5 doesn't
limit how many false positives there can be. **No single number decides which method is best.**

### Comparisons
All comparisons use the main results. Each difference is the first method minus the second, for both F0.5
and the false positive rate:
1. Hybrid and TF-IDF
2. Hybrid and MiniLM
3. MiniLM and TF-IDF
4. App rule and MiniLM

**95% bootstrap range:**
- Test pairs that share a sentence (loose) are put in the same group, including through other pairs.
- Draw 10,000 samples of groups with replacement, using seed 42. Each sample has as many groups as the
  test set. Every method uses the same samples.
- The range goes from the 2.5th to the 97.5th percentile. If a sample has no non-paraphrases, its false
  positive rate counts as 0. If its F0.5 can't be calculated, that also counts as 0.

**How to read the ranges:**
- If a range includes 0, say that **this test doesn't show a clear difference**.
- If it doesn't, say that the methods differ **on this test set, with these settings**. Don't claim that
  one is better in general.
- These ranges don't include the uncertainty from choosing the settings on 408 validation pairs. They also
  aren't adjusted for making eight comparisons.

### The app's three labels
Report how many MRPC paraphrases and non-paraphrases got each label. **These counts show which labels were
used, not whether they were correct.** There is no three-label accuracy.

## 7. Procedure

### Phase A: practice only
Without `--final-test`, the script only loads train and validation. It uses **the same analysis code as
the final test**, including the overlap checks and bootstrap. It then compares the practice results with
the saved validation results. All of these must match **exactly**, with no allowance for small
differences:
- all seven results in `mrpc_validation.json` calculated on the same pairs used to choose the settings,
  plus the majority baseline, the three ROC-AUC values and the app's label counts
- each pair's ID, label, three scores and seven predictions in `mrpc_validation_predictions.csv`
- TF-IDF's earlier validation results in `tfidf_baseline.json`, using unrounded scores (change 1 in
  section 9)

**This checks the code and setup. It doesn't give a new measure of accuracy,** because the settings were
chosen on these same pairs. The cross-validation results aren't recalculated, because that would mean
choosing settings again. Practice doesn't save any results.

**If anything doesn't match, stop and explain the difference.** Don't change settings, data or saved
results to make it match.

### Phase B: one test run, after separate approval
1. Prepare the test file from the cached dataset version, without downloading anything. Save it in
   `data/engine/mrpc_final/test.csv`, away from train and validation. Only check its version, row count
   and columns, then take its raw-byte fingerprint. After the approved integrity-only check, record the
   canonical loaded-table fingerprint too. **Don't show any sentences or labels, or calculate any results.**

   **Preparation audit and remaining preparation limits (2 December 2026):** Before the final test run, a
   read-only, offline aggregate inspection of the cached MRPC test labels was performed. It found 1,725 rows
   and both expected classes. No individual label values or sentence text were displayed, logged, or exported.

   The local cache metadata and revision-specific snapshot path associate the Arrow cache with revision
   `bcdcba79d07bc864c1c254ccfcedcce55bcc9a8c`. The metadata records no checksum for the source Parquet file,
   so its bytes could not be independently authenticated against the upstream artifact offline. The locally
   computed Arrow and Parquet hashes differ because these are different file formats; that difference alone
   is not evidence of corruption.

   **For remaining preparation, after approval to proceed:** use only the locally cached revision. Offline
   checks may verify revision metadata, schema and required CSV column order, total row count, presence of
   both expected classes, and the prepared file's fingerprint. Do not display, log, or export individual
   labels or sentence text; do not report per-class frequencies. Do not download data or substitute another
   split. No predictions, scores, or test metrics may be calculated before the separately approved one-time
   final run. This audit does not change thresholds, model settings, or evaluation methods.
2. Add both fingerprints to this document and the script. Nothing else in either file should change. Any
   other change must be recorded in section 9 before the run.
3. Run the script once with `--final-test`. Before loading the test CSV, it checks all of these:
   - both test fingerprints have been added, and the test file exists
   - the raw CSV SHA-256 matches the approved file fingerprint
   - this protocol exists, and there are no earlier final test results or run record
   - the saved results and fixed settings match this document
   - the app's current thresholds match, including any settings in `.env`
   - the train and validation data match their fingerprints
   - the MiniLM version is correct
   - the practice results match exactly
4. The script loads the test CSV for integrity validation only. It checks the canonical loaded-table
   fingerprint, 1,725 pairs, columns, missing values, IDs and labels. It does not calculate predictions,
   scores or metrics during this validation.
5. After all checks pass, the script saves a run record with the time, settings and both test fingerprints,
   plus fingerprints of the code and this protocol. **From this point, count the test as started, even if
   the script then crashes.**
6. It analyzes the already-validated in-memory test table without reloading the CSV, and saves two new files:
   full results, and each pair's scores and predictions
   without its sentences. **It never overwrites or downloads anything.**
7. It compares TF-IDF with its F1 threshold, and the majority baseline, with the saved test results in
   `tfidf_baseline.json`. It also compares the split sizes and overlap counts. These must match exactly.
   Only this TF-IDF comparison uses unrounded scores (change 1 in section 9).
   **If they don't, the results must say so. Nothing is changed to make them match.**

### Phase C: check and report
- Recalculate the results separately, without using the project's code.
- Write a summary, then compare its numbers with the saved results.
- Don't change any settings because of the results.

## 8. If something goes wrong

| What happens | What to do |
|---|---|
| A check fails before the run record is saved | The CSV may have been loaded for integrity-only validation, but no predictions, scores or metrics were produced and the test has not started. Stop and explain the problem. Any fix must be approved, and must not change the settings. |
| Anything fails after the run record is saved | **Count the test as started.** Stop and report it. Don't run it again without separate approval. If it's run again, report every run. |
| The results are worse than expected | Report them as they are. |
| A mistake is found after the results are seen | Keep the original results and explain the mistake. Label the corrected results **"corrected after the test"**. |

The run record only protects against accidental reruns. It can't stop someone from deleting it or changing
the code.

## 9. Changes to this protocol

Record every change here, with the date and reason, **before** the test run.

| No. | Date | Change | Reason |
|---|---|---|---|
| 1 | 1 December 2026 (Phase A) | The comparison with `tfidf_baseline.json` uses **unrounded** TF-IDF scores. Practice now makes the same comparison with the saved validation results. | `tfidf_baseline.py` didn't round its scores. Rounding can make two scores equal, which can slightly change ROC-AUC. See below. |
| 2 | 2 December 2026 (Phase B preparation audit) | Before test-file preparation, a read-only, offline aggregate inspection examined the test labels and found 1,725 rows and both expected classes. No individual labels or sentences were displayed, logged, or exported. Local metadata associates the Arrow cache with the required revision, but the source Parquet checksum is null, so upstream byte-level authenticity could not be independently verified offline. Arrow and Parquet hashes differ because the files use different formats; this is not evidence of corruption. | The original Phase B step 1 did not expressly address aggregate-label inspection. This records the deviation and clarifies remaining preparation. No metrics were calculated and no thresholds, model settings, or evaluation methods changed. |
| 3 | 2 December 2026 (fingerprint-semantics correction) | Keep the approved raw test-CSV SHA-256 separate from a canonical loaded-table fingerprint. Validate both, and all test-data integrity checks, before saving the run record; reuse that validated in-memory table for analysis. | The raw file hash and canonical DataFrame fingerprint represent different byte sequences. This prevents a fingerprint mismatch from occurring only after the test has been recorded as started. No thresholds, model settings, or evaluation methods changed. |

**More about change 1:**
- **When:** after the script was written, but before its tests, the practice run or any use of the test
  data by Module C.
- **How it was found:** by reading the code, not from any test results.
- **What we checked:** only train and validation were used. On validation, rounded and unrounded scores
  gave exactly the same results. In 300 random groups of 1,725 train pairs, rounding changed ROC-AUC in
  134 groups. The biggest change was about 0.0000008. Accuracy and F1 never changed. An exact comparison
  could therefore fail even if the test ran correctly.
- **What stays the same:** the weights, thresholds, methods, metrics, main and extra results, and bootstrap
  comparisons. They all still use the rounded scores described in section 5.
