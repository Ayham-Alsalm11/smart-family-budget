# Threshold tuning tune_corrections_20261225_192306

Dev split of `correction_sequences.jsonl` (sha256 `f99a0cf5d147`), `bge-m3`, cosine distance. Messages: {'cafe': 4, 'guests': 4, 'neutral': 16, 'school_ride': 4, 'tobacco': 4}.

| Pairs | Count | Min | Median | Max |
|---|---|---|---|---|
| Same habit (positive) | 24 | 0.3324 | 0.4902 | 0.6072 |
| Two habits | 96 | 0.3857 | 0.5275 | 0.7001 |
| Habit and neutral | 256 | 0.2934 | 0.5131 | 0.6782 |

**Best threshold: 0.4598** (F1 0.1538, precision 0.097, recall 0.375; TP 9, FP 84, FN 15)

| Threshold | Precision | Recall | F1 |
|---|---|---|---|
| 0.15 | 0.0 | 0.0 | 0.0 |
| 0.2 | 0.0 | 0.0 | 0.0 |
| 0.25 | 0.0 | 0.0 | 0.0 |
| 0.3 | 0.0 | 0.0 | 0.0 |
| 0.35 | 0.2 | 0.042 | 0.069 |
| 0.4 | 0.095 | 0.083 | 0.0889 |
| 0.45 | 0.073 | 0.25 | 0.1132 |
| 0.5 | 0.084 | 0.583 | 0.1466 |

## Replay of the run's retrieval (decision F2): order seed 42, nearest 3, every habit step corrected

**Chosen threshold: 0.54** (the smallest with the highest share: 8 of 12 habit steps reached a correction of their habit; a neutral step receives 2.25 corrections on average)

| Threshold | (1) habit steps reached | (2) corrections per neutral step | Neutral steps with any | Other-habit examples per habit step | (1) over orders 1-200 | (2) over orders |
|---|---|---|---|---|---|---|
| 0.40 | 2/12 (16.7%) | 0.188 | 2/16 | 0.25 | 16.7% | 0.426 |
| 0.42 | 3/12 (25.0%) | 0.312 | 4/16 | 0.688 | 22.5% | 0.593 |
| 0.44 | 4/12 (33.3%) | 0.75 | 7/16 | 0.938 | 25.9% | 0.954 |
| 0.46 | 6/12 (50.0%) | 1.062 | 9/16 | 1 | 47.7% | 1.217 |
| 0.48 | 6/12 (50.0%) | 1.625 | 13/16 | 1.25 | 49.0% | 1.607 |
| 0.50 | 7/12 (58.3%) | 1.938 | 14/16 | 1.5 | 56.3% | 1.951 |
| 0.52 | 7/12 (58.3%) | 2.062 | 14/16 | 1.562 | 57.1% | 2.135 |
| 0.54 | 8/12 (66.7%) | 2.25 | 16/16 | 1.625 | 62.1% | 2.336 |
| 0.56 | 8/12 (66.7%) | 2.312 | 16/16 | 1.812 | 64.3% | 2.47 |
| 0.58 | 8/12 (66.7%) | 2.375 | 16/16 | 1.875 | 66.0% | 2.537 |
| 0.60 | 8/12 (66.7%) | 2.562 | 16/16 | 1.875 | 69.0% | 2.61 |
| 0.62 | 8/12 (66.7%) | 2.562 | 16/16 | 1.938 | 69.6% | 2.631 |
| none | 8/12 (66.7%) | 2.562 | 16/16 | 2.062 | 69.6% | 2.669 |
