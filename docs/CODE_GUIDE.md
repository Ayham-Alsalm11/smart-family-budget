# Code Guide — Family Budget Agent (GP2)

Arabic version of this guide: [CODE_GUIDE_AR.md](CODE_GUIDE_AR.md).

A guide to reading the code: where each file is, what happens to a message, and where each rule lives. Everything here
is taken from the code on branch `gp2-agent`. The specification it implements is
[ARCHITECTURE.md](ARCHITECTURE.md); the § numbers below refer to it.

---

## 1. Folder and file map

### Backend — `backend/app/`

| File | What it is |
|---|---|
| `main.py` | `create_app`: the FastAPI app, its routers, `/health`, start-up (tables, categories, Ollama warm-up, one Groq client) |
| `settings.py` | `Settings`: every setting from the environment and `backend/.env`; `get_settings` |
| `cli.py` | Terminal chat for development (`python -m app.cli`) |
| `textnorm.py` | `normalise`: Arabic normalisation for the yes/no rules and the category keywords |
| `agent/loop.py` | `run_turn`: the ReAct loop of one user message (§6.1, §6.2) |
| `agent/prompts.py` | `build_system_prompt`: the system prompt, the category hints and the correction block (§6.4) |
| `agent/confirm.py` | Confirmation by chat or button: `classify`, `answer_pending`, `answer_action`, `record_answer`, `preview_text` (§6.5) |
| `agent/grounding.py` | `correct_years` and `ungrounded_numbers`: numbers in a reply that no tool result supports (§6.9) |
| `agent/memory.py` | Conversation memory (§6.8): `recent_messages`, `memory_for_model`, `known_expense_ids`, `linked_source_text` |
| `agent/context.py` | `ToolContext`: family, member, role, today and model of a request |
| `api/auth.py` | `POST /auth/register-family`, `/auth/join`, `/auth/login`, `GET /me` |
| `api/chat.py` | `POST /chat` (one agent turn) and `GET /messages` |
| `api/actions.py` | `POST /actions/{id}/confirm` and `/cancel`: the confirmation buttons |
| `api/expenses.py` | `GET /expenses`, `PATCH` and `DELETE /expenses/{id}` |
| `api/summary.py` | `GET /summary`: the dashboard |
| `api/budgets.py` | `GET` and `PUT /budgets` |
| `api/family.py` | Members, invites and family settings (managers) |
| `api/goals.py` | `GET`, `POST` and `DELETE /goals` |
| `api/deps.py` | `ResourceId`, and `get_rag`: the embedder and vector store when both services are up |
| `api/errors.py` | One JSON error shape for the whole API; maps service errors to HTTP statuses |
| `auth/tokens.py` | JWT: `create_token`, `read_token`, `require_secret` |
| `auth/passwords.py` | Password rules and bcrypt: `validate_password`, `hash_password`, `verify_password` |
| `auth/dependencies.py` | FastAPI dependencies: `get_session`, `current_member`, `tool_context` |
| `db/models.py` | The SQLAlchemy tables (§4): `Family`, `Member`, `Invite`, `Category`, `SavingsGoal`, `Expense`, `Budget`, `Message`, `PendingAction`, `Correction`, `ToolLog`, `LlmCall` |
| `db/session.py` | `make_engine` (SQLite with foreign keys), `make_session_factory`, `init_db` |
| `db/categories.py` | The 12 categories from GP1, and `categories_in_text` for search |
| `db/seed.py` | `seed_categories` and the demo family (`python -m app.db.seed`) |
| `llm/client.py` | `GroqClient.chat`: retries, rate limiter, typed errors (§6.3) |
| `rag/embeddings.py` | `OllamaEmbedder`: BGE-M3 embeddings through Ollama |
| `rag/vector_store.py` | `ChromaVectorStore`: collections `expenses` and `corrections`; `scope_filter` |
| `rag/reindex.py` | `python -m app.rag.reindex`: embeds the expenses missing from ChromaDB |
| `services/expenses.py` | Add, get, list, update, delete an expense, with the §5 rules; vector indexing |
| `services/pending.py` | Pending edits and deletions: `request_change`, `execute_action`, `cancel_action` |
| `services/reports.py` | `get_total`, `get_breakdown`, `compare_months`, `monthly_report` |
| `services/budgets.py` | The effective limit (§4), `set_budget`, `check_budget`, `budget_alerts` |
| `services/goals.py` | Savings goals: `create_goal`, `check_goals`, `progress`, `goal_for_expense`, `cancel_goal` |
| `services/insights.py` | `get_insights` and `trend_alerts` for the financial assistant (§7.2) |
| `services/currency.py` | `to_base`, `convert`, `convert_for_family`, amount and rate parsing |
| `services/corrections.py` | Correction memory (§6.7): `record_edit`, `record_correction`, `similar_corrections` |
| `services/periods.py` | `resolve_period`: period keywords to date ranges (§7.4) |
| `services/accounts.py` | Registration, invites, login with lockout, members, family settings (§5) |
| `services/conversation.py` | `recent_conversation`: `GET /messages` with each reply's steps and card |
| `services/errors.py` | `ServiceError` and its subclasses; their `code` is the tool and API error code |
| `tools/schemas.py` | `TOOL_SCHEMAS`: the 15 JSON schemas sent to the model |
| `tools/arguments.py` | The Pydantic argument model of each tool |
| `tools/dispatch.py` | `dispatch`: validate a tool call, call the service, wrap the result (§7) |

### Elsewhere

| Path | What it is |
|---|---|
| `backend/scripts/` | Development runs on real Groq: `smoke_groq`, `measure_tokens`, `api_smoke`, `run_scenarios`; and `seed_demo`, the demo family for presentations (no Groq) |
| `backend/tests/` | pytest for the backend (section 6) |
| `eval/` | The evaluation scripts of RQ1, RQ2 and RQ3 (section 5) and `eval/tests/` |
| `data/eval/` | The frozen evaluation datasets and `manifest.json` (§9.1) |
| `results/` | One folder per evaluation run |
| `web/src/App.tsx` | The routes of the web interface |
| `web/src/api/client.ts` | The only file that calls the backend: one function per path, errors as Arabic text |
| `web/src/auth/` | `session.ts` (token in localStorage), `rules.ts` (§5 account rules), `RequireAuth.tsx` |
| `web/src/pages/` | `ChatPage`, `DashboardPage`, `ExpensesPage`, `BudgetsPage`, `GoalsPage`, `FamilyPage`, `LoginPage`, `RegisterPage`, `JoinPage` |
| `web/src/components/` | `ConfirmationCard`, `AgentSteps`, `AlertBar`, `MarkdownText`, `AppLayout`, form parts, `format.ts`, `categories.ts` |
| `web/src/test/` | Vitest setup and a fake fetch (`http.ts`): no backend, no Groq |
| `baseline/` | GP1, unchanged (the RQ2 baseline) |
| `docker-compose.yml`, `backend/Dockerfile`, `web/Dockerfile` | Deployment (§1.1) |
| `start.ps1`, `stop.ps1` | Start and stop the whole system on Windows with one command, without Docker |
| `.github/workflows/ci.yml` | CI: backend tests, web tests and build, Docker build and `/health` |

---

## 2. The journey of two messages

### 2.1 "دفعت 5000 بنزين"

1. **Web.** `ChatPage` calls `sendMessage` in `web/src/api/client.ts`, which posts `{"message": …}` to `/chat` with
   the token.
2. **API.** `chat` in `backend/app/api/chat.py`. Its dependencies are:
   - `current_member` and `tool_context` (`auth/dependencies.py`), which read the member from the JWT and the
     database and build the `ToolContext`;
   - `get_rag` (`api/deps.py`), which gives the embedder and vector store when Ollama and ChromaDB are up.

   `chat` then calls `run_turn` with the app's one `GroqClient` and `TurnOptions.from_settings`.
3. **Before the model** (`run_turn` in `agent/loop.py`):
   - `recent_messages` reads the member's earlier messages.
   - `waiting_for_an_answer` (`agent/confirm.py`) is false, because the last reply did not ask for a confirmation.
   - The user message is stored as a `Message` row.
   - `memory_for_model` turns the history into chat messages under the token ceiling.
   - `ToolDeps` is built. It holds `source_text` (from `linked_source_text`) and the allowed expense ids (from
     `known_expense_ids`).
   - With the correction memory on, `similar_corrections` (`services/corrections.py`) retrieves up to 3 past
     corrections under `CORRECTIONS_MAX_DISTANCE`.
   - `build_system_prompt` (`agent/prompts.py`) writes the system prompt.
4. **Step 1, the model.** `GroqClient.chat` (`llm/client.py`) waits on the model's `RateLimiter`, then posts the
   messages and `TOOL_SCHEMAS`. Every attempt is written to `llm_calls` through the `record` callback. The model
   returns a native tool call: `add_expense {"amount": 5000, "category": "بنزين ومواصلات"}`.
5. **The tool.** `dispatch` (`tools/dispatch.py`) validates the arguments against `AddExpense` (`tools/arguments.py`)
   and runs `_add_expense`:
   - `goals.goal_for_expense` gives no goal (the category is not "ادخار").
   - `expenses.add_expense` (`services/expenses.py`):
     - takes the family's base currency and today's date, because neither was given;
     - converts the amount with `to_base` (`services/currency.py`);
     - stores the `Expense` under the caller with `created_by_agent=True` and the message as `source_text`;
     - embeds it into the `expenses` collection with `index_expense`. A failure there leaves `embedded_at` empty and
       does not undo the expense.
   - `budgets.check_budget` and `budget_alerts` return the category's alert, if any.

   The result JSON goes to `tool_log` and back to the model.
6. **Step 2, the reply.** The model answers in text. `correct_years` and `ungrounded_numbers` (`agent/grounding.py`)
   find nothing to fix: 5000 is in the tool result. The reply is stored as an assistant `Message` with its tool
   summary (`_summary`, for example `add_expense → #123`), so a later "امسحه" can find the id.
7. **Back to the web.** `chat` returns `reply`, `steps`, `alerts` and `message_id`. `ChatPage` shows the reply
   (`MarkdownText`), the tool steps (`AgentSteps`) and any budget alert (`AlertBar`).

### 2.2 "امسح مصروف البنزين", then "اي"

**First message.**
1. The same path reaches `run_turn` and the model. Following the prompt rule ("find its id with list_expenses or
   search_expenses, take the newest match"), the model calls `list_expenses` with the category, or `search_expenses`.
2. `_expense_ids` (`agent/loop.py`) adds the ids in that result to `deps.known_expense_ids`.
3. The model calls `delete_expense {"expense_id": …}`. In `dispatch`:
   - `_require_known_id` refuses an id the conversation has not shown. This stops a guessed id from targeting an
     unrelated expense.
   - `pending.request_change` (`services/pending.py`):
     - checks ownership through `get_expense`;
     - cancels any older pending action of the member;
     - stores a `PendingAction` that expires in 10 minutes (`CONFIRMATION_MINUTES`).
   - `_delete_expense` raises `ToolFailure("confirmation_required", …)` with the preview and `confirmation_id`.
4. `run_turn` sees `confirmation_required` and ends the turn **without another model call**:
   - `pending_action` is set;
   - the reply is `preview_text` (`agent/confirm.py`), written by the server;
   - the assistant message is stored with `ended_by = "confirmation"`.
5. The web shows the `ConfirmationCard` with confirm and cancel buttons.

**Second message, "اي".**
1. `POST /chat` reaches `run_turn` again.
2. `waiting_for_an_answer` is now true, so `answer_pending` runs:
   - `classify("اي")` returns `"yes"`. It checks for 4 words or fewer, a yes word, no no-word, no digit and no
     negation.
   - The member's newest pending action is loaded.
3. `answer_action` calls `pending.execute_action`:
   - `_open_action` checks that the action is the caller's own, still pending and not expired.
   - `_claim` marks it confirmed with one conditional UPDATE, so that two confirmations cannot both run.
   - `expenses.delete_expense` deletes the row, then the vector.
4. `_finish_without_model` → `record_answer` writes the member's "اي", the server's reply ("تم ✅ حذفت: …",
   `ended_by = "confirmed"`), and a `tool_log` row `confirm_action` at step 0. **The LLM is never called.**
5. Pressing the card's button instead does the same thing:
   - `confirmAction` → `POST /actions/{id}/confirm` (`api/actions.py`) → `answer_action` and `record_answer`;
   - the button's label "تأكيد" is written as the member's message.

---

## 3. The 15 tools

Every handler is in `backend/app/tools/dispatch.py`, registered in `TOOLS`, and its schema is in `tools/schemas.py`.
"Member" means a family member who is not a manager.

| # | Tool | Handler | Service function(s) | Needs confirmation | Who may use it |
|---|---|---|---|---|---|
| 1 | `add_expense` | `_add_expense` | `goals.goal_for_expense`, `expenses.add_expense`, `budgets.check_budget` | No | Everyone; always recorded under the caller |
| 2 | `edit_expense` | `_edit_expense` | `pending.request_change` → later `expenses.update_expense` | **Yes** | Manager: any family expense; member: own only |
| 3 | `delete_expense` | `_delete_expense` | `pending.request_change` → later `expenses.delete_expense` | **Yes** | Manager: any; member: own only |
| 4 | `list_expenses` | `_list_expenses` | `expenses.list_expenses` | No | Manager: all; member: own only |
| 5 | `get_total` | `_get_total` | `reports.get_total` | No | Everyone (family total); a member filter only for managers or "me" |
| 6 | `get_breakdown` | `_get_breakdown` | `reports.get_breakdown` | No | Everyone by category; by member: managers only |
| 7 | `compare_months` | `_compare_months` | `reports.compare_months` | No | Everyone (family level) |
| 8 | `search_expenses` | `_search_expenses` | `ChromaVectorStore.query`, `expenses.get_expense`, `expenses.list_expenses` | No | Manager: all; member: own only |
| 9 | `check_budget` | `_check_budget` | `budgets.check_budget` | No | Everyone (family level) |
| 10 | `set_budget` | `_set_budget` | `budgets.set_budget` | No | **Managers only** (also in `MANAGER_TOOLS`) |
| 11 | `set_savings_goal` | `_set_savings_goal` | `goals.create_goal` | No | **Managers only** (also in `MANAGER_TOOLS`) |
| 12 | `check_savings_goal` | `_check_savings_goal` | `goals.check_goals` | No | Everyone |
| 13 | `get_insights` | `_get_insights` | `insights.get_insights` | No | Everyone (family level) |
| 14 | `ask_clarification` | `_ask_clarification` | — (returns the question; ends the turn) | No | Everyone |
| 15 | `convert_currency` | `_convert_currency` | `currency.convert_for_family` | No | Everyone (read-only, the family's rates) |

---

## 4. How the main mechanisms work

### Confirmation (§6.5)

- The model cannot run an edit or a deletion. The schemas have no `confirmation_id`, and `edit_expense` and
  `delete_expense` only create a `PendingAction` (`services/pending.py:request_change`).
- `run_turn` ends the turn as soon as a tool answers `confirmation_required`. The preview text is the server's
  (`agent/confirm.py:preview_text`).
- A person runs the action in one of two ways. Both go through `answer_action` → `execute_action`:
  - a button (`api/actions.py`);
  - a short yes or no in chat (`answer_pending`, with `classify`).
- `execute_action` re-checks ownership, status and expiry. `_claim` uses one conditional UPDATE against double
  execution.
- A member has at most one pending action. Any other message in between ends the link, because
  `waiting_for_an_answer` looks only at the last assistant message.

### Grounding (§6.9)

- `agent/grounding.py` normalises the reply's numbers: Arabic digits, separators, ألف and مليون.
- `collect_evidence` gathers what supports them:
  - the numbers of the tool results;
  - the ratios inside each result object;
  - the years of dates;
  - the user's own message.
- `ungrounded_numbers` flags any reply number without support. A rounded number passes within half its shown
  precision; a percentage within ±0.1.
- `correct_years` first fixes a date whose month and day appear in the results with another year.
- In `run_turn`, a flagged reply gets **one** repair request (`REPAIR_REQUEST`, setting `GROUNDING_REPAIR`). If the
  repair call itself fails (an error, the step limit or an empty reply), the first reply is kept.
- Anything still flagged is logged as a `grounding` row in `tool_log`.

### Permissions (§5)

- The family, member and role come only from the token and the database. `auth/dependencies.py:tool_context` builds
  `ToolContext`; the model cannot choose them.
- The rules live in `services/`, so the tools and the REST API cannot differ:
  - `_load_expense` in `services/expenses.py` allows a member only their own expenses;
  - `resolve_member_filter` refuses other members' names to a member;
  - `set_budget`, `create_goal`, `cancel_goal` and the `accounts` functions call `is_manager`.
- Another family's record answers `NotFoundError` (404), so its existence is not revealed.
- `dispatch` refuses `MANAGER_TOOLS` to a member before validating the arguments. Otherwise the model would ask the
  member for an argument of an action they cannot take.
- Vector queries are scoped by `rag/vector_store.py:scope_filter`. Corrections are checked again in SQL
  (`similar_corrections`).
- Passwords are hashed with bcrypt (`auth/passwords.py`). Login uses a lockout counter (`services/accounts.py:login`).
- Tokens are HS256 JWTs (`auth/tokens.py`). `require_secret` refuses a `JWT_SECRET` shorter than 32 characters.

### Conversation memory (§6.8)

- `agent/memory.py:recent_messages` reads the member's own messages: the last `MEMORY_MESSAGES` (10) within
  `MEMORY_HOURS` (24).
- `memory_for_model` drops the oldest ones above `MEMORY_MAX_TOKENS` (600).
- `_to_chat` cuts a long reply to 300 characters and appends its tool summary in brackets. This is how
  "امسح التاني" reaches an id.
- `known_expense_ids` builds the set of ids an edit or deletion may use. It counts the ids in the summaries actually
  sent and the ids the user marked ("#65", "رقم 65").
- After a clarification, `linked_source_text` stores "<original message> ← <answer>" as the expense's `source_text`.

### Correction memory (§6.7) and the threshold 0.54

- **Recording.** `services/expenses.py:update_expense` calls `services/corrections.py:record_edit` after every saved
  edit. This covers a confirmed chat edit, the confirm button and `PATCH`.
  - A correction is recorded only for an expense the agent created, with its `source_text`, when a decisive field
    changed (category, amount, currency or date).
  - `record_correction` writes the `corrections` row and its vector in the `corrections` collection.
- **Retrieval.** `similar_corrections` embeds the new message and takes the 3 nearest (`CORRECTIONS_K`) within the
  caller's scope, keeping those at or under `CORRECTIONS_MAX_DISTANCE`.
- **In the prompt.** `build_system_prompt` adds one line per correction (`example_line`), under a header that says the
  family's correction wins over the keyword list.
- **The threshold.** 0.54, in `backend/app/settings.py`, was chosen by `eval/tune_corrections.py` (decision F2):
  - It replays the RQ3 run's real retrieval on the **dev** split only (`replay_order`, `replay`): the run's step
    order with seed 42, every habit step leaving a correction, the nearest 3 kept under each threshold.
  - `choose` takes the **smallest** threshold with the highest share of habit steps that receive a correction of
    their own habit. Smaller is preferred because a wrong example can do harm.
  - At 0.54, 8 of 12 eligible dev habit steps reach their habit. The test split is never read.
  - The output is in `results/tune_corrections_20261225_192306/`.
  - The earlier pair tuning (0.4598, decision F) is still reported, but it does not match how the run retrieves.
- **The runners.** `run_rq1` and `run_rq2` switch the memory off explicitly; RQ3 compares off against on.

### Currency conversion (§4, D10, §7.3)

- `services/currency.py`. Each currency has a value in new SYP (`_in_new_syp`):
  - old ↔ new pound is fixed: 1 new = 100 old;
  - USD uses the family's `usd_rate` (new SYP per 1 USD), set by a manager.
- **Expenses.** `to_base` converts each expense to the base currency. Both `amount` and `amount_base` are stored, with
  `rate_to_base`, so later rate changes never alter old expenses. Every sum is over `amount_base`
  (`services/reports.py`).
- **`convert_currency`.** `convert_for_family` converts between any two currencies. The rate is in the result, so the
  number the agent states is grounded.
- Without a USD rate, a conversion that needs one is `missing_fields`.

---

## 5. The evaluation scripts

All run from the repository root in `backend/.venv` as `python -m eval.<name>`. The exception is the three `gp1_*`
scripts, which run in GP1's root `venv`. The official commands are in `eval/README.md`.

| Script | What it does or measures | Output |
|---|---|---|
| `eval/generate_eval_db.py` | The neutral records, then the GP2 and GP1 evaluation databases (§9.2) | `data/eval/generated/` (untracked) |
| `eval/gp1_build.py` | GP1's evaluation database and ChromaDB, with GP1's own code | `data/eval/generated/` |
| `eval/questions.py` | The 10 numeric question types and their reference answers in pandas | used by `run_rq2` |
| `eval/scoring.py` | The numeric scorer shared by both systems (§9.3) | used by the runners |
| `eval/run_rq2.py` | **RQ2:** the same numeric questions on the agent and on GP1, on the same records | `results/rq2_<timestamp>/` |
| `eval/gp1_answer.py`, `gp1_http.py` | GP1's side of RQ2, and the logging of its Groq requests | read by `run_rq2` |
| `eval/run_rq1.py` | **RQ1:** `gpt-oss-120b` against `gpt-oss-20b` in the same agent: expenses in one step, conversations through `run_turn` | `results/rq1_<timestamp>/` |
| `eval/expectations.py` | Expected tool calls (strict and lenient) for judging RQ1 items | used by `run_rq1` |
| `eval/rq1_summary.py` | The RQ1 summary per source, with McNemar's exact test | `summary.json`, `summary.md` in the run folder |
| `eval/build_rq3.py` | Builds the RQ3 correction sequences from the reviewed data | `data/eval/correction_sequences.jsonl` |
| `eval/run_rq3.py` | **RQ3:** correction memory off against on, on hidden family habits (seed 42 order) | `results/rq3_<timestamp>/items.jsonl` and summary |
| `eval/rq3_summary.py` | The RQ3 summary: off against on | in the run folder |
| `eval/tune_corrections.py` | Tunes `CORRECTIONS_MAX_DISTANCE` on the RQ3 dev split (Ollama only) | `results/tune_corrections_<timestamp>/` |
| `eval/check_truncation.py`, `gp1_truncation.py` | Whether GP1's parser is cut at `max_tokens=200` on `gpt-oss-120b` (§3.1) | `results/gp1_truncation_<timestamp>/` |
| `eval/datasets.py` | The label vocabulary of `data/eval/`, its checks, loaders and the manifest | `data/eval/manifest.json` |
| `backend/scripts/smoke_groq.py`, `measure_tokens.py`, `api_smoke.py`, `run_scenarios.py` | Development measurements on real Groq (§13) | `backend/data/measurements/` (untracked) |

`run_rq3` checks that `backend/app` matches the tag `eval-agent-v2` before it runs.

---

## 6. Tests

| Where | What | How to run |
|---|---|---|
| `backend/tests/` | Services, tools, permissions through the API, the agent loop with a fake LLM (`fake_llm.py`), the LLM client, grounding, confirmation, memory, corrections, currency, scripts | from the root: `backend\.venv\Scripts\python -m pytest` |
| `eval/tests/` | Datasets, scorers, runners and summaries, the RQ3 builder and the tuning | the same command (`pytest.ini` collects both folders) |
| `backend/tests/test_integration.py` | Against the real Ollama and ChromaDB; marked `integration`, not run by default | `backend\.venv\Scripts\python -m pytest -m integration` |
| `web/src/**/*.test.ts(x)` | Pages, components and the API client with a fake fetch (Vitest) | `cd web` then `npm test` |

- No test calls Groq. `pytest.ini` deselects `integration` and never collects `baseline/tests`.
- At the time of writing:
  - pytest: 1253 passed, 2 deselected;
  - web: 76 tests in 11 files.
- CI (`.github/workflows/ci.yml`) runs both suites on every push to `gp2-agent` and `comments-app`.

---

## 7. Likely committee questions

1. **How do you stop the LLM from inventing numbers?**
   - Every number comes from a SQL query inside a tool (D3).
   - The reply's numbers are checked against the tool results by `ungrounded_numbers`, with one repair request.
   - Code: `backend/app/agent/grounding.py`, and `run_turn` in `agent/loop.py`.
2. **Can the model delete an expense by itself?**
   - No. `delete_expense` only creates a `PendingAction`.
   - Only a button or a clear "اي" runs it, through `execute_action`.
   - Code: `services/pending.py`, `agent/confirm.py`.
3. **What if the model guesses an expense id?**
   - `_require_known_id` rejects any id the conversation has not shown.
   - Code: `tools/dispatch.py`, `agent/memory.py:known_expense_ids`.
4. **Can a member see another member's expenses by asking the agent?**
   - No. The role comes from the token, and the services check it.
   - Searches are scoped by `scope_filter`.
   - Code: `services/expenses.py:_load_expense`, `resolve_member_filter`, `rag/vector_store.py`.
5. **Why a hand-written loop instead of a framework?**
   - Every step must be traceable and logged (`tool_log`, `llm_calls`).
   - The loop is about 200 lines of plain Python.
   - Code: `agent/loop.py:run_turn`.
6. **What happens when Groq fails or rate-limits?**
   - Timeouts, 5xx and 429 are retried with backoff.
   - A limiter keeps requests under the tokens-per-minute limit.
   - After the last attempt the user gets an apology, never a crash.
   - Code: `llm/client.py:GroqClient.chat`, `RateLimiter`.
7. **What if Ollama or ChromaDB is down?**
   - Expenses are still recorded, and search answers `not_available`.
   - The correction memory returns nothing, and `/health` reports `degraded`.
   - Code: `api/deps.py:get_rag`, `services/expenses.py:index_expense`, `main.py`.
8. **How is "yes" recognised without the model?**
   - By fixed word lists after normalisation, with at most 4 words and no digits.
   - A negation is never a yes.
   - Code: `agent/confirm.py:classify`.
9. **How does the correction memory learn, and how was 0.54 chosen?**
   - An edit of an agent-created expense records a correction.
   - Similar messages retrieve it into the prompt.
   - 0.54 is the smallest threshold that maximises the reached habit steps in a replay on the dev split.
   - Code: `services/corrections.py`, `eval/tune_corrections.py`.
10. **How are currencies handled?**
    - Old ↔ new is fixed at 100; USD uses the family's rate.
    - Each expense keeps its own `rate_to_base`.
    - Code: `services/currency.py`.
11. **How do you compare against GP1 fairly?**
    - The same records go into both databases, the same questions, and one independent scorer.
    - GP1 runs unchanged.
    - Code: `eval/generate_eval_db.py`, `eval/run_rq2.py`, `eval/scoring.py`.
12. **How does the agent remember context like "امسح التاني"?**
    - The member's recent messages are sent with each reply's tool summary (expense ids).
    - Code: `agent/memory.py`.
13. **How are passwords and sessions protected?**
    - Passwords use bcrypt with 12 rounds.
    - Login is locked after 5 failures.
    - Tokens are JWTs that carry only the member id, and the role is re-read from the database.
    - Code: `auth/passwords.py`, `auth/tokens.py`, `services/accounts.py:login`.
14. **What does each tool return when something is wrong?**
    - Always `{"ok": false, "error": {"code", "message"}}`, with codes such as `missing_fields`, `forbidden`,
      `not_found` and `confirmation_required`, so the model can react.
    - Code: `tools/dispatch.py:dispatch`, `services/errors.py`.
15. **How is the system deployed and tested?**
    - Docker Compose runs api, chroma and web; Ollama stays on the host.
    - GitHub Actions runs pytest, the web tests and build, the Docker build and a `/health` check.
    - Code: `docker-compose.yml`, `.github/workflows/ci.yml`, ARCHITECTURE §1.1.
