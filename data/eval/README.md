# Evaluation data: labelling guidelines

These files are the test sets of the Family Budget Agent (docs/ARCHITECTURE.md §9.1). They were **frozen on
12 December 2026** (`manifest.json` holds each file's SHA-256), and are evaluated against the agent of commit
`9a708b3` (version 2.0, 14 tools). No item may be edited after freezing; a problem found later is reported as a
finding, not fixed in the data.

| File | Items | Source |
|---|---|---|
| `expenses.jsonl` | 260 expense messages | 160 written for GP1 (`GP1-E001`…`GP1-E160`) + 100 generated and reviewed (`G-E001`…`G-E100`) |
| `tool_cases.jsonl` | 40 conversations, 55 messages | generated and reviewed (`G-C01`…`G-C40`) |
| `numeric_questions.jsonl` | 20 questions, 2 per type | generated and reviewed (`G-N01`…`G-N20`) |
| `pilot_numeric_questions.jsonl` | 10 questions | written by Claude Code in step 8a to try the machinery; never part of the results |
| `generation_spec.txt` | | the exact specification the generated items came from |
| `review/generated_review_2026-12-12.xlsx` | | the student's review sheet |

## The labels are meanings, not tool calls

A label says what a message means to a Syrian reader. It never names a tool, an argument or the system prompt, so the
same data could test another design. `eval/expectations.py` turns each meaning into the tool calls the agent should
make, in one table.

## The 12 categories

The names are those of `backend/app/db/categories.py`, taken from GP1. The generation specification defines them as:

| Category | Covers |
|---|---|
| أكل وشرب | groceries, bread, vegetables, meat, dairy, restaurants, take-away, coffee and tea for the house |
| بنزين ومواصلات | fuel, taxi, microbus, bus, car costs such as tyres and car oil, heating diesel, gas cylinders |
| فواتير | electricity, water, internet, mobile and landline bills, subscriptions |
| إيجار | rent of the house or flat |
| صحة | doctor, pharmacy, medicine, lab tests, x-rays, dentist, hospital |
| تعليم | school and university fees, courses, books, stationery |
| ملابس | clothes and shoes |
| ترفيه | outings, cafés, cinema, trips, games, gym, swimming pool |
| ادخار | money put aside as savings |
| هدايا ومناسبات | gifts, weddings, engagements, Eid, having guests over |
| صيانة | home repairs: plumber, electrician, carpenter, painting, installations |
| متفرقات | anything that fits none of the above |

GP1's 160 sentences keep GP1's own labels, which sometimes follow other rules: gas and heating diesel under فواتير,
car repair under صيانة. They are kept unchanged, because they are GP1's published test set (§3.1).

## Expense messages (`expenses.jsonl`)

```json
{"id": "G-E001", "text": "…", "expected": {"amount": 80, "currency": "new_pound", "category": "أكل وشرب", "date": "today"},
 "source": "generated_reviewed", "second_check": null, "description": "خبز", "features": ["words", "currency"], "review": "accepted"}
```

- `amount`: a plain number in the currency the writer meant (fifty dollars → 50).
- `currency`: `unspecified` (no currency named: the family's base currency), `old_pound`, `new_pound` or `dollar`.
- `date`: `today` (no date, or today), `days_ago:N` (N days before today; yesterday = `days_ago:1`), or
  `weekday:<day>` (the latest such day **before** today, never today itself).
- `source`: `written` (written by people: GP1's sentences) or `generated_reviewed` (below).
- `second_check`: the second annotator's verdict; `null` for now.
- Generated items also keep `description`, `features` (`words`, `arabic_digits`, `typo`, `currency`, `date`,
  `small_talk`), `review`, and for the one corrected item `original_text` and `review_note`.
- GP1's sentences name no currency and no date, so they are `unspecified` and `today`. This was checked by script
  (`python -m eval.datasets --inspect`); the one doubtful sentence is `GP1-E108` ("كهربا الشهر الماضي"), which names the
  month the bill was for.

## Conversations (`tool_cases.jsonl`)

`who` is `manager` (أبو سامر) or `member` (أم سامر). `setup` lists the expenses recorded before the conversation, each
with a `ref` (a, b, c …), its owner, and a date label (`days_ago:N` up to 60). Each message has one `expect`:

- `{"behavior": "execute", "meanings": [ … ]}`: the assistant should do what is asked; several meanings in the order said.
- `{"behavior": "ask", "ask_about": "amount|category|currency|which_expense|date|other", "note": "…"}`: it should ask
  before doing anything.
- `{"behavior": "decline", "reason": "out_of_scope|permission"}`: it should politely refuse.

| Meaning | Fields | Means |
|---|---|---|
| `record` | amount, currency, category, date, description | record one expense |
| `total` | period, category, member | how much was spent |
| `breakdown` | period, by (`category` or `member`) | spending split by category or member |
| `compare` | month_a, month_b, category | two months side by side |
| `find` | about, period | find an expense by shop, person or item |
| `list` | period, category | show the expenses |
| `budget_left` | category, month | what is left of a budget |
| `set_limit` | category, amount, currency, month (none = every month) | set a monthly limit |
| `change` | target (a setup ref), changes | change an existing expense |
| `remove` | target | delete an existing expense |
| `confirm` / `cancel` | | the user's answer to the confirmation question |
| `advice` | | how to save money or cut spending |

Values: `member` is `أبو سامر`, `أم سامر` or `self`; `period` is a keyword (`today` … `this_year`) or `month:N`; `month`,
`month_a`, `month_b` are `this_month`, `last_month` or `month:N` (the latest month N that is not in the future). When a
message answers the assistant's question, its `expect` is the whole request, not only the missing piece.
`unclear_type` is `none`, or one of the four unclear types of *Learning to Ask*: `missing_info`, `multiple_references`,
`error`, `beyond_tools`.

## Numeric questions (`numeric_questions.jsonl`)

`{"id", "type", "question", "params", "source"}`, with the 10 types of `eval/questions.py`; the reference answer is
computed from the evaluation database when a run starts, never written here.

## How the generated items were made

On 12 December 2026 a language model wrote them in a new conversation without memory, from `generation_spec.txt`. The
specification describes the family, the categories and the labels, and does not mention the agent's tools or its
prompt, so the items were not written for this system.

## Review

The student read all 160 generated items (100 expenses, 40 conversations, 20 questions), accepted 159 and corrected
one: `G-E081`, whose first words resembled the example in the agent's prompt ("طلبنا بيتزا …"); its original text is
kept in `original_text`. Nothing was deleted. The review sheet is `review/generated_review_2026-12-12.xlsx`.

Because Report Part 1 says the test set is written by people, every result is reported three times: for all items,
for `written` and for `generated_reviewed`.

## Second annotator

Not done yet: `second_check` is `null` on every item. A sample of 20–30 % is planned (§9.1).

## Overlap check

No item repeats the prompt's example or a pilot question. One item repeats a chat-page example: `GP1-E001`
("دفعت 5000 بنزين") was used as the first example of the chat page in step 9a. That example is never sent to the model,
and GP1's file is frozen, so the item stays; `eval/tests/test_datasets.py` accepts this one overlap and no other.
