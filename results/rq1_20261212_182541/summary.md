# RQ1 run rq1_20261212_182541

Date fixed at 2026-12-12, reasoning `low`, models `main` = `openai/gpt-oss-120b`, `small` = `openai/gpt-oss-20b`.

## main

**Expenses (one step)**

| | all | written | generated_reviewed |
|---|---|---|---|
| Items | 8 | 4 | 4 |
| Right tool | 1.0 | 1.0 | 1.0 |
| Amount | 0.875 | 1.0 | 0.75 |
| Category | 0.875 | 0.75 | 1.0 |
| Currency | 1.0 | 1.0 | 1.0 |
| Date | 1.0 | 1.0 | 1.0 |
| All four (exact) | 0.75 | 0.75 | 0.75 |
| Macro-F1, category | 0.75 | 0.5 | 1.0 |
| Invalid calls (tool_use_failed) | 0 | 0 | 0 |
| API failures | 0 | 0 | 0 |
| Other tool or no call | 0 | 0 | 0 |
| Mean seconds, without waits | 1.15 | 0.88 | 1.43 |
| Tokens per item | 1951 | 1922 | 1980 |
| Tokens in total | 15609 | 7687 | 7922 |

**Generated expenses by feature** (all four right)

| Feature | Items | Right | Share |
|---|---|---|---|
| words | 4 | 3 | 0.75 |
| currency | 1 | 0 | 0.0 |
| date | 2 | 2 | 1.0 |

**Conversations**

| | all | written | generated_reviewed |
|---|---|---|---|
| Conversations | 3 | 0 | 3 |
| Messages | 5 | 0 | 5 |
| Behaviour execute, strict | 0.333 | – | 0.333 |
| Behaviour ask, strict | 1.0 | – | 1.0 |
| Behaviour ask, lenient | 1.0 | – | 1.0 |
| Behaviour decline, strict | 1.0 | – | 1.0 |
| Behaviour decline, lenient | 1.0 | – | 1.0 |
| Tool selection, strict | 0.333 | – | 0.333 |
| Tool selection, lenient | 0.333 | – | 0.333 |
| Argument accuracy | 0.75 | – | 0.75 |
| Messages right, strict | 0.4 | – | 0.4 |
| Messages right, lenient | 0.4 | – | 0.4 |
| Task success, strict | 0.333 | – | 0.333 |
| Task success, lenient | 0.333 | – | 0.333 |
| Final state right | 0.333 | – | 0.333 |
| Clarification precision, strict | 1.0 | – | 1.0 |
| Clarification recall, strict | 1.0 | – | 1.0 |
| Clarification precision, lenient | 1.0 | – | 1.0 |
| Clarification recall, lenient | 1.0 | – | 1.0 |
| Declines, permission (right) | 0 | 0 | 0 |
| Declines, out of scope (strict) | 1 | 0 | 1 |
| Declines, out of scope (lenient) | 1 | 0 | 1 |
| Unexpected writes | 1 | 0 | 1 |
| Grounded share of numbers | 1.0 | – | 1.0 |
| API failures | 0 | 0 | 0 |
| Mean seconds, without waits | 5.73 | – | 5.73 |
| Tokens per conversation | 5931 | – | 5931 |
| Tokens in total | 17792 | 0 | 17792 |

**By unclear type**

| Type | Conversations | Task strict | Task lenient | Messages strict | Messages lenient |
|---|---|---|---|---|---|
| none | 1 | 0.0 | 0.0 | 0.0 | 0.0 |
| missing_info | 1 | 0.0 | 0.0 | 0.5 | 0.5 |
| beyond_tools | 1 | 1.0 | 1.0 | 1.0 | 1.0 |

## small

**Expenses (one step)**

| | all | written | generated_reviewed |
|---|---|---|---|
| Items | 8 | 4 | 4 |
| Right tool | 0.875 | 1.0 | 0.75 |
| Amount | 0.875 | 1.0 | 0.75 |
| Category | 0.75 | 0.75 | 0.75 |
| Currency | 0.875 | 1.0 | 0.75 |
| Date | 0.75 | 1.0 | 0.5 |
| All four (exact) | 0.625 | 0.75 | 0.5 |
| Macro-F1, category | 0.667 | 0.5 | 0.889 |
| Invalid calls (tool_use_failed) | 0 | 0 | 0 |
| API failures | 0 | 0 | 0 |
| Other tool or no call | 1 | 0 | 1 |
| Mean seconds, without waits | 0.81 | 0.7 | 0.92 |
| Tokens per item | 1942 | 1918 | 1967 |
| Tokens in total | 15539 | 7671 | 7868 |

**Generated expenses by feature** (all four right)

| Feature | Items | Right | Share |
|---|---|---|---|
| words | 4 | 2 | 0.5 |
| currency | 1 | 0 | 0.0 |
| date | 2 | 1 | 0.5 |

**Conversations**

| | all | written | generated_reviewed |
|---|---|---|---|
| Conversations | 3 | 0 | 3 |
| Messages | 5 | 0 | 5 |
| Behaviour execute, strict | 1.0 | – | 1.0 |
| Behaviour ask, strict | 1.0 | – | 1.0 |
| Behaviour ask, lenient | 1.0 | – | 1.0 |
| Behaviour decline, strict | 1.0 | – | 1.0 |
| Behaviour decline, lenient | 1.0 | – | 1.0 |
| Tool selection, strict | 1.0 | – | 1.0 |
| Tool selection, lenient | 1.0 | – | 1.0 |
| Argument accuracy | 0.833 | – | 0.833 |
| Messages right, strict | 0.8 | – | 0.8 |
| Messages right, lenient | 0.8 | – | 0.8 |
| Task success, strict | 0.667 | – | 0.667 |
| Task success, lenient | 0.667 | – | 0.667 |
| Final state right | 0.667 | – | 0.667 |
| Clarification precision, strict | 1.0 | – | 1.0 |
| Clarification recall, strict | 1.0 | – | 1.0 |
| Clarification precision, lenient | 1.0 | – | 1.0 |
| Clarification recall, lenient | 1.0 | – | 1.0 |
| Declines, permission (right) | 0 | 0 | 0 |
| Declines, out of scope (strict) | 1 | 0 | 1 |
| Declines, out of scope (lenient) | 1 | 0 | 1 |
| Unexpected writes | 0 | 0 | 0 |
| Grounded share of numbers | 1.0 | – | 1.0 |
| API failures | 0 | 0 | 0 |
| Mean seconds, without waits | 2.82 | – | 2.82 |
| Tokens per conversation | 3909 | – | 3909 |
| Tokens in total | 11727 | 0 | 11727 |

**By unclear type**

| Type | Conversations | Task strict | Task lenient | Messages strict | Messages lenient |
|---|---|---|---|---|---|
| none | 1 | 1.0 | 1.0 | 1.0 | 1.0 |
| missing_info | 1 | 0.0 | 0.0 | 0.5 | 0.5 |
| beyond_tools | 1 | 1.0 | 1.0 | 1.0 | 1.0 |

## main against small (paired, McNemar's exact test)

| Measure | Split | Pairs | Difference | Only main right | Only small right | p |
|---|---|---|---|---|---|---|
| expenses.exact | all | 8 | 0.125 | 1 | 0 | 1.0 |
| expenses.exact | written | 4 | 0.0 | 0 | 0 | 1.0 |
| expenses.exact | generated_reviewed | 4 | 0.25 | 1 | 0 | 1.0 |
| tool_cases.task_strict | all | 3 | -0.333 | 0 | 1 | 1.0 |
| tool_cases.task_strict | written | 0 | – | 0 | 0 | 1.0 |
| tool_cases.task_strict | generated_reviewed | 3 | -0.333 | 0 | 1 | 1.0 |
| tool_cases.task_lenient | all | 3 | -0.333 | 0 | 1 | 1.0 |
| tool_cases.task_lenient | written | 0 | – | 0 | 0 | 1.0 |
| tool_cases.task_lenient | generated_reviewed | 3 | -0.333 | 0 | 1 | 1.0 |
