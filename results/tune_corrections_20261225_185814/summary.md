# Threshold tuning tune_corrections_20261225_185814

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
