# RQ1 run rq1_20261213_144951

Date fixed at 2026-12-12, reasoning `low`, models `main` = `openai/gpt-oss-120b`, `small` = `openai/gpt-oss-20b`.

## main

**Expenses (one step)**

| | all | written | generated_reviewed |
|---|---|---|---|
| Items | 260 | 160 | 100 |
| Right tool | 0.942 | 0.956 | 0.92 |
| Amount | 0.9 | 0.956 | 0.81 |
| Category | 0.773 | 0.781 | 0.76 |
| Currency | 0.942 | 0.956 | 0.92 |
| Date | 0.912 | 0.938 | 0.87 |
| All four (exact) | 0.708 | 0.762 | 0.62 |
| Macro-F1, category | 0.771 | 0.815 | 0.785 |
| Invalid calls (tool_use_failed) | 0 | 0 | 0 |
| API failures | 0 | 0 | 0 |
| Other tool or no call | 15 | 7 | 8 |
| Mean seconds, without waits | 1.12 | 0.72 | 1.76 |
| Tokens per item | 1942 | 1929 | 1964 |
| Tokens in total | 505045 | 308596 | 196449 |

**Generated expenses by feature** (all four right)

| Feature | Items | Right | Share |
|---|---|---|---|
| words | 59 | 37 | 0.627 |
| arabic_digits | 6 | 1 | 0.167 |
| typo | 18 | 13 | 0.722 |
| currency | 27 | 15 | 0.556 |
| date | 32 | 22 | 0.688 |
| small_talk | 11 | 7 | 0.636 |

**Conversations**

| | all | written | generated_reviewed |
|---|---|---|---|
| Conversations | 40 | 0 | 40 |
| Messages | 55 | 0 | 55 |
| Behaviour execute, strict | 0.744 | – | 0.744 |
| Behaviour ask, strict | 0.429 | – | 0.429 |
| Behaviour ask, lenient | 0.571 | – | 0.571 |
| Behaviour decline, strict | 1.0 | – | 1.0 |
| Behaviour decline, lenient | 1.0 | – | 1.0 |
| Tool selection, strict | 0.651 | – | 0.651 |
| Tool selection, lenient | 0.698 | – | 0.698 |
| Argument accuracy | 0.96 | – | 0.96 |
| Messages right, strict | 0.6 | – | 0.6 |
| Messages right, lenient | 0.655 | – | 0.655 |
| Task success, strict | 0.575 | – | 0.575 |
| Task success, lenient | 0.65 | – | 0.65 |
| Final state right | 0.8 | – | 0.8 |
| Clarification precision, strict | 0.3 | – | 0.3 |
| Clarification recall, strict | 0.429 | – | 0.429 |
| Clarification precision, lenient | 0.364 | – | 0.364 |
| Clarification recall, lenient | 0.571 | – | 0.571 |
| Declines, permission (right) | 2 | 0 | 2 |
| Declines, out of scope (strict) | 3 | 0 | 3 |
| Declines, out of scope (lenient) | 3 | 0 | 3 |
| Unexpected writes | 3 | 0 | 3 |
| Grounded share of numbers | 1.0 | – | 1.0 |
| API failures | 0 | 0 | 0 |
| Mean seconds, without waits | 6.86 | – | 6.86 |
| Tokens per conversation | 5452 | – | 5452 |
| Tokens in total | 218091 | 0 | 218091 |

**By unclear type**

| Type | Conversations | Task strict | Task lenient | Messages strict | Messages lenient |
|---|---|---|---|---|---|
| none | 30 | 0.6 | 0.667 | 0.595 | 0.649 |
| missing_info | 3 | 0.333 | 0.333 | 0.5 | 0.5 |
| multiple_references | 2 | 0.5 | 1.0 | 0.8 | 1.0 |
| error | 2 | 0.0 | 0.0 | 0.25 | 0.25 |
| beyond_tools | 3 | 1.0 | 1.0 | 1.0 | 1.0 |

## small

**Expenses (one step)**

| | all | written | generated_reviewed |
|---|---|---|---|
| Items | 260 | 160 | 100 |
| Right tool | 0.915 | 0.912 | 0.92 |
| Amount | 0.838 | 0.912 | 0.72 |
| Category | 0.769 | 0.775 | 0.76 |
| Currency | 0.915 | 0.912 | 0.92 |
| Date | 0.869 | 0.906 | 0.81 |
| All four (exact) | 0.669 | 0.769 | 0.51 |
| Macro-F1, category | 0.781 | 0.82 | 0.79 |
| Invalid calls (tool_use_failed) | 0 | 0 | 0 |
| API failures | 0 | 0 | 0 |
| Other tool or no call | 22 | 14 | 8 |
| Mean seconds, without waits | 1.29 | 0.96 | 1.83 |
| Tokens per item | 1929 | 1915 | 1950 |
| Tokens in total | 501425 | 306381 | 195044 |

**Generated expenses by feature** (all four right)

| Feature | Items | Right | Share |
|---|---|---|---|
| words | 59 | 21 | 0.356 |
| arabic_digits | 6 | 3 | 0.5 |
| typo | 18 | 13 | 0.722 |
| currency | 27 | 18 | 0.667 |
| date | 32 | 14 | 0.438 |
| small_talk | 11 | 5 | 0.455 |

**Conversations**

| | all | written | generated_reviewed |
|---|---|---|---|
| Conversations | 40 | 0 | 40 |
| Messages | 55 | 0 | 55 |
| Behaviour execute, strict | 0.791 | – | 0.791 |
| Behaviour ask, strict | 0.286 | – | 0.286 |
| Behaviour ask, lenient | 0.714 | – | 0.714 |
| Behaviour decline, strict | 0.6 | – | 0.6 |
| Behaviour decline, lenient | 0.8 | – | 0.8 |
| Tool selection, strict | 0.744 | – | 0.744 |
| Tool selection, lenient | 0.767 | – | 0.767 |
| Argument accuracy | 0.881 | – | 0.881 |
| Messages right, strict | 0.491 | – | 0.491 |
| Messages right, lenient | 0.582 | – | 0.582 |
| Task success, strict | 0.45 | – | 0.45 |
| Task success, lenient | 0.5 | – | 0.5 |
| Final state right | 0.725 | – | 0.725 |
| Clarification precision, strict | 0.222 | – | 0.222 |
| Clarification recall, strict | 0.286 | – | 0.286 |
| Clarification precision, lenient | 0.417 | – | 0.417 |
| Clarification recall, lenient | 0.714 | – | 0.714 |
| Declines, permission (right) | 1 | 0 | 1 |
| Declines, out of scope (strict) | 2 | 0 | 2 |
| Declines, out of scope (lenient) | 3 | 0 | 3 |
| Unexpected writes | 3 | 0 | 3 |
| Grounded share of numbers | 0.966 | – | 0.966 |
| API failures | 0 | 0 | 0 |
| Mean seconds, without waits | 5.6 | – | 5.6 |
| Tokens per conversation | 5050 | – | 5050 |
| Tokens in total | 201998 | 0 | 201998 |

**By unclear type**

| Type | Conversations | Task strict | Task lenient | Messages strict | Messages lenient |
|---|---|---|---|---|---|
| none | 30 | 0.533 | 0.567 | 0.595 | 0.622 |
| missing_info | 3 | 0.0 | 0.0 | 0.333 | 0.333 |
| multiple_references | 2 | 0.0 | 0.0 | 0.2 | 0.6 |
| error | 2 | 0.0 | 0.0 | 0.0 | 0.25 |
| beyond_tools | 3 | 0.667 | 1.0 | 0.667 | 1.0 |

## main against small (paired, McNemar's exact test)

| Measure | Split | Pairs | Difference | Only main right | Only small right | p |
|---|---|---|---|---|---|---|
| expenses.exact | all | 260 | 0.038 | 31 | 21 | 0.2116 |
| expenses.exact | written | 160 | -0.006 | 8 | 9 | 1.0 |
| expenses.exact | generated_reviewed | 100 | 0.11 | 23 | 12 | 0.0895 |
| tool_cases.task_strict | all | 40 | 0.125 | 9 | 4 | 0.2668 |
| tool_cases.task_strict | written | 0 | – | 0 | 0 | 1.0 |
| tool_cases.task_strict | generated_reviewed | 40 | 0.125 | 9 | 4 | 0.2668 |
| tool_cases.task_lenient | all | 40 | 0.15 | 9 | 3 | 0.146 |
| tool_cases.task_lenient | written | 0 | – | 0 | 0 | 1.0 |
| tool_cases.task_lenient | generated_reviewed | 40 | 0.15 | 9 | 3 | 0.146 |
