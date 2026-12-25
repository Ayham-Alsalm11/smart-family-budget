# Evaluation data: labelling guidelines

These files are the test sets of the Family Budget Agent (docs/ARCHITECTURE.md §9.1). They were **frozen on
12 December 2026** (`manifest.json` holds each file's SHA-256), and are evaluated against the agent of commit
`9a708b3` (version 2.0, 14 tools). No item may be edited after freezing; a problem found later is reported as a
finding, not fixed in the data. The one exception was decided by the student before any official run: **labels
version 2** (13 December 2026), one category rule for home energy, cars and repairs, which changed six labels and no
text (below).

| File | Items | Source |
|---|---|---|
| `expenses.jsonl` | 260 expense messages | 160 written for GP1 (`GP1-E001`…`GP1-E160`) + 100 generated and reviewed (`G-E001`…`G-E100`) |
| `tool_cases.jsonl` | 40 conversations, 55 messages | generated and reviewed (`G-C01`…`G-C40`) |
| `numeric_questions.jsonl` | 20 questions, 2 per type | generated and reviewed (`G-N01`…`G-N20`) |
| `pilot_numeric_questions.jsonl` | 10 questions | written by Claude Code in step 8a to try the machinery; never part of the results |
| `generation_spec.txt` | | the exact specification the generated items came from |
| `review/generated_review_2026-12-12.xlsx` | | the student's review sheet |
| `rq3_generated.jsonl` | 64 habit messages, 16 per habit | generated and reviewed (`R-E01`…`R-E64`), RQ3, frozen on 25 December 2026 |
| `rq3_generation_spec.txt` | | the exact specification the RQ3 messages came from |
| `review/rq3_review_2026-12-25.xlsx` | | the student's review sheet of the RQ3 messages |
| `correction_sequences.jsonl` | 96 steps: dev 16 + 16 neutral, test 48 + 16 neutral | built by `eval/build_rq3.py` from the two message files |

## The labels are meanings, not tool calls

A label says what a message means to a Syrian reader. It never names a tool, an argument or the system prompt, so the
same data could test another design. `eval/expectations.py` turns each meaning into the tool calls the agent should
make, in one table.

## The 12 categories

The names are those of `backend/app/db/categories.py`, taken from GP1. The generation specification defines them as:

| Category | Covers |
|---|---|
| أكل وشرب | groceries, bread, vegetables, meat, dairy, restaurants, take-away, coffee and tea for the house |
| بنزين ومواصلات | fuel, taxi, microbus, bus, car costs such as tyres and car oil, ~~heating diesel, gas cylinders~~ (replaced by the one rule below) |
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

### The one rule for home energy, cars and repairs (labels version 2, 13 December 2026)

The student's own rule, the one behind GP1's sentences, applies to every item and every setup expense:

1. **Home energy → فواتير:** a gas cylinder, heating diesel, fuel or diesel for the generator, the ampere subscription.
2. **Everything about the car and getting around → بنزين ومواصلات:** the car's fuel, oil, tyres, repairs and servicing.
3. **Repairs to the home and its devices → صيانة:** plumber, electrician, painter, installations, the phone, home
   appliances.

**Why:** the student's categories for GP1's sentences were the clearer ones, while the generation specification
followed the keyword list in GP1's code (`config.py`), which puts gas and diesel under transport. The two sets
therefore disagreed. **When:** before any official run; the small trial of step 8c (`results/rq1_20261212_182541/`)
held none of the changed items. `generation_spec.txt` stays as it is, because it is the document the items were really
generated from: its definition of category 2 ("heating diesel, gas cylinders" under بنزين ومواصلات) is replaced by
this rule.

Each changed item keeps its old value in `label_change` (field, old, new, rule, date); `eval/datasets.py` holds the same
list (`LABEL_CHANGES`). No text was changed, only labels.

| Item | Field | Text | Old | New | Rule |
|---|---|---|---|---|---|
| GP1-E032 | expected.category | صلّحت السيارة بـ 35000 | صيانة | بنزين ومواصلات | 2 |
| G-E029 | expected.category | امبارح بالليل اخدت جرة غاز … | بنزين ومواصلات | فواتير | 1 |
| G-E037 | expected.category | عبينا مازوت للصوبيا … | بنزين ومواصلات | فواتير | 1 |
| G-E043 | expected.category | … صلحت شاشة الموبايل … | متفرقات | صيانة | 3 |
| G-C26 | turns[0].expect.meanings[2].category | … وعبيت مازوت بخمسمية الف (heating diesel) | بنزين ومواصلات | فواتير | 1 |
| G-C34 | setup[ref=a].category | the setup expense "جرة غاز" | بنزين ومواصلات | فواتير | 1 |

Checked and already following the rule (found by a keyword search, then read one by one): gas and diesel under
فواتير in GP1-E037, E053, E093, E115, E123 and G-E054 (ampere subscription); car costs under بنزين ومواصلات in GP1-E071,
E114, E132, E142, E147, E153 and G-E049, E056, E078, E087; home and device repairs under صيانة in GP1-E015, E040, E050,
E059, E068, E079, E090, E097, E106, E120, E129, E139, E150, E160 and G-E008, E023, E039, E051, E066, E080, E091, and in
the conversations G-C22, G-C28 and G-C37. GP1-E053 ("عبيت مازوت") does not say what the diesel is for; GP1's label
فواتير fits rule 1 and stays.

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
- `label_change` (only on relabelled items, expenses and conversations alike): a list of {field, old, new, rule,
  date} from labels version 2.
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

## RQ3: hidden family habits (frozen on 25 December 2026)

RQ3 asks whether the correction memory (docs/ARCHITECTURE.md §6.7) learns what a family means by its own words. The
family of RQ1 has four **hidden habits** that break the shared category rule above:

| Habit (`kind`) | The family's category | The shared rule's category (`common_category`) |
|---|---|---|
| `cafe`: sitting at a café: coffee, tea, juice or argileh there | أكل وشرب | ترفيه |
| `school_ride`: a pupil's or student's ride to school or university | تعليم | بنزين ومواصلات |
| `guests`: what was bought or paid because guests came | أكل وشرب | هدايا ومناسبات |
| `tobacco`: cigarettes and tobacco bought to smoke, argileh tobacco or coal | ترفيه | متفرقات |

These files are evaluated against the agent of the tag `eval-agent-v2` (version 2.6, 15 tools), not `9a708b3`.

**Generation.** On 25 December 2026 a language model wrote the 64 messages (16 per habit) in a new conversation without
memory, from `rq3_generation_spec.txt`, which describes the family and the labels and names neither the tools nor the
prompt. The fields are those of the generated expenses: `id`, `text`, `kind`, `amount`, `currency`, `date`,
`description`, `features`, `source` (`generated_reviewed`) and `review`.

**Review.** The student read all 64 (`review/rq3_review_2026-12-25.xlsx`) and accepted them unchanged (`review` =
`accepted`); nothing was corrected or deleted. A script then checked them: 16 of each habit, the currency and date
labels of `expenses.jsonl`, known features that match the labels, unique ids and texts, and no overlap with
`expenses.jsonl`, the prompt's example, the chat-page examples or the pilot questions. It found no problem. 35 of the
64 messages name no habit word (an indirect description, as the specification asks). Many `guests` messages are food
bought for the guests, so a model may choose أكل وشرب for them without any memory.

**Split** (`python -m eval.build_rq3`, seed 9, written once with LF line ends; it refuses to overwrite the file):
- **dev:** 4 messages of each habit (16) and 16 neutral messages, only for tuning the distance threshold
  (`eval/tune_corrections.py`, BGE-M3, no language model);
- **test:** the other 12 of each habit (48) and 16 other neutral messages, the 64 steps of the RQ3 run;
- **neutral** messages come from `expenses.jsonl` with their gold label: in test 4 of أكل وشرب and 4 of ترفيه (to see
  whether the memory harms them) and 8 of other categories; none mentions a café, a school, guests or smoking (a
  word list after normalisation and the clitics, which leaves out 18 of the 260 sentences).

Each line of `correction_sequences.jsonl` has `id`, `split`, `kind` (a habit or `neutral`), `text`, `expected`
{amount, currency, category = the family's, date}, `common_category`, `description`, `features` and `source`.

**Threshold.** Tuned on dev only, without any language model. Pairs of messages gave 0.4598 (F1 0.154,
`results/tune_corrections_20261225_185814/`); the value used, 0.54, comes from a replay of the run's retrieval in the
run's order (`results/tune_corrections_20261225_192306/`): 8 of 12 habit steps reached a correction of their habit,
and a neutral step received 2.25 corrections on average. BGE-M3 separates the habits poorly, which RQ3 reports as it
is.

## Second annotator

Not done yet: `second_check` is `null` on every item. A sample of 20–30 % is planned (§9.1).

## Overlap check

No item repeats the prompt's example or a pilot question. One item repeats a chat-page example: `GP1-E001`
("دفعت 5000 بنزين") was used as the first example of the chat page in step 9a. That example is never sent to the model,
and GP1's file is frozen, so the item stays; `eval/tests/test_datasets.py` accepts this one overlap and no other.
