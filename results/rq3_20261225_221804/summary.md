# RQ3 run rq3_20261225_221804

`openai/gpt-oss-120b` at `low`, date fixed at 2026-12-12, seeds [42], k = 3, max distance 0.54.

| | Memory off | Memory on |
|---|---|---|
| Steps | 64 | 64 |
| **Habit errors after the first correction of their kind** (main) | 25/38 (0.658) | 13/38 (0.342) |
| Habit errors before the first correction of their kind | 4/10 (0.4) | 4/10 (0.4) |
| Habit errors after the first appearance of their kind | 27/44 (0.614) | 15/44 (0.341) |
| Habit errors, all | 29/48 (0.604) | 17/48 (0.354) |
| Habit messages given the shared rule's category | 19 | 8 |
| Neutral errors (harm) | 5/16 (0.312) | 4/16 (0.25) |
| Corrections | 34 | 21 |
| Corrections on neutral messages | 5 | 4 |
| Examples retrieved on habit messages | 0 | 129 |
| Retrieval precision (same kind) | – | 0.364 |
| Examples retrieved on neutral messages | 0 | 42 |
| Amount errors (not corrected) | 2 | 1 |
| Date errors (not corrected) | 4 | 1 |
| Not one add_expense | 6 | 7 |
| Invalid calls / API failures | 0 / 0 | 0 / 0 |
| Tokens per step (prompt) | 2053 (1938) | 2176 (2054) |
| Tokens in total | 131369 | 139234 |
| Mean seconds, without waits | 3.28 | 3.29 |

**Habit errors after the first correction, by kind**

| Kind | Off | On |
|---|---|---|
| cafe | 5/7 (0.714) | 2/7 (0.286) |
| school_ride | 9/11 (0.818) | 5/11 (0.455) |
| guests | 0/9 (0.0) | 0/9 (0.0) |
| tobacco | 11/11 (1.0) | 6/11 (0.545) |

**Neutral errors by source**

| Source | Off | On |
|---|---|---|
| written | 3/8 (0.375) | 3/8 (0.375) |
| generated_reviewed | 2/8 (0.25) | 1/8 (0.125) |

**On against off** (paired, McNemar's exact test): category right, habit messages after the first appearance of their kind

| Pairs | Difference | On right | Off right | Only on right | Only off right | p |
|---|---|---|---|---|---|---|
| 44 | 0.273 | 29 | 17 | 12 | 0 | 0.0005 |
