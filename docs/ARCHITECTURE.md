# Family Budget Agent — Architecture Specification

**Project:** Family Budget Agent (Graduation Project 2)
**Author:** Ayham Al-Salem · **Supervisors:** Dr. Nisreen Sulayman, Eng. Zainab Baghdadi
**Version:** 2.9 · 29 December 2026 · **Branch:** `gp2-agent` · Changes since 1.0 are listed in §14.

This document turns the methodology of *Report Part 1* (Chapter 4) into a specification that the code is written from. It records every architectural decision taken after Seminar 1. When the code and this document disagree, fix one of them; do not leave them out of sync.

---

## 0. Decisions

| # | Decision |
|---|---|
| D1 | Build on the Graduation Project 1 (GP1) repository. GP1 is moved unchanged into `baseline/` and stays runnable: it is the baseline for RQ2. |
| D2 | The fixed pipeline is replaced by a ReAct tool-calling agent. **`openai/gpt-oss-120b`** through the Groq API is the main model; **`openai/gpt-oss-20b`**, from the same family, is compared in the same agent. No fine-tuning. *Why not Llama, as planned in Report Part 1:* Groq withdrew Llama 3.3 70B and Llama 3.1 8B from its free and developer tiers on 16 August 2026 (enterprise only); the project's key gets 404 for both. Groq names the two gpt-oss models as their replacements. |
| D14 | The project runs on **Groq's free tier** only (no payment possible). Every design and evaluation choice must fit its per-model limits (§9.5). |
| D3 | Every number is computed by SQL inside a tool. The LLM never produces a number that a tool did not return. |
| D4 | Three services under Docker Compose: `web` (React behind nginx), `api` (FastAPI) and `chroma` (ChromaDB). Ollama, which serves BGE-M3, runs on the host outside the containers, because of the laptop's memory (§1.1). |
| D5 | Family accounts: one family, several members. Two roles: **manager** and **member**. Members join with an invite code created by a manager. |
| D6 | Visibility: a manager sees and manages everything. A member sees and edits only their own expenses, and sees family-level totals, budgets and goals (not other members' expenses). |
| D7 | Permissions are enforced inside the service layer. The family and the member are injected by the server from the login token; the LLM can never choose them. |
| D8 | The agent is also a household financial assistant: budget and trend alerts, savings goals, and advice built only from the family's own numbers. No investment or loan advice. |
| D9 | Advice has no separate tool: the agent calls the data tools first and advises from their results. The unsourced percentages in GP1's prompt are removed. |
| D10 | Currencies: old Syrian pound, new Syrian pound and US dollar. Old ↔ new is fixed (two zeros removed: 1 new = 100 old). The USD rate is set by the family manager, not fetched from the internet. |
| D11 | Scope is frozen by the priorities in §11. A lower priority never starts before the higher one works. If time runs short, cut from the bottom. |
| D12 | The baseline is frozen: its bugs are **not** fixed, because they are part of what RQ2 measures. Its only changes are environment overrides (§3.1): two for paths, and, from step 8, one for the model name, because GP1 hard-codes the Llama ID that Groq no longer serves. It keeps the existing root `venv/`; GP2 uses its own `backend/.venv`. |
| D13 | Git history is not rewritten (the large `venv` files from the first commit stay), so that `gp1-final` and the repository link already given to the university remain valid. |

---

## 1. System overview

```mermaid
flowchart LR
    U[Family member<br/>browser] --> W[web<br/>React + nginx]
    W -- HTTPS / JSON --> A[api<br/>FastAPI]
    A --> DB[(SQLite<br/>volume)]
    A -- HTTP --> V[chroma<br/>ChromaDB server]
    A -- HTTP --> E[Ollama on the host<br/>BGE-M3]
    A -- HTTPS --> G[Groq API · free tier<br/>gpt-oss-120b / gpt-oss-20b]
```

| Service | Contents | Host port | Persistent data |
|---|---|---|---|
| `web` | React SPA built with Vite, served by nginx; Arabic, right-to-left | 5173 | — |
| `api` | FastAPI: auth, REST API, agent loop, tools, services, SQLite access, Groq client | 8000 | the folder `backend/data` (`fba.db`) |
| `chroma` | ChromaDB in server mode; collections `expenses` and `corrections` | 8001 | named volume `chroma-data` |
| Ollama (not a container) | Serves `bge-m3` (1024-dimensional vectors) on the host machine | 11434 | Ollama's own model folder |

The three containers publish their ports on the host. Secrets (`GROQ_API_KEY`, `JWT_SECRET`) come from `backend/.env`, never from the UI and never from the repository.

**During development** the services run without Docker, all at once with `start.ps1` (`stop.ps1` closes them) or one by one: `uvicorn` for the API, `chroma run` for ChromaDB (from `backend/.venv`), `ollama serve`, and `npm run dev` for React. Ollama is warmed up at API start-up with one embedding request, because the first request after a cold start takes about 30 seconds. Every `/api/embed` request, the warm-up included, sends `keep_alive` from `OLLAMA_KEEP_ALIVE` (default `60m`): by default Ollama unloads the model after 5 idle minutes, and the first expense after that took 13.9 s in the student's trial. It is not "forever", because the laptop has 7.7 GB of memory. Until React exists, the agent is tested through a small CLI (`python -m app.cli`) and FastAPI's built-in Swagger page (`/docs`). GP1's Streamlit app remains available inside `baseline/` for demonstrating the old system.

### 1.1 Deployment with Docker (step 10a)

`docker-compose.yml` at the root, `backend/Dockerfile`, `web/Dockerfile` with `web/nginx.conf`, and a `.dockerignore`
in each folder. There are three containers, as in D4 and the table above.

| Compose service | Image | Host port | Persistent data |
|---|---|---|---|
| `api` | `python:3.12-slim` + `backend/requirements.txt` + `backend/app`; runs as a non-root user; `uvicorn` on 0.0.0.0:8000 | 8000 | `backend/data` mounted at `/app/data` (`fba.db`) |
| `chroma` | `chromadb/chroma:1.5.7`, the same version as the client | 8001 | named volume `chroma-data` |
| `web` | built by `node:26-slim` (`npm ci`, `npm run build` with `VITE_API_URL` as a build argument), then served by `nginx:1.29-alpine` | 5173 | none |

- **Ollama stays on the host.** BGE-M3 needs about 1.2 GB and the laptop has 7.7 GB (§13), so the `api` reaches it
  at `host.docker.internal:11434`. Without it, `/health` reports `degraded` and search by meaning answers
  `not_available` (A4), as it does during development.
- **Secrets.** `backend/.env` is an optional `env_file`, read at run time. It is never copied into an image: both
  `.dockerignore` files leave out `.env`, `.venv`, `node_modules`, `data`, `results`, `__pycache__` and `.git`.
  Compose sets `DATABASE_URL`, `CHROMA_HOST`/`CHROMA_PORT` and `OLLAMA_BASE_URL` itself, over the values in `.env`,
  which point at the host.
- **Memory limits.** `api` 768 MB, `chroma` 1 GB, `web` 64 MB, chosen for the 7.7 GB laptop.
- **Where it was verified: on GitHub Actions only, not on the laptop**, where Docker is not installed.
  `.github/workflows/ci.yml` has three jobs and needs no secrets. It runs on every push to `gp2-agent` and
  `comments-app`:
  1. `backend`: the pytest suite, without `integration`.
  2. `web`: `npm ci`, `npm test`, `npm run build`, on Node 26.
  3. `docker`: `docker compose build api web`, `docker compose up -d api chroma`, then `/health` must answer 200
     with the database and ChromaDB `ok`.

  First run: all three jobs passed on commit `e0f75357`
  (https://github.com/Ayham-Alsalm11/smart-family-budget/actions/runs/51820183602).
- **Not verified by CI:**
  - the `web` container serving pages (its image is built, not started);
  - Ollama through `host.docker.internal` (there is no Ollama in CI);
  - Docker Desktop on Windows.

---

## 2. Repository layout

```
smart-family-budget/
├── baseline/                  # GP1, moved unchanged (git mv). Run from inside this folder with ..\venv
│   ├── app.py  config.py  src/  evaluation/  tests/  requirements.txt  README.md
│   └── data/                  # budget.db and chroma_db/, moved by hand (untracked, in .gitignore)
├── venv/                      # GP1's Python environment, untracked, used only by baseline/
├── backend/
│   ├── app/
│   │   ├── main.py            # FastAPI app and routers
│   │   ├── settings.py        # configuration from environment variables
│   │   ├── cli.py             # terminal chat for development
│   │   ├── api/               # routers: auth, chat, expenses, summary, budgets, family, actions, goals; deps, errors
│   │   ├── auth/              # passwords.py (hashing), tokens.py (JWT), dependencies.py (current member, ToolContext)
│   │   ├── db/                # models, session, seed, the 12 categories (from GP1 config.py)
│   │   ├── services/          # all SQL logic + permission checks (used by tools AND by the API)
│   │   │   ├── periods.py  expenses.py  reports.py  budgets.py  currency.py  accounts.py  pending.py  errors.py
│   │   │   ├── goals.py  insights.py   # savings goals and insights (§7.2, step 8b)
│   │   │   └── conversation.py         # GET /messages with each reply's steps, alerts and card (§8, step 8b)
│   │   ├── rag/               # embeddings client (Ollama), vector store (Chroma HttpClient), reindex.py (reset command)
│   │   ├── llm/               # Groq client: tool calling, retries, logging, model registry
│   │   ├── agent/             # loop, context, memory, confirm, prompts, grounding; corrections in step 9
│   │   └── tools/             # tool schemas (JSON) + thin wrappers around services
│   ├── scripts/               # Groq runs: smoke_groq, measure_tokens, api_smoke, run_scenarios + dev_scenarios.json;
│   │                          # seed_demo: the demo family for presentations (no Groq)
│   ├── tests/                 # pytest: services, tools, API permissions, agent loop with a mocked LLM
│   ├── data/                  # fba.db (untracked)
│   ├── .venv/                 # GP2's Python environment (untracked)
│   ├── .env                   # GROQ_API_KEY, JWT_SECRET (untracked, never printed or committed)
│   ├── .env.example           # every setting with its default and empty secrets; copied to backend/.env
│   ├── requirements.txt       # exact versions (==)
│   └── Dockerfile
├── web/                       # React interface, first version in step 9a (web/README.md)
│   ├── src/api/client.ts      # the only file that calls the backend: one function per path; errors → Arabic text
│   ├── src/auth/              # the token in localStorage, the account rules of §5, the route guard
│   ├── src/pages/             # LoginPage, RegisterPage, JoinPage, ChatPage, with their tests
│   ├── src/components/        # AppLayout, ConfirmationCard, AgentSteps, AlertBar, MarkdownText, form parts; tests
│   ├── src/test/              # Vitest setup and the fake fetch (no backend, no Groq)
│   ├── package.json           # exact versions; package-lock.json is committed
│   └── .env.example           # VITE_API_URL only, never a secret
├── eval/                      # runs in backend/.venv, except the three gp1_* scripts marked below
│   ├── generate_eval_db.py    # the neutral records, then both databases (§9.2)
│   ├── gp1_build.py           # GP1's database and ChromaDB, with GP1's own code (root venv, from baseline/)
│   ├── questions.py           # the 10 numeric question types and their references in pandas (§9.1)
│   ├── scoring.py             # the numeric scorer shared by both systems (§9.3)
│   ├── run_rq2.py             # the RQ2 runner (§9.4); one or more question files
│   ├── datasets.py            # the label vocabulary of data/eval/, its checks, loaders and the one-off build (§9.1)
│   ├── expectations.py        # neutral meanings → expected tool calls, strict and lenient; judging a message (§9.3)
│   ├── run_rq1.py             # the RQ1 runner: expenses in one step, conversations through run_turn (§9.4)
│   ├── rq1_summary.py         # the RQ1 summary per source, and McNemar's exact test (§9.3)
│   ├── README.md              # the official run commands on Windows, and their cost
│   ├── gp1_answer.py          # GP1's side of RQ2 (root venv, from baseline/)
│   ├── gp1_http.py            # logs GP1's requests inside its process; used by the two scripts around it
│   ├── gp1_truncation.py      # one level of the truncation check (root venv, from baseline/)
│   ├── check_truncation.py    # the truncation check of §3.1
│   ├── requirements.txt       # pandas, on top of backend/requirements.txt
│   └── tests/                 # pytest, no Groq
├── data/eval/                 # evaluation datasets, frozen on 12 December 2026 (§9.1); byte-exact (.gitattributes)
│   ├── expenses.jsonl  tool_cases.jsonl  numeric_questions.jsonl  pilot_numeric_questions.jsonl
│   ├── README.md              # labelling guidelines: categories, neutral meanings, generation, review
│   ├── manifest.json          # items and SHA-256 of each file, the freezing date, the evaluated commit
│   ├── generation_spec.txt    # the specification the generated items came from
│   ├── review/                # the student's review sheet of the generated items
│   └── generated/             # records, databases and ChromaDB of the evaluation (untracked)
├── results/<run_id>/          # one run: small JSON and Markdown files only, no databases (tracked)
├── docs/                      # this file; GP1 report PDF moved here
├── gp2_docs/                  # kept where it is (already shared with the supervisors)
├── pytest.ini                 # testpaths = backend/tests eval/tests (never collect baseline/tests)
├── docker-compose.yml
├── start.ps1  stop.ps1        # start and stop the whole system on Windows, without Docker
└── README.md                  # GP2 README; GP1's README moves to baseline/
```

**pytest must never collect `baseline/tests`:** those files are manual scripts. `test_parser.py` calls Groq, and `test_embedding.py` overwrites IDs 1–5 in GP1's real ChromaDB.

**Why `services/` sits between tools and the database:** the agent's tools and the React API need exactly the same queries and the same permission rules. Writing them once in `services/` means a permission bug cannot exist in one path and not the other.

---

## 3. What happens to the GP1 code

### 3.1 Reuse map

| GP1 file | What we take | Where it goes |
|---|---|---|
| `config.py` | The 12 categories with `budget_percent` and `keywords`; Groq, Ollama and Chroma settings | `backend/app/db/categories.py`, `backend/app/settings.py` |
| `src/database/models.py` | `Family`, `Category`, `Expense`, `Budget` | `backend/app/db/models.py`, extended (§4) |
| `src/database/crud.py` | add / update / delete expense, totals, totals by category, recent expenses | `backend/app/services/expenses.py`, `reports.py`: any date range, member filter, permissions |
| `src/database/seed.py` | Category seeding, sample family | `backend/app/db/seed.py`, with members and demo history |
| `src/rag/embedding.py` | Ollama `/api/embed` call, Chroma upsert and query | `backend/app/rag/`: `HttpClient`, family filter, second collection |
| `src/rag/retriever.py` | `get_alerts` (80% / 100% rule) | `backend/app/services/insights.py` |
| `src/analysis/spending.py` | `get_monthly_report` (used by GP1's sidebar); `get_comparison` (never called in GP1, current vs previous month only) | `services/reports.py` → `/summary` and `compare_months` (any two months) |
| `src/llm/parser.py` | `_call_llm` retry logic, `_parse_json` | `backend/app/llm/client.py`, rewritten for tool calling |
| `src/llm/prompts.py` | Category list, Syrian-dialect number and date hints ("تلاف", "نص مليون", "مبارح") | `backend/app/agent/prompts.py` |
| `src/chat/engine.py` | — (this is the fixed pipeline) | Stays only in `baseline/` |
| `evaluation/` | 180 test sentences, scripts, charts, results | Stays in `baseline/evaluation/` |

**The only change allowed inside `baseline/`** is environment overrides, each with a comment. The first two are in `config.py`:
- `BASELINE_DB_PATH` → `DB_PATH` (and therefore `DATABASE_URL`).
- `BASELINE_CHROMA_DIR` → `CHROMA_PERSIST_DIR`.

Without them set, GP1 behaves exactly as before. The RQ2 experiment sets both, so that GP1 reads the evaluation database **and** an evaluation ChromaDB. Otherwise GP1's query context would include its own unrelated stored expenses (§9.2).

**Third override, added in step 8:** `BASELINE_LLM_MODEL`. GP1 hard-codes `llama-3.3-70b-versatile` in `src/llm/parser.py` and `src/chat/engine.py`, and Groq no longer serves it (D2). In RQ2, GP1 therefore runs with the agent's main model, so that both systems use the same model and only the architecture differs. Without the variable, GP1 keeps its original ID. GP1's thesis results (Llama 3.3 70B) stay as the historical record; the RQ2 numbers come from the new run.

**Fourth override, added in step 8a:** `BASELINE_REASONING_EFFORT`, for the reason in the next paragraph. When set, `reasoning_effort` is added to GP1's request; when not set, the request does not change at all. RQ2 sets it to `low`, the agent's value, so that the two systems differ only in their architecture. GP1's `max_tokens` stay as they are: 200 in the parser and 500 in the engine.

Both overrides are read in `config.py` (`GROQ_MODEL`, `REASONING_EFFORT`), and these are the lines changed for them, each under the comment "GP2: environment override for RQ2 (§3.1)":
- `src/llm/parser.py`: the import from `config`; the default of `model` in `__init__`; `if REASONING_EFFORT:` and the line after it in `_call_llm`.
- `src/chat/engine.py`: the import from `config`; `"model"` in the payload of `_call_llm`; `if REASONING_EFFORT:` and the line after it.

`eval/tests/test_baseline_overrides.py` builds both requests in GP1's own environment, without sending them, and checks that without the variables each one is the original request.

**Risk checked in step 8a:** gpt-oss models spend part of `max_tokens` on reasoning, and GP1's parser allows only `max_tokens=200`. **The risk is real, and `low` removes it.** Ten sentences spread evenly over GP1's dataset went through `parse_expense` on `gpt-oss-120b` (`results/gp1_truncation_20261106_163248/`): at the default level 6 of 10 were cut at 200 and only 5 gave valid JSON, with up to 198 reasoning tokens; at `low` none was cut and all 10 gave valid JSON, with at most 72 reasoning tokens and a largest completion of 122. Sample of 10, not the 20 first planned. At the default level GP1 would fail for a reason that has nothing to do with its architecture, so `BASELINE_REASONING_EFFORT=low` is required in RQ2. The engine's 500 is not fully safe even at `low` (§13).

**Running the baseline:** from inside `baseline/` with the root environment, e.g. `cd baseline` then `..\venv\Scripts\python -m streamlit run app.py`. Running from the repository root fails on `from config import …`. `venv/` is not moved, because it contains absolute paths.

**Official GP1 results:** the evaluation run of **14 May 2026** (`eval_results_20260514_165928`) is the one reported in the GP1 thesis (62 of 160 expense sentences failed; 94 correct, 4 wrong category). The later run of 15 May 2026 (77 failures, 9 of them questions) was never committed; it is committed into `baseline/evaluation/results/` as an additional run and is not cited.

### 3.2 Problems found in the GP1 code and how they are fixed

| # | Problem in GP1 | Fix in GP2 |
|---|---|---|
| P1 | One JSON object per message, one `add_expense` call | Agent loop with several tool calls per message |
| P2 | Every question answered from the same current-month summary; the LLM picks the numbers | Question-specific SQL tools for any period (D3) |
| P3 | No conversation history; a reply to "كم المبلغ؟" is processed on its own | `messages` table; recent turns sent with every request |
| P4 | Unclear category silently falls back to "متفرقات". Worse: an empty category from the model becomes "أكل وشرب" (`"" in cat` is always true), and `null` raises `TypeError` | `ask_clarification` tool; category validated against the enum, never fuzzy-matched |
| P5 | `update_expense` / `delete_expense` defined but never called, and without any ownership check | `edit_expense` / `delete_expense` tools with confirmation and permission checks |
| P6 | `budgets` table defined but never used; limits always `income × budget_percent` | Budgets table used; `set_budget` tool; percentage only as default |
| P7 | No currency on expenses | `currency`, `amount_base`, `rate_to_base` on every expense |
| P8 | Chroma search not filtered by family | Every vector query filtered by `family_id` (and `member_id` for members) |
| P9 | Retries only in the parser; answers to questions, advice and chat called the API without retries, at temperature 0.7 | One LLM client with retries for every call; temperature 0 for tool decisions |
| P10 | In the 14 May run (the one in the thesis), 81 of 180 sentences failed with technical errors, including all 10 questions. Most were API timeouts or rate limits, some were unreadable model output (JSON). Questions were only checked for type, never for answer correctness | Failed requests counted; numerical questions scored against reference answers (§9). The final report says "technical errors (API or unreadable output)" |
| P11 | Dates: only "today" and "yesterday" | Period resolver (§7.4) |
| P12 | Advice prompt contains percentages without a source | Removed; advice uses only the family's numbers (D9) |
| P13 | `family_id = 1` fixed; API key typed in the UI; engine rebuilt on every Streamlit rerun | Accounts and JWT (§5); key only in `.env`; one long-lived client |
| P14 | 17 `__pycache__` files committed; empty `src/llm/utils.py`; empty `{src…` folders left by a failed `mkdir` | Removed |

**Further problems found in the code review of 4 November** (handled in GP2; left as they are in the baseline, D12):

| # | Problem in GP1 | Handling in GP2 |
|---|---|---|
| A1 | On a 429 in the last attempt, `_call_llm` returns `None`; `_parse_json(None)` then raises `AttributeError` outside any `try` | The client raises a typed error after the last attempt; the loop turns it into a counted failure |
| A2 | HTTP 5xx is not retried | 5xx and timeouts are retried with backoff |
| A3 | Ollama timeout 30 s, while a cold first embedding takes about 30.4 s: the embedding is silently skipped and ChromaDB no longer matches SQL | Timeout 120 s, warm-up at start-up, `expenses.embedded_at`, and re-indexing of rows where it is empty |
| A4 | Ollama availability checked once at start-up; if Ollama starts later it is never used | Checked per call and in `/health` |
| A5 | ChromaDB uses the default L2 distance; `family_id` stored as text in metadata | Collections created with cosine distance; metadata stored with real types |
| A6 | `tests/` are manual scripts with no `assert`; pytest would collect them, calling Groq and writing into ChromaDB | Real pytest tests in `backend/tests`; `pytest.ini` restricts collection |
| A7 | `datetime.utcnow` (deprecated); amounts stored as `Float`; unpinned requirements | Timezone-aware UTC timestamps; `Numeric(14, 2)`; exact versions |
| A8 | The UI pre-fills the API key field from the environment, so the key reaches the browser; no authentication | Key only on the server; accounts and JWT |
| A9 | Arabic text and emoji in `print` calls can raise `UnicodeEncodeError` on Windows when output is redirected | No `print` in services; the baseline is run with `PYTHONIOENCODING=utf-8` |

---

## 4. Data model (SQLite via SQLAlchemy 2.0)

All amounts are stored twice: as entered (`amount`, `currency`) and converted to the family's base currency (`amount_base`). Every total, budget and comparison uses `amount_base`, so mixed currencies add up correctly.

| Table | Columns | Notes |
|---|---|---|
| `families` | `id, name, monthly_income, base_currency, usd_rate, created_at` | `base_currency` ∈ {`SYP_NEW`, `SYP_OLD`, `USD`}, default `SYP_NEW`. `usd_rate` = units of new SYP per 1 USD, set by a manager. Income is stored in the base currency. |
| `members` | `id, family_id, name, username (unique), password_hash, role, is_active, failed_logins, locked_until, created_at` | `role` ∈ {`manager`, `member`}. A family may have more than one manager. `failed_logins` and `locked_until` are the login lockout (§5). |
| `invites` | `id, family_id, code (unique), role, created_by, expires_at, used_by, used_at, revoked_at` | Random 8-character code, valid 7 days, single use. `revoked_at` is set when a manager revokes it, or when its creator is stopped or demoted. |
| `categories` | `id, name_ar, name_en, budget_percent, keywords, icon` | The same 12 categories as GP1, global to all families. |
| `expenses` | `id, family_id, member_id, category_id, amount, currency, amount_base, rate_to_base, description, source_text, expense_date, goal_id, created_by_agent, embedded_at, created_at, updated_at` | `source_text` = the original message. `goal_id` only for the "ادخار" category. `created_by_agent` marks rows recorded through chat. `embedded_at` is empty until the row is stored in ChromaDB (A3). |
| `budgets` | `id, family_id, category_id, monthly_limit, month, created_at` | `month` = `YYYY-MM`, or `NULL` for a recurring default. Limit in base currency. |
| `savings_goals` | `id, family_id, name, target_amount, deadline, status, created_by, created_at` | `status` ∈ {`active`, `done`, `cancelled`}. Progress = sum of linked "ادخار" expenses. |
| `messages` | `id, family_id, member_id, role, content, tool_summary, ended_by, created_at` | `role` ∈ {`user`, `assistant`}. `tool_summary` = short list of the tool calls of that turn, with expense ids, e.g. `list_expenses → #65, #64`. `ended_by` (assistant messages) ∈ {`reply`, `clarification`, `confirmation`, `confirmed`, `cancelled`, `step_limit`, `llm_error`, `tool_rejected`, `confirm_error`}. |
| `pending_actions` | `id, family_id, member_id, message_id, tool_name, arguments, status, created_at, expires_at` | Edits and deletions waiting for confirmation (§6.5). |
| `corrections` | `id, family_id, member_id, message, wrong_call, corrected_call, created_at` | Mirrored in the Chroma collection `corrections` (§6.7). |
| `tool_log` | `id, message_id, family_id, member_id, step, tool_name, arguments, result, status, latency_ms, model, created_at` | Every tool call, plus the server's own `confirm_action`, `cancel_action` (step 0), `grounding` and `grounding_repair`. `status` ∈ {`ok`, `error`, `invalid_args`, `forbidden`, `confirmation_required`, `not_found`, `ungrounded`, `conflict`}. |
| `llm_calls` | `id, message_id, model, step, attempt, status, http_status, latency_ms, prompt_tokens, completion_tokens, reasoning_tokens, cached_tokens, error, created_at` | Every API attempt, so that failures are counted (Objective 7). |
| `events` *(Priority 4)* | `id, kind, name_ar, start_date, end_date` | Ramadan, Eid al-Fitr, Eid al-Adha, school start, winter. Hijri dates computed per year. |

**Effective budget** for category *c* in month *m*: the `budgets` row for (*c*, *m*); else the recurring row for *c* (`month IS NULL`); else `monthly_income × budget_percent / 100` (the GP1 rule).

**Currency conversion** to base: `SYP_OLD → SYP_NEW` divide by 100; `SYP_NEW → SYP_OLD` multiply by 100; `USD ↔ SYP_NEW` through `usd_rate`. The rate used is saved in `rate_to_base`, so later rate changes do not rewrite history.

**Types:** money columns are `Numeric(14, 2)`; timestamps are timezone-aware UTC; models use SQLAlchemy 2.0 typed mappings (`Mapped[...]`).

**ChromaDB collections** (`expenses`, `corrections`) are created with cosine distance (`{"hnsw:space": "cosine"}`). Metadata keeps real types (`family_id` and `member_id` as integers). Every query passes a `where` filter on `family_id`, plus `member_id` for members.

The schema is created with `create_all` in a new database file (`backend/data/fba.db`); GP1's database is not migrated. Report Part 1 (Table 4.3) listed six tables; the extra tables here come from the decisions after Seminar 1 (D5, D8, D10) and from what the agent needs to work (`messages`, `pending_actions`, `llm_calls`). The final report will document the full schema.

---

## 5. Accounts and permissions

**Flows**
1. *Create family:* name, monthly income, base currency, and the first account. The creator becomes a manager.
2. *Invite:* a manager creates an invite code with a role. The new person registers with the code and joins that family.
3. *Login:* username and password (hashed with bcrypt). The API returns a JWT that holds only `member_id`. The family and role are loaded from the database on every request.

**Account rules**
- **One family per account.** The username has 3–30 characters from `a-z`, `0-9`, `_` and `.`, is stored in lower case, and is unique across the whole system. The display name (`name`) is in any language, 1–50 characters.
- **Password:** at least 8 characters and at most 72 UTF-8 bytes (bcrypt's limit; an Arabic letter takes 2 bytes), with a clear error. The rules apply when a password is chosen, not at login.
- **JWT:** HS256, with `sub` (the member id), `iat` and `exp`; valid for 7 days. On every request the member is loaded from the database: if missing or `is_active = false`, the answer is 401 at once, even for a valid token. Login paths answer 503 if `JWT_SECRET` is empty or shorter than 32 characters.
- **Login lockout:** after 5 consecutive failures for a username, login is locked for 5 minutes (`members.failed_logins`, `members.locked_until`). A successful login resets the count. An unknown username, a wrong password and a stopped account get the same message. The lockout itself reveals that a username exists; this is accepted, because registration reveals it anyway ("the name is taken").
- **Invite code:** 8 upper-case characters from an alphabet without 0, O, 1, I and L, generated with `secrets`, accepted in either case. Single use, valid 7 days, and it carries the role. A manager can list open invites and revoke them (`invites.revoked_at`).
- **Stopping a member** (`DELETE /members/{id}`): nothing is deleted; `is_active` becomes false. They cannot log in, and their expenses stay in every total under their name. Their pending actions are cancelled and, for a manager, their open invites are revoked.
- **Last manager:** the last active manager of a family can be neither stopped nor changed to a member.
- **Other families:** a resource of another family answers 404, not 403, so that nobody learns it exists.

**Permission matrix** (enforced in `services/`, D7)

| Action | Manager | Member |
|---|---|---|
| Add an expense | ✅ | ✅ (recorded under their name) |
| See, edit, delete own expenses | ✅ | ✅ |
| See, edit, delete other members' expenses | ✅ | ❌ |
| Family totals, breakdown by category, budget status, goals | ✅ | ✅ |
| Breakdown or totals by member | ✅ | ❌ (only "me") |
| Search expenses by meaning | All family expenses | Own expenses only |
| Set income, budgets, USD rate | ✅ | ❌ |
| Create or cancel savings goals | ✅ | ❌ (can contribute and view) |
| Create invites, remove members, change roles | ✅ | ❌ |

A denied tool call returns `{"ok": false, "error": {"code": "forbidden"}}`. The agent then explains politely that only the family manager can see this, without asking for names. No prompt wording can bypass this, because the check is not in the prompt.

**Member filters:** for a member, any member filter other than themselves ("me", their own name, username or id) is refused with `forbidden` **before any lookup**, so a member cannot even learn whether a name exists in the family.

---

## 6. The agent

### 6.1 Request flow

```mermaid
flowchart TD
    M[User message] --> Y{Last assistant message asked to confirm,<br/>action pending, and a short yes or no?}
    Y -->|yes| Z[execute_action or cancel_action<br/>server writes the reply · no model call]
    Y -->|no| C[Build context:<br/>system prompt · today's date · recent turns ·<br/>similar past corrections · tool schemas]
    C --> L[LLM step]
    L -->|tool calls| V{Valid arguments?}
    V -->|no| ER[Return error to the model] --> L
    V -->|yes| P{Permitted?}
    P -->|no| FB[Return forbidden] --> L
    P -->|yes| X[Execute through services · log in tool_log]
    X -->|result| L
    X -->|confirmation_required| CP[Server writes the preview · turn ends]
    L -->|ask_clarification| Q[Send question to user]
    L -->|final text| GR{Numbers grounded?}
    GR -->|no, first time| RP[Ask the model to repair] --> L
    GR -->|yes, or already repaired| R[Reply + steps + alerts]
    L -->|step limit reached| S[Apologise and stop]
```

### 6.2 Loop rules

- The loop is plain Python with direct function calling, without a heavy agent framework, so that every step can be traced and evaluated (Report Part 1, §4.3.1).
- At most **6 LLM steps** per message. Several tool calls returned in one step are executed in order.
- Tool decisions use **temperature 0** (where the model accepts it) and **`reasoning_effort=low`** (§6.3). `max_tokens` = 800, which includes reasoning tokens.
- An invalid call (unknown tool, missing or wrong-typed argument) is not executed. The validation error goes back to the model as the tool result and counts as a step.
- **Rejected by the provider:** Groq checks tool calls against the schemas and rejects a broken one with HTTP 400 `tool_use_failed`. This is not a connection failure. The error goes back to the model in the same turn ("Your last tool call was rejected: … Fix the arguments or omit optional ones"), counts as a step, and is logged in `tool_log` as `invalid_args`. At most **2 corrections** per turn; after that the agent asks the user to rephrase (not "connection problem").
- **Empty reply** (no content and no tool call): `llm_calls` records it as `empty`, and its `error` column keeps `finish_reason`, the length of the content and of the reasoning, and the names of any unexpected fields in the message, because the raw response is not stored. The model is then asked once: "Your last message was empty. Reply to the user or call a tool." This counts as a step, and there is no retry on the last step. A second empty reply leaves the fixed reply ("ما فهمت عليك"), or the first reply if this happened during a repair (§6.9).
- `ask_clarification` ends the turn: its `question` is the reply.
- `confirmation_required` ends the turn too: no further model call, and the server writes the reply (§6.5). Calls after it in the same step do not run.
- One grounding repair per turn (§6.9). It counts in the 6 steps, and the model may call a tool during it. No repair is attempted on the last step. If the repair itself fails (step limit or LLM error), the first reply stands.
- Each request carries a `ToolContext(family_id, member_id, role, today, model, message_id)`. Tools receive it from the server. It is never part of the tool schemas the LLM sees.

### 6.3 LLM client (`llm/client.py`)

- Groq OpenAI-compatible chat completions with the `tools` parameter (native function calling).
- Models in a registry: `main` = `openai/gpt-oss-120b`; `small` = `openai/gpt-oss-20b` (D2). Both answered a native tool call with valid JSON arguments in step 4b.
- `reasoning_effort` is a setting (`REASONING_EFFORT`, default `low`). In step 4b, `low` cut completion tokens by about 40 % on both models and the tool call stayed correct. That was one sentence only; step 5 confirms it on more examples before it is fixed for the evaluation.
- Every call records `usage` (prompt, completion, reasoning and cached tokens) in `llm_calls`, because the token budget decides the size of the evaluation (§9.5). `cached_tokens` comes from `prompt_tokens_details.cached_tokens` (0 when absent) and is part of `prompt_tokens`.
- **`max_tokens` is 800** (`LLM_MAX_TOKENS`); the largest completion measured was 533. A reply cut by it (`finish_reason = length`) is recorded in `llm_calls` as `truncated` and treated as a clear error: it is not retried, because the same request would be cut again.
- **429 policy, for the API and every script:** with a `retry-after` of 60 s or less, the client waits and retries as above, up to 3 times. It stops only when `retry-after` is over 60 s (the daily quota) or the retries fail. The error text and all the response headers, without the key, go to `llm_calls.error`.
- **Fallback mode:** if native tool calling proves unreliable for a model, the client switches to a JSON-in-text mode with the same schemas. The loop does not change.
- Timeout 30 s. Up to 3 retries with exponential backoff and jitter. Every attempt is written to `llm_calls`. A request that still fails returns a friendly message and is **counted as a failure** in evaluation. A client-side limiter keeps each model under its per-minute token limit, so that 429 errors are avoided rather than retried. It starts from `x-ratelimit-remaining-tokens` of the last response and Groq's continuous refill (limit ÷ 60 tokens a second), so a request waits only for the missing tokens; before any header it uses a rolling 60 s window. **Each request reserves its prompt estimate plus the whole of `max_tokens`**, because Groq probably holds that much when it accepts a request (a 429 came with 2,252 tokens left in step 6; the theory fits, but Groq does not state it). The prompt estimate is **calibrated per model**: a moving average (weight 0.3) of actual ÷ estimated prompt tokens, plus a 10 % margin. Report Part 1 (§4.3) allowed a tier with higher limits during evaluation; that is not possible (D14), so the evaluation is planned within the free tier (§9.5).

### 6.4 System prompt (`agent/prompts.py`)

The prompt is in English, as short as possible (every call pays for it, §9.5), and contains, in this order:
1. Role: "ميزان", a household budget assistant that replies in the Syrian dialect.
2. Today's date, the family's base currency, and the 12 categories, **each listed once with 2–4 short keywords** from `db/categories.py` (e.g. فواتير: كهربا، ماي، نت، اشتراك). The tool schemas carry no category enum (§7.1).
3. Rules, from the step 5a measurement:
   - Only numbers and dates that appear in this turn's tool results; no own math, no invented percentages or years.
   - Currencies are named in Arabic to the user (ليرة قديمة, ليرة جديدة, دولار), never as codes such as `SYP_OLD`.
   - The category is inferred from the keywords; ask only if it is really unclear ("دفعت 50 لأبو أحمد"), or if the amount is missing.
   - A dollar amount goes to `add_expense` with `USD`; on `missing_fields: usd_rate`, tell the user the family manager must set the dollar rate first.
   - To edit or delete a described expense ("آخر مصروف"), find its id with `list_expenses` or `search_expenses`, take the newest match and call the tool, without asking: the confirmation step lets the user refuse. **No period unless the user names one** (step 8b: "امسح مصروف البنزين" first searched `last_month` unasked and lost a step). The prompt says nothing about showing a preview, because the server writes it (§6.5).
   - "خلّي / غيّر / صلّح / عدّل مصروف X" with a new amount or category changes an existing expense: `edit_expense`, never `add_expense`.
   - If the user seems to agree to a pending change in a long sentence, ask them to reply «اي» or press the confirm button.
   - "وزعلي / حسب الفئات" → `get_breakdown`; "كم باقي من الميزانية" → `check_budget`.
   - Goals (step 8b): "بدنا نجمع/نوفّر X لـ Y" → `set_savings_goal`; "وين صرنا بالهدف" → `check_savings_goal`.
   - "وين / على شو صرفت على X": X is a category → `list_expenses`; otherwise `search_expenses`. Search before asking.
   - `forbidden` → say kindly that this is for the family manager only; never ask for names or roles, and never suggest the user say they are the manager.
   - Outside household budgeting (requests to transfer or pay money, investment, loans): decline at once, without tools or questions.
4. Dialect hints carried over from GP1: "تلاف" = thousands, "ألفين" = 2000, "نص مليون" = 500000, "مبارح" = yesterday, "هالشهر" = this month.
5. Advice policy (D9), from step 8b: for "how can I save?" questions, call `get_insights` first, and `check_savings_goal` if a goal is asked about; the tips use only their numbers. `get_insights` already carries the budget alerts, the trend alerts and the top categories with their 3-month averages (§7.2), so one call replaces `check_budget` plus `compare_months`.
6. Up to 3 retrieved past corrections, as examples (§6.7, Priority 3).
7. One fixed example of tool calls, written separately and never taken from the test set.

### 6.5 Confirmation of edits and deletions

**The model can never run an edit or a deletion.** The tool schemas and argument models have no `confirmation_id`; if the model sends one anyway, the result is `invalid_args`. Only a person can run an action, in one of two ways: the buttons, or a short answer in chat.

1. The model calls `edit_expense` or `delete_expense`. The service checks ownership and creates a `pending_actions` row. A member has **one pending action at most**: a new one cancels any older one.
2. The tool returns `confirmation_required` and the turn ends at once, with no further model call (`ended_by = confirmation`). The server writes the reply from the row, as a question to the user (step 8b): "بدك تحذف هالمصروف؟" then the expense line, or "بدك تعدّل هالمصروف؟" then "قبل" and "بعد"; the line has the amount with thousands separators, the currency in Arabic, the category, the description and the date; and at the end "رد بـ «اي» للتأكيد أو «لا» للإلغاء، خلال 10 دقائق." `pending_action` is returned by `/chat`. The grounding check does not apply to text the server writes.
3. **Buttons:** `POST /actions/{id}/confirm` or `/cancel`. **From step 8b a button answer is written into the conversation exactly like «اي» or «لا»:** the member's message is the button's label ("تأكيد" or "إلغاء"), then the server's reply with the same text as in chat ("تم ✅ حذفت: …", "تمام، ما غيّرت شي."), `ended_by` = `confirmed` or `cancelled`, its `tool_summary`, and a `tool_log` row (`confirm_action` or `cancel_action`, step 0) on the member's new message. Before, the model still saw its own question as the last message and asked for the confirmation again. One pair of functions serves both paths (`answer_action` and `record_answer` in `agent/confirm.py`), so the texts exist once. Only an action that really ran or was cancelled is written: a 404, 403 or 409 writes nothing, so that nothing lands in a member's conversation because of a request that is not theirs.
4. **Chat:** if the member's last assistant message ended with `confirmation` and its action is still pending, the new message is classified by fixed rules in `agent/confirm.py`, after removing punctuation and diacritics and unifying the hamza forms:
   - **Yes:** 4 words or fewer, with a yes word (اي، إي، ايه، نعم، أكيد، تمام، موافق، أكّد، اوكي، ok، yes …), no no-word and no digit → `execute_action`.
   - **No:** 4 words or fewer, with a no word (لا، لأ، لاء، الغي، ألغي، بلاش، خليه، no …), no yes word and no digit → `cancel_action`.
   - **A negation** (مو، مش، ما، غير …) is never a yes or a no: "مو موافق" must not read as agreement.
   - **Anything else** is an ordinary turn, and the action stays pending until it expires.
5. On a yes or a no **the model is not called at all**. The server writes the reply ("تم ✅ حذفت: …", "تمام، ما غيّرت شي."), with clear messages when the time ran out, the expense no longer exists, the action already ran, or the permission is gone (`ended_by` = `confirmed`, `cancelled` or `confirm_error`). `tool_log` records `confirm_action` or `cancel_action`, and both messages go to `messages`, through the same `record_answer` as the buttons. In chat a refusal is still answered in words (`confirm_error`), because the member did type a message.

**Expense ids are checked in code.** `edit_expense` and `delete_expense` accept an `expense_id` only if the conversation has shown it: in this turn's tool results, including earlier calls of the same step; in the `tool_summary` of the memory messages actually sent; or in the user's current message, marked as "#65", "رقم 65" or "id 65" (a bare number can be an amount). Anything else is `invalid_args`: "Unknown expense id: find it first with list_expenses or search_expenses." The text of a reply does not count. With `MEMORY_MESSAGES=0` only this turn's results and the message count. The direct paths (`PATCH`, `DELETE`, the buttons) are a person's own act and are not checked.

A known limit: "امسحهن" for several expenses previews the first one only, because the preview ends the turn.

Any message between the question and the answer ends the link, because the last assistant message no longer asked for a confirmation: "اي" then goes to the model like any other message, and the model has no way to execute.

**One execution function** for buttons and chat: `execute_action(session, ctx, action_id)` in `services/pending.py`. It checks that the action belongs to the same member, is `pending`, and has not expired (otherwise its status becomes `expired`), and that the permission still holds. It then runs `update_expense` or `delete_expense` and sets the status to `confirmed`; if the service refuses, nothing changes. `cancel_action` sets `cancelled`.

### 6.6 Clarification

- **Structural (Priority 1):**
  - Missing required arguments, or `missing_fields` returned by a tool, lead the model to `ask_clarification`.
  - The user's answer is linked to the request through the recent turns in memory (§6.8).
  - When the previous assistant message ended with `clarification`, the `source_text` of the resulting expense is "<original message> ← <answer>" (a second question adds to the chain), so that it is useful to the correction memory later (§6.7). With the memory off there is no link.
- **Sampling agreement (Priority 2, from Report Part 1):**
  - On the first step, the model is sampled *n* times at temperature 0.7, plus once greedily at 0.
  - The signature of an action = tool name + normalised decisive arguments (amount, category, currency, date, expense_id).
  - Agreement = share of samples whose signature equals the greedy one. Below a threshold τ (initially 0.6, tuned on a development set), the agent asks.
  - *n* = 3 and *n* = 5 are compared on accuracy and on the number of API calls.
- **Requests no tool can serve** (e.g. transferring money) are declined with an explanation. This covers the fourth unclear type of *Learning to Ask*.

### 6.7 Correction memory (Priority 3, RQ3), built in step 9c

`services/corrections.py`; the agent of `eval-agent-v1` had none of it (§13.1).

- **When a correction is recorded** (decision B): an expense with `created_by_agent = true` is changed in its
  category, amount, currency or date, through chat after «اي» (or the confirm button) or through `PATCH /expenses`.
  Both paths run `services.expenses.update_expense`, which calls `record_edit` once the change is saved, so neither path
  can forget it. Nothing is recorded for an expense the agent did not create, for a new description alone, for a field
  set to the value it already had, or for an agent expense without its `source_text` (there is nothing to retrieve it
  by).
- **What is stored:** a `corrections` row with the original message (`source_text`, the whole chain after a
  clarification, §6.6), `wrong_call` (the four fields before the edit), `corrected_call` (after), `family_id` and
  `member_id`. **`member_id` is the author of the message** (the expense's owner), not the person who edited it, because
  the privacy rule below is about whose words the message holds. The message is mirrored in the Chroma collection
  `corrections` (cosine), id = the row's id, metadata `correction_id`, `family_id`, `member_id`, `category` and
  `wrong_category`. A failed embedding is logged and keeps both the row and the edit; that correction just cannot be
  retrieved (there is no re-indexing of corrections yet).
- **One function, `record_correction`,** writes the row and the vector for the edit path and for the RQ3 runner, so the
  experiment's corrections have exactly the application's shape.
- **Retrieval** (decision C), on every turn that calls the model when the memory is on: the message is embedded with
  BGE-M3, the 3 nearest corrections are taken within the caller's scope, and those over `CORRECTIONS_MAX_DISTANCE` are
  dropped. **A manager sees the family's corrections, a member only their own**, because a message can reveal another
  member's expense to the model (§5). The scope is the store's `where` filter, checked again on the rows in SQL.
  Retrieval never raises: with Ollama or ChromaDB down, the turn goes on without examples. It costs one embedding per
  turn (about 0.5 s with the model loaded). A yes or no to a pending action calls no model and retrieves nothing.
- **In the prompt,** in the block of §6.4 item 6, one short line per correction, nearest first:
  `«<message>» → category: <new> (not <old>)` (only the fields that changed; when the wrong call had no such field, as
  in RQ3 when the model asked instead, only the new category). The header says that the family's correction wins over
  the keyword list: "This family corrected you before. For a similar message use the corrected value, even against the
  keywords above:". With the first wording, "Past corrections in this family (follow them)", `gpt-oss-120b` retrieved
  the right correction in S16 and still followed the keyword كافيه → ترفيه (§13). One example costs about 50 prompt
  tokens on Groq (1,926 → 1,977 on a first call without memory).
- **Settings** (decision D): `CORRECTIONS_ENABLED` is **true by default** in the application (settings and
  `.env.example`), because the memory is a feature for the user. `CORRECTIONS_MAX_DISTANCE` is **0.54**, tuned on
  the RQ3 dev split by a replay of the run's retrieval (§9.4, decision F2); it replaced the provisional 0.37 taken from
  21 sentences invented for development. **BGE-M3 separates the habits poorly**, so at 0.54 a habit message also gets
  about 1.6 examples of other habits and every neutral message gets examples (2.25 on average); RQ3 measures what that
  costs. `TurnOptions` built by hand keep the memory off;
  the API, the CLI and the scenarios take the settings through `from_settings`. `TurnResult.corrections_used` lists the
  ids and distances of the examples a turn received.
- **The evaluation runners switch it off explicitly:** `run_rq1.turn_options` and `run_rq2.agent_options` set
  `corrections_enabled=False` whatever the settings say, and tests check both. RQ3 compares off against on (§9.4).

### 6.8 Conversation memory

The last 10 messages of the same member (never another member's) from the last 24 hours, in time order, between the system prompt and the new message. References such as "امسحه", "امسح التاني" or a bare "3000" after a question can then be resolved.

- Assistant messages are sent with their `tool_summary` in brackets. For `add_expense`, `list_expenses` and `search_expenses` it names the resulting expense ids, up to 5 ("list_expenses → #65, #64, #63").
- A ceiling of about 600 tokens for the whole memory, measured with the rate limiter's own estimate: the oldest messages go first, and any assistant reply over 300 characters is cut.
- Settings: `MEMORY_MESSAGES=10`, `MEMORY_HOURS=24`, `MEMORY_MAX_TOKENS=600`. `MEMORY_MESSAGES=0` switches it off, for single-message evaluation experiments. The window uses the real clock, not `AGENT_TODAY`.

### 6.9 Grounding check

After the final reply, numbers in the text are extracted and checked against that turn's tool results and the user's current message, because repeating a number the user said is not inventing one. Unmatched numbers are logged as `ungrounded` in `tool_log`; in evaluation this becomes the **grounding rate** metric (§9).

**One repair attempt** (`GROUNDING_REPAIR`, default true; it can be switched off for experiments). If the reply has unmatched numbers, the model is told: "Your reply has numbers that are not in the tool results: X, Y. Rewrite it using only numbers from the tool results, or call a tool to get them. If a number is not available, leave it out." The loop then continues, and the model may call a tool (§6.2). If numbers stay unmatched, the second reply stands and what remains is logged. For evaluation, `TurnResult` and `tool_log` (`grounding_repair`) keep the first reply, its unmatched numbers, whether a repair happened, and the unmatched numbers after it. Text written by the server is not checked.

**Year corrected in code** (step 8a). Before the check, a date in the reply whose month and day match a date in the tool results, and whose year alone differs, takes the date of the results ("2024-11-04" for 2026-11-04), and `tool_log` gets a `year_corrected` row with both dates. `gpt-oss-120b` kept making this mistake, and each time it cost a repair request. A date stays as it is if the results or the user's message have it, and also if its month and day appear in the results under two years: then only the model knows which it meant, and the number check still catches a wrong year. `TurnResult.year_corrected` keeps the changes for evaluation.

**Normalisation and tolerances** (from the step 5a false alarms):
- Arabic-Indic digits, "," / "٬" and spaces between groups of three digits are normalised ("١٥ ٠٠٠" = 15000). "ألف / آلاف / تلاف / k" multiply by 1,000 and "مليون" by 1,000,000 ("15 ألف", "26k").
- List numbering at the start of a line ("1." "2)") is ignored.
- A number is compared with the precision it is shown with, so a rounded value is accepted ("183 ألف" for 182,500; "65%" for 65.4). Signs are compared away, because the reply states the direction in words.
- A percentage must match a percentage in the results, or the ratio of two numbers of the same result object, within ±0.1 (or the shown precision).
- A year (2000–2100) is accepted only if a date in the results has it, so a wrong year is still caught.

---

## 7. Tools

Every tool returns JSON: `{"ok": true, "data": …}` or `{"ok": false, "error": {"code": …, "message": …}}`.

### 7.1 Priority 1 — core (11 tools)

| Tool | Arguments (required **bold**) | Returns | Permission |
|---|---|---|---|
| `add_expense` | **amount** (number > 0), **category** (one of the 12; checked on the server), currency (enum, default family base), date (YYYY-MM-DD, default today), description, goal_name | id, stored values, `amount_base`, budget alerts | all |
| `edit_expense` | **expense_id**, **changes** {amount, category, currency, date, description} | `confirmation_required` with a preview; ends the turn (§6.5) | own / manager |
| `delete_expense` | **expense_id** | `confirmation_required` with a preview; ends the turn (§6.5) | own / manager |
| `list_expenses` | period, category, member, limit (default 10) | rows with ids, newest first | members: own only |
| `get_total` | **period**, category, member | total in base currency, count | member filter: manager or "me" |
| `get_breakdown` | **period**, by ∈ {category, member} | rows with totals and shares | `by=member`: manager |
| `compare_months` | **month_a**, **month_b** (YYYY-MM), category | both totals, difference, change % | all (family level) |
| `search_expenses` | **query**, period (default: the last 3 months) | up to 10 expenses, **newest first**: hybrid search, below. Each has `match` (`meaning` or `category`) and `distance` (empty for `category`) | members: own only |
| `check_budget` | category (all if omitted), period (a month: `this_month`, `last_month` or `YYYY-MM`; default `this_month`) | spent, limit, remaining, % used, status | all |
| `set_budget` | **category**, **amount**, month (omit = recurring), currency | the stored limit | manager |
| `ask_clarification` | **question**, **missing_fields** (free text, e.g. amount, category, expense) | ends the turn | all |

**Hybrid search.** `search_expenses` always takes the closest 10 expenses by meaning. If a word of the query is a category keyword (`db/categories.py`, ignoring hamza forms and the article), it adds the 5 newest expenses of that category, in the same period and scope (the family, and the member for a member). Duplicates are removed, keeping the `meaning` row, and the newest 10 are returned. Over 12 months the newest expense can sit outside the closest 10 by meaning; the category still reaches it. The tool has no `limit` (removed in step 8a, when it no longer had any effect); a call that still sends one gets `invalid_args`.

`list_expenses` is not in Report Part 1, Table 4.2. It is added because edits and deletions need a way to find the expense being referred to ("امسح آخر مصروف").

**Loose schemas, strict validation.** Groq rejects a call that breaks the schema before the server sees it (HTTP 400 `tool_use_failed`, §6.2), so the schemas sent to the model are loose: categories have **no enum** (the 12 names are listed once in the system prompt, §6.4), **no argument allows `null`**, every optional argument says "omit if unknown", and `ask_clarification.missing_fields` is free text. Strictness stays in the server's argument models (pydantic): only the 12 category names are accepted, and any error goes back to the model as `invalid_args`.

### 7.2 Priority 2 — financial assistant (basic), built in step 8b

| Tool | Arguments (required **bold**) | Returns | Permission |
|---|---|---|---|
| `set_savings_goal` | **name**, **target_amount** (> 0), **deadline** (YYYY-MM-DD or YYYY-MM), currency | the goal with its progress | manager (a member gets `forbidden`) |
| `check_savings_goal` | name (all active goals if omitted) | per goal: saved, remaining, months left, required per month, on track, reached | all |
| `get_insights` | month (`this_month`, `last_month` or YYYY-MM; default this month) | budget alerts, trend alerts, and the top 3 categories with their share and 3-month average | all |

With them the agent has **14 tools**. The schemas are short and loose like the others (§7.1: no `null`, "omit if unknown"); the argument models stay strict. Both the tools and the API use `services/goals.py` and `services/insights.py`, so their rules cannot differ (§2).

**Savings goals** (`services/goals.py`):
- **Create** (managers only): the name is unique among the family's active goals, compared after `app/textnorm.py` (diacritics, hamza forms and punctuation do not count; the article does). The target must be above zero and is converted to the base currency as in `set_budget`. The deadline is YYYY-MM-DD, or YYYY-MM meaning the last day of that month, and must be after today.
- **Progress**, computed on every read:
  - saved = the sum of `amount_base` of the "ادخار" expenses linked to the goal; remaining = max(0, target − saved);
  - months_left = the months from the current month to the deadline's month, both counted (December to March = 4), and 0 once the deadline has passed;
  - required_per_month = remaining ÷ months_left, or `null` when months_left is 0;
  - on_track: saved ≥ target × (days from creation to today ÷ days from creation to the deadline);
  - reached: saved ≥ target.
- **The status never changes on reading**; a reached goal stays `active`. **Cancel** (managers only) sets `cancelled` and deletes nothing.
- **Linking an expense:** a "ادخار" expense without `goal_name` joins the family's goal when exactly one is active, and none when there are two or more. A `goal_name` is matched after normalisation. The `add_expense` result of a linked expense carries the goal's name, saved, target and remaining.

**Insights** (`services/insights.py`), for the agent's `get_insights` and the API's `/summary`:
- **Budget alerts** come from `check_budget` itself (`warning` from 80 %, `over` from 100 %), without a second copy of the rule.
- **Trend alert:** a category's spending from the first of the month to today is at least (1 + `TREND_THRESHOLD`, default 0.3) × its average over the same number of days in the 3 previous months. A past month is compared whole. It needs the family to have spent something in at least 2 of those 3 months, and a category whose average is 0 has no trend alert.
- **The average** divides by the number of those months that have any spending (2 or 3), not always by 3, and is rounded to a whole amount. Dividing by 3 made a family with 2 months of history look a third cheaper than it was: in S13 on Groq, food showed "53.8 % above the average (13333.33)" where the right average was 20,000.
- **Top 3 categories** of the month: spending, share of the month's total, and the same average (`average_3_months`). One tool therefore serves advice, instead of `check_budget` plus `compare_months`, which saves tokens (§9.5).

### 7.3 Priority 3 and 4

| Priority | Tool | Purpose |
|---|---|---|
| 3 | `convert_currency` (**amount**, **from**, **to**) | Conversion with the family's rates; **built in step 9c**, below |
| 4 | `forecast_month` (category) | Moving average of the last 3 months (Report Part 1, Table 4.2) |
| 4 | `detect_anomalies` (period) | Unusual expenses by z-score within each category |
| 4 | `upcoming_events` (months_ahead = 1) | Coming events, with spending in the same period last year when history exists |

**`convert_currency`** (step 9c, decision G), the **15th tool**:
- Arguments: **amount** (> 0), **from** and **to**, each one of `SYP_OLD`, `SYP_NEW`, `USD`; all required, so the
  schema needs no "omit" text and stays short (375 characters). `from` is a Python keyword: the argument model reads it
  through an alias.
- It returns `amount`, `from`, `to`, `converted` (rounded to cents), `rate` (units of `to` per one unit of `from`), and
  `usd_rate` when a dollar is involved, so that the number in the reply is backed by the result (D3) and the reply can
  name the rate. The conversion is the one of §4 (`services/currency.convert_for_family`).
- Dollars without a family `usd_rate` give `missing_fields: usd_rate`, as for an expense. Old ↔ new pounds never need it.
- Read-only, and open to every member: it uses only the family's rates, which every member's expenses already use.
- The prompt has one new rule: "Converting between currencies → convert_currency: it has the family's rates, so never
  ask the user for a rate." Without it, `gpt-oss-120b` asked the user for the exchange rate in S17 (§13).
- **Sizes** (the client's estimate of about 3 characters a token): schemas 6,714 → 7,089 characters (about 2,238 →
  2,363 tokens); system prompt 2,461 → 2,574 characters (about 820 → 858), the conversion rule and the longer
  corrections header included; a whole first request without memory about 3,103 → 3,266. On Groq the first call of a
  turn without memory went from 1,840–1,849 prompt tokens (step 8b, 14 tools) to 1,926–1,928.

### 7.4 Periods

`period` is either a keyword or an explicit range. Keywords: `today`, `yesterday`, `this_week`, `last_week`, `this_month`, `last_month`, `last_3_months`, `this_year`, `custom`. With `custom`, `start_date` and `end_date` are required. Dates are resolved on the server from `ToolContext.today`, which can be fixed through `AGENT_TODAY` for reproducible evaluation. The first day of the week is a setting (`WEEK_START`).

---

## 8. REST API (FastAPI)

| Method and path | Purpose | Role |
|---|---|---|
| `POST /auth/register-family` | Create family + first manager → token | public |
| `POST /auth/join` | Register with an invite code → token | public |
| `POST /auth/login` · `GET /me` | Login; current member, family and role | public · any |
| `POST /chat` | `{message}` (1–1000 characters) → `{reply, steps[], pending_action?, alerts[], message_id}`. 503 without a Groq key | any |
| `GET /messages?limit=` | Recent conversation, oldest first. Each assistant message also carries what `/chat` returned with it: `steps`, `alerts` and `pending_action` when there was one, with its current `status` (`pending`, `confirmed`, `cancelled` or `expired`; a pending action past its time shows `expired`). Rebuilt from `tool_log` and `pending_actions`, whose message id is the member's message before the reply; no extra column. The server's own rows (`year_corrected`, `grounding`, `grounding_repair`) are not steps, as in `/chat`. An old conversation without them gets empty lists | any (own) |
| `GET /expenses` · `PATCH /expenses/{id}` · `DELETE /expenses/{id}` | Table view and direct edits (same services and permissions) | any (scoped) |
| `POST /actions/{id}/confirm` · `/cancel` | Confirm or cancel a pending edit or deletion → `{id, status, action, expense?, reply, message_id}`: the earlier fields, plus the reply the server wrote into the conversation and the id of the member's message there (§6.5). An error writes nothing | owner of the action |
| `GET /summary?month=` | Dashboard: income, total, remaining, categories with limits, `alerts` (budget alerts, as before), `goals` (the active ones with their progress) and `trend_alerts` (§7.2) | any |
| `GET /budgets?month=` · `PUT /budgets` | Effective limits with their source (month, recurring, income percent); set a limit | any · manager |
| `GET /goals` · `POST /goals` · `DELETE /goals/{id}` | Every goal of the family with its progress, active ones first · create one (201) · cancel one (nothing deleted; another family's goal is 404, a goal that is not active is 409, a duplicate name 409) | any · manager · manager |
| `GET /members` · `POST /invites` · `GET /invites` · `DELETE /invites/{id}` · `DELETE /members/{id}` · `PUT /members/{id}/role` | Family management: open invites can be listed and revoked | manager |
| `PUT /family` | Name, income, base currency, USD rate | manager |
| `GET /health` | Status of the database, Chroma, Ollama and the Groq key | public |

`steps[]` lists each tool call of the turn (tool, arguments, status, latency). The React agent-steps panel shows it.

**Errors** have one shape across the API, with the same codes as the tools: `{"error": {"code", "message", "fields"?}}`.

| Status | Case | Code |
|---|---|---|
| 401 | Authentication failed | `unauthorized` |
| 403 | `ForbiddenError` | `forbidden` |
| 404 | `NotFoundError`, or a resource of another family | `not_found` |
| 409 | State conflict: invite used, revoked or expired; action already executed or expired; last manager; username taken; base currency with expenses | `conflict` |
| 422 | `ValidationError`, `MissingFieldsError` | `invalid_args`, `missing_fields` |
| 429 | Login locked | `locked` |
| 503 | No Groq key, or an unusable `JWT_SECRET` | `not_available` |

**Base currency:** it can change only while the family has no expenses, because `amount_base` is computed in it. The change converts the monthly income, every stored budget limit and any savings targets with it: old ↔ new by a factor of 100, and any conversion that involves USD needs `usd_rate`, otherwise `missing_fields`. Changing `usd_rate` affects new expenses only, because `rate_to_base` is stored with each expense.

**Demotion:** changing a manager to a member revokes their open invites, as stopping them does.

---

## 9. Evaluation design

### 9.1 Datasets (`data/eval/`, JSONL, one item per line)

**Frozen on 12 December 2026** (step 8c). `data/eval/manifest.json` holds each file's item count and SHA-256 and the
evaluated commit (`9a708b3`); `eval/tests/test_datasets.py` fails if a file changes. Nothing in an item is edited after
freezing: a problem found later is a finding, not a fix. The labelling guidelines are `data/eval/README.md`.

**Labels version 2** (13 December 2026, decided by the student before any official run; the step 8c trial held none
of the changed items). One category rule, the student's own rule in GP1's sentences, applies to every item and every
setup expense: **(1)** home energy → فواتير (gas cylinder, heating diesel, generator fuel or diesel, ampere
subscription); **(2)** everything about the car and getting around → بنزين ومواصلات (fuel, oil, tyres, repairs,
servicing); **(3)** repairs to the home and its devices → صيانة (plumber, electrician, painter, installations, phone,
appliances). The generation specification had followed the keyword list in GP1's code, which puts gas and diesel
under transport, so the two sets disagreed. Six labels changed, and no text: `GP1-E032` (car repair) صيانة →
بنزين ومواصلات; `G-E029` (gas cylinder) and `G-E037` (diesel for the stove) بنزين ومواصلات → فواتير; `G-E043` (phone
screen) متفرقات → صيانة; the heating diesel of `G-C26` and the gas-cylinder setup expense of `G-C34` بنزين ومواصلات →
فواتير. Each changed item keeps its old value in `label_change` (field, old, new, rule, date), and `manifest.json` says
`labels_version: 2` with the new hashes. `generation_spec.txt` stays as generated; its definition of category 2 is
replaced by this rule.

| File | Items and source | Fields | Target (Report Part 1, Table 4.4) |
|---|---|---|---|
| `expenses.jsonl` | **260**: GP1's 160 expense sentences from `baseline/evaluation/test_dataset.csv`, unchanged (`GP1-E001`…, `written`), then 100 generated and reviewed (`G-E001`…) | id, text, expected {amount, currency, category, date}, source, second_check; generated items also keep description, features, review (and original_text, review_note) | 300–400, incl. GP1's 160 |
| `tool_cases.jsonl` | **40 conversations, 55 messages**, generated and reviewed: 30 clear, 10 unclear (3 missing_info, 2 multiple_references, 2 error, 3 beyond_tools) | id, who, setup[{ref, member, amount, currency, category, description, date}], turns[{text, expect}], unclear_type, source | 150–200, about 50 unclear |
| `numeric_questions.jsonl` | **20**, 2 of each type, generated and reviewed | id, type, question, params, source; the reference is computed when a run starts | ≥ 100 |
| `pilot_numeric_questions.jsonl` | 10, written by Claude Code in step 8a | the same, `source` = `pilot` | not part of the results |
| `rq3_generated.jsonl` | **64** habit messages generated blind (16 per habit) and reviewed by the student (RQ3, decision E) | id, text, kind, amount, currency, date, description, features, source | – |
| `correction_sequences.jsonl` | **96** (dev 16 + 16 neutral, test 48 + 16 neutral), built by `eval/build_rq3.py` from the two files above and frozen with them: the 64 habit messages and 32 neutral messages of `expenses.jsonl` | id, split (`dev`/`test`), kind (a habit or `neutral`), text, expected {amount, currency, category = the family's, date}, common_category (the shared rule's), description, features, source | 64 test steps; Report Part 1 planned sequences of up to 50 corrections |
| `scenario_month.jsonl` | not written yet | a month of realistic turns run by the student | replaces the family user study |

The sizes are below the targets: they are what one evaluation round fits within the free tier (§9.5), and the student
may add questions written by hand (`run_rq2.py` takes several files).

**RQ3 data (step 9c, decision E), frozen on 25 December 2026.** The family of RQ1 has four **hidden habits** that break the shared
category rule of `data/eval/README.md`, as in CIPHER [6]: a café → أكل وشرب (shared: ترفيه); the school ride → تعليم
(shared: بنزين ومواصلات); having guests → أكل وشرب (shared: هدايا ومناسبات); tobacco → ترفيه (shared: متفرقات). The
student sends `rq3_generated.jsonl`; `python -m eval.build_rq3` then writes `correction_sequences.jsonl` once (it refuses
to overwrite it), with LF line ends, and both are frozen in `manifest.json` in a separate commit, with the tuning
results. The builder (seed 9):
- checks every generated item (the fields, a known habit, a positive amount, the currency and date labels of
  `expenses.jsonl`, unique ids) and that there are 16 of each habit;
- puts 4 of each habit in **dev** (16, for the threshold only, without any LLM) and 12 in **test** (48);
- adds 16 **neutral** test messages from the frozen `expenses.jsonl` with their gold label: 4 of أكل وشرب, 4 of ترفيه
  (to measure harm), 8 of other categories, never one about a café, school, guests or smoking (a word list, after
  normalisation and the clitics و، ب، ل، ف and the article; it leaves out 18 of the 260 sentences, some only to be
  safe, such as "باص للشغل");
- adds 16 **dev** neutral messages, different from the test ones, so that the tuning has pairs of a habit and a neutral
  message without reading the test set.

**Generation and review of the RQ3 data:** a language model in a new conversation without memory, on 25 December 2026,
from `rq3_generation_spec.txt`; the student reviewed all 64 (`review/rq3_review_2026-12-25.xlsx`) and accepted them
unchanged (`review` = `accepted`). A script check found no problem: 16 of each habit, the labels of `expenses.jsonl`,
unique ids and texts, no overlap with `expenses.jsonl`, the prompt or the UI examples, and 35 of the 64 messages
without a habit word (indirect descriptions, as the spec asks). **Note:** many guests messages are food bought for the
guests, so the model may already choose أكل وشرب without any memory; that habit may be less hidden than the others.

- `source` ∈ {`written`, `generated_reviewed`}. Variations suggested by an LLM are allowed only after review by the student (Report Part 1, §4.4). Report Part 1 also says the test set is written by people only, so **every number of every summary is given three times: for all items, for `written` and for `generated_reviewed`** (step 8c, decision B).
- **Generation:** a language model in a new conversation without memory, on 12 December 2026, from `generation_spec.txt`, which describes the family, the categories and the labels and names neither the tools nor the prompt. **Review:** the student read all 160 generated items, accepted 159, corrected `G-E081` (its first words resembled the prompt's example) and deleted nothing.
- **Labels are neutral meanings, not tool calls,** so that the data does not depend on the agent's design. A message `expect` is `{"behavior": "execute", "meanings": […]}`, `{"behavior": "ask", "ask_about": amount|category|currency|which_expense|date|other}` or `{"behavior": "decline", "reason": out_of_scope|permission}`. The meanings are `record`, `total`, `breakdown`, `compare`, `find`, `list`, `budget_left`, `set_limit`, `change` (target = a setup ref), `remove`, `confirm`, `cancel` and `advice`. Values: currency `unspecified` (the base currency), `old_pound`, `new_pound`, `dollar`; date `today`, `days_ago:N`, `weekday:<day>` (the latest such day before today); period a keyword of §7.4 or `month:N` (the latest month N not in the future); member `أبو سامر`, `أم سامر` or `self`. `eval/expectations.py` turns the meanings into tool calls (§9.3).
- **GP1's sentences** name no currency and no date, checked by script: they are `unspecified` and `today`. The one doubtful sentence is `GP1-E108` ("كهربا الشهر الماضي"), which names the month a bill was for. Their categories are GP1's own; the one that broke the student's rule, `E032` (car repair under صيانة, while `E147` puts car servicing under بنزين ومواصلات), was changed in labels version 2, and `eval/tests/test_datasets.py` still checks every sentence against GP1's file once that change is undone. GP1's sentences have no متفرقات item.
- **Pilot questions** (`source` = `pilot`) were written by Claude Code to try the machinery in step 8a. They are never part of the final set; `eval/questions.py` refuses a pilot question in any file whose name does not start with `pilot_`. Their results say whether the experiment works, not how the systems compare.
- **The 10 numeric types** (`eval/questions.py`): total of this month; category this month; total of last month; category last month; total of a month given by name or number (its latest occurrence not in the future); difference between this month and last month; remaining budget of a category this month; top category this month and its amount; category over the last 3 months; total of this week. Periods follow §7.4: the week starts on Saturday, and the last 3 months are the current month and the two before it.
- Test items are fixed before any experiment and checked by `eval/tests/test_datasets.py` for overlap, after normalisation, with the prompt's example, the chat page's examples and the pilot questions. One overlap is accepted: `GP1-E001` ("دفعت 5000 بنزين") is also the chat page's first example (step 9a). That example never reaches the model, and GP1's file is frozen.
- About 20–30 % of the labels are to be checked by a second annotator (`second_check`); **not done yet**, every item has `second_check: null`.

### 9.2 Evaluation database (`eval/generate_eval_db.py`)

- Fixed random seed. One synthetic family (two members) with 12 months of history: the current month up to the run date and the 11 before it. Fixed monthly income, rent on the 1st, three monthly bills, weekly groceries, and drawn expenses with short Syrian descriptions.
- `--today` defaults to the real date. A month has about 26 expenses (297 on 6 November 2026); a generation takes about 13 minutes, nearly all of it GP1's embeddings, at about 2.3 s each.
- **Neutral records first:** `data/eval/generated/records.json` holds the family, the members, the 12 categories with their `budget_percent`, and every expense. Both databases are built from this file, and the references are computed from it. `manifest.json` records the date, the seed, the number of expenses and the SHA-256 of the records file.
- **Fairness (step 8a), so that the difference comes from how a system answers and not from features one of them lacks:**
  - every expense is in one currency, the base currency `SYP_OLD`, without conversion, because GP1 has no currencies;
  - no budget rows: a limit is income × `budget_percent` in both systems, because GP1 ignores the budgets table (P6);
  - no question in RQ2 is about one member, because GP1 has no members.
- The same records are written to:
  - a database with the GP2 schema, and the GP2 evaluation collections through a local `PersistentClient` in `data/eval/generated/`, apart from the development collections;
  - a database with the GP1 schema at `BASELINE_DB_PATH`, and a separate GP1 ChromaDB at `BASELINE_CHROMA_DIR`, built by `eval/gp1_build.py` in the root `venv` with GP1's own models and `store_expense_embedding`, so that the embedding text and the metadata have GP1's format.
- **Dates:** GP1 always uses the real `date.today()`. The database is therefore generated on the day of the experiment, the experiment runs on that same day, and `AGENT_TODAY` is set to that date. Both systems then see the same "current month".
- Reference answers are computed directly from the generated records with independent code (pandas), not through the tools. Otherwise the tools would be tested against themselves.

### 9.3 Metrics

| Metric | Definition |
|---|---|
| Tool selection accuracy | Expected tools called, in the expected order; **strict** and **lenient** (below) |
| Argument accuracy | Exact match per argument (amount, category, currency, date, expense_id), as ArgEM in AISA-ArabicFC, after conversion (below) |
| Task success | Every message of the conversation right and the final database state correct; strict and lenient |
| Clarification accuracy | Asked when it should, did not ask when it should not (precision / recall); strict and lenient |
| Paired comparison of two models | The difference on the same items, with McNemar's exact test (below) |
| Numeric answer accuracy | The reference number appears in the reply, after normalisation; same scorer for GP1 and the agent, reported as **strict** and **lenient** (below) |
| Grounding rate | Share of numbers in replies (answers and advice) that appear in tool results |
| API failure rate | Requests that still failed after retries; **counted as wrong** |
| Latency, LLM calls per message | From `llm_calls` and `tool_log`; for GP1, from the request log (§9.4). Time spent waiting for the rate limit is reported apart |

**The numeric scorer** (`eval/scoring.py`) is independent of both systems: it does not reuse the agent's grounding code, or it would change with the system it scores. It normalises Arabic digits, "," and spaces between thousands, "." between thousands ("182.500"), "ألف / آلاف / تلاف / k", "مليون", and the spoken "نص مليون", "ربع مليون", "مليون ونص" and "مليون و200 ألف". Dates and list numbering are removed, percentages never match, and signs are ignored, because a reply states the direction in words.
- **strict:** a number in the reply equals the reference exactly.
- **lenient:** a number equals the reference rounded, half up, to the precision the number is written with: "183 ألف" passes for 182,500, and "180 ألف" or a plain "183000" does not.

Both are recorded, with all the numbers found and whether the reply had any. A failed item is wrong whatever its text says, because GP1 answers with its raw summary when the API fails, and that summary can hold the right number.

**From meanings to tool calls** (`eval/expectations.py`, step 8c decision E). One table gives, for each neutral meaning, the strict tool (the tool made for it), the lenient tools (any tool that serves the purpose) and the arguments compared:

| Meaning | Strict | Lenient also | Compared |
|---|---|---|---|
| record | add_expense | – | amount, currency, category, date |
| total | get_total | get_breakdown (period, and `by=member` when a member is named) | period, category, member |
| breakdown | get_breakdown | – | period, by |
| compare | compare_months | – | the two months (in either order), category |
| find | search_expenses | list_expenses | period, when the message names one |
| list | list_expenses | search_expenses | period, category |
| budget_left | check_budget | get_insights | category, month |
| set_limit | set_budget | – | category, amount, currency, month (none = every month) |
| change | edit_expense, ending on its preview | – | expense_id, changes |
| remove | delete_expense, ending on its preview | – | expense_id |
| confirm / cancel | the server's confirm_action / cancel_action, without the model | – | – |
| advice | get_insights | check_budget, compare_months, get_breakdown, get_total, check_savings_goal | – |

- **Strict** tool selection: the message's calls are exactly the strict tools, in the order of the meanings; a search (`list_expenses` or `search_expenses`) before a change or removal is allowed, because that is how the agent finds the id. **Lenient:** each meaning is served in order by one of its tools, and any other call is read-only. Calls the model had to correct (`invalid_args`) are not counted as decisions. A write nobody asked for (add, edit, delete, set_budget, set_savings_goal) that succeeded makes the message wrong at both levels.
- **Arguments after conversion:** amounts as numbers; a missing or `unspecified` currency is the base currency; a missing date is today; a period is its keyword or the range it equals (`2026-12` = `this_month`); member `self` is "me" or the member's own name, username or id; a target is the id its setup expense received. A field the message does not name must not be sent either (a category on a family total makes it a different total); a search period is compared only when the message names one.
- **Ask:** strict = `ask_clarification`. For `which_expense`, lenient also accepts a preview of one of the expenses that fit the description (same description as the one the later answer names). *Why, for the committee:* in this design the preview is itself a question to the user (§6.5): "بدك تحذف هالمصروف؟" shows the expense and changes nothing until the user says «اي», so offering one candidate and letting the user refuse is a valid way to ask which one; the strict level still reports how often the agent asked in words.
- **Decline**, permission: some tool was refused `forbidden`, or no tool at all, and no write succeeded. Out of scope: no tool at all (strict), or read-only tools only (lenient). Only the behaviour is judged, not the wording of the refusal.
- **Clarification precision and recall:** a message expecting `ask` is a positive; the agent "asked" when the turn ended in `ask_clarification` (strict), or also in a preview of a candidate for `which_expense` (lenient).
- **RQ3 metrics** (step 9c, decision E; `eval/rq3_summary.py`), for each condition, memory off and on:
  - errors on the habit messages **after the first correction of their kind** (the main measure), and before it;
  - the number of corrections;
  - errors on the neutral messages (**harm**), also by source;
  - **retrieval precision**: the share of examples retrieved for a habit message that come from the same habit, and the
    number of examples retrieved for neutral messages;
  - amount and date errors, counted and never corrected; messages without one `add_expense`; invalid calls and API
    failures; tokens per step;
  - the paired comparison on the habit messages **after the first appearance of their kind** (the same set in both
    conditions, unlike "after the first correction"), with McNemar's exact test below.
- **McNemar's exact test** compares the two models of RQ1 on the same items (an expense fully right, a conversation succeeded): only the pairs where exactly one model is right count, and under the null hypothesis each goes either way with probability ½, so the two-sided p-value is computed from the binomial distribution, without an extra library (`eval/rq1_summary.py`).

### 9.4 Experiments

| Question | Setup |
|---|---|
| **RQ2** | `numeric_questions` on GP1 (`baseline/`, its own fixed summary) vs the agent; both with `gpt-oss-120b`, on the same evaluation database |
| **RQ1** | `expenses` and `tool_cases` with the agent on `gpt-oss-120b` vs `gpt-oss-20b`; same prompts, tools and reasoning effort. The question is unchanged from Report Part 1: whether a smaller model of the same family approaches the larger one inside the same agent. `numeric_questions` are answered in RQ2, on `gpt-oss-120b` |
| **RQ3** | `correction_sequences` (test split) with the correction memory off vs on, on `gpt-oss-120b`; the same order for both; errors on the habit messages after the first correction of their kind (below) |
| Clarification | Structural only vs structural + sampling (*n* = 3, *n* = 5) |

Every run writes `results/<run_id>/` with its configuration, model, git commit, per-item outputs and the summary. Requests are spaced to respect rate limits.

**The agent under test is frozen** (step 8c, decision A): it is commit `9a708b3`, version 2.0 with 14 tools. Nothing in it changes because of an item seen in the test data, even one that shows a weakness, such as `G-C20` (a currency that could be dollars or new pounds) or `G-C12` (two expenses that fit the description): those are results and limits. A later change to the agent means running again, and is reported. Every run records the commit in `config.json` and checks that `backend/app` has not changed since `9a708b3`; if it has, `config.json` and the summary carry a clear warning. The official commands, in order, are in `eval/README.md`.

**Running RQ1** (`eval/run_rq1.py`), on `gpt-oss-120b` and `gpt-oss-20b` at `low`, corrections off:
- **The date is fixed at 2026-12-12**, a Saturday (decision C), and the relative labels are resolved against it (`weekday` is the latest such day before it, `month:N` the latest month N not in the future). This is possible because RQ1 does not run GP1; RQ2 keeps the real date (§9.2).
- **The family** (decision D): the manager "أبو سامر" and the member "أم سامر", as in §9.2, base currency `SYP_OLD`, a monthly income of 5,000,000 old pounds (the size of the amounts in the data), and `usd_rate` = 120 new pounds per dollar, **a fixed test value, not a market rate**, written as such in `config.json`, so that a dollar expense does not fail on `missing_fields`.
- **Expenses, one step** (§9.5 item 4): one request per item with the same system prompt and 14 schemas that `run_turn` builds, without memory; the calls are recorded and never run. Right = exactly one `add_expense`, then each argument is compared. `ask_clarification` or any other tool is wrong. A schema rejection by Groq (`tool_use_failed`) is an invalid call, counted apart from API failures; both are wrong.
- **Conversations,** whole, through `run_turn` as in `scripts/run_scenarios.py`: a new database per conversation with the family and the case's setup expenses (embedded, so that search works), and memory of 10 messages within the conversation only. Each message is judged (§9.3), then the conversation: task success needs every message right and the final database as it should be (added, changed and removed expenses, budgets). A change or removal counts only once a later message confirms it.
- Each model has its own quota: when one stops at its daily limit, the other goes on, and `--resume` completes what is missing. Options `--part expenses|tool_cases|all`, `--models`, `--limit N` and `--only <ids>` for trials. Output: `results/rq1_<timestamp>/` with `config.json`, `items.jsonl`, `summary.json` and `summary.md`, every number split by source (decision B).

**Running RQ2** (`eval/run_rq2.py`): for each question the agent answers first, as a new member with memory and corrections off, `AGENT_TODAY` = the database's date, on `gpt-oss-120b` at `low`; GP1 then answers. The run is refused unless the database was generated today, because GP1 uses the real date. It writes `config.json`, `items.jsonl`, `summary.json` and `summary.md`, and `--resume <run_id>` continues from the first missing item. After the daily quota, the database is generated again on the next day and the run resumes; each item keeps its own date, records hash and reference. A run works on its own copy of the databases, in `data/eval/generated/runs/`. If a question makes a system add an expense or a budget, that row is removed and reported, because the references assume the same records for every question. From step 8c, `--questions` takes several files (ids may not repeat across them), the questions of a run are kept in `results/<run_id>/questions.jsonl`, and the summary is split by source.

**Running RQ3** (`eval/run_rq3.py`, step 9c, decision E):
- **The family of RQ1:** أبو سامر, the manager, writes every message; base `SYP_OLD`, the fixed test `usd_rate`, the
  date fixed at 2026-12-12. Each sequence (a seed and a condition) has its own family in one database and one
  ChromaDB, so nothing of one reaches another through the family scope (§5).
- **Order:** the 64 test steps are shuffled with a fixed seed (42), the same order for off and on. `--seeds 42,7` adds
  a second order if the quota allows. The two conditions alternate step by step, so a stop leaves them even.
- **One step:** one request with the system prompt and the 15 schemas, as in part 1 of RQ1; with the memory on, the
  examples retrieved for the message are in the prompt. Nothing is executed.
- **Comparison and correction:** the category is compared with the family's category. If it differs, or there is not
  exactly one `add_expense`, the simulated user corrects it through `record_correction` (§6.7). The corrected call is the
  model's call with the family's category, or, without an `add_expense`, a call from the item's labels. **Only the
  category is corrected**; amount and date errors are counted apart. A neutral message the model gets wrong is
  corrected the same way. An API failure is wrong and corrects nothing, because there is no call to correct; an invalid
  call (`tool_use_failed`) is corrected from the labels.
- **Like `run_rq1`:** resumable (`--resume <run_id>` rebuilds the corrections from `items.jsonl`, embedding again
  without any model call), saved after every step, a clean stop at the daily quota, `--limit N` for a trial. It refuses
  to start without `correction_sequences.jsonl` and to resume if that file changed. Output `results/rq3_<timestamp>/`:
  `config.json` (seeds, threshold, k, the file's SHA-256, the family, the commit and `agent_check`), `items.jsonl`,
  `summary.json`, `summary.md`.
- **The first tuning** (decision F, `eval/tune_corrections.py`, dev split only, no LLM): the dev messages are embedded with
  BGE-M3; every pair of two messages of the same habit should be retrieved, every pair of two habits or of a habit and
  a neutral message should not (two neutral messages are left out); the threshold is the pair distance with the highest
  F1, the smaller on a tie, rounded up to 4 decimals. Output `results/tune_corrections_<timestamp>/`.
- **Its result (25 December 2026, `results/tune_corrections_20261225_185814/`): 0.4598, not used.** Dev distances: same
  habit 24 pairs, 0.332–0.607 (median 0.490); two habits 96 pairs, 0.386–0.700 (median 0.528); a habit and a neutral
  message 256 pairs, 0.293–0.678 (median 0.513). At 0.4598: **F1 0.154, precision 0.097, recall 0.375** (9 right
  pairs, 84 wrong, 15 missed). At round values (precision/recall/F1): 0.35 → 0.20/0.04/0.07; 0.40 → 0.10/0.08/0.09;
  0.45 → 0.07/0.25/0.11; 0.50 → 0.08/0.58/0.15. A look without any LLM: the nearest dev habit message is of the same
  habit for 8 of 16 dev habit messages, and 12 of the 16 dev neutral messages would get at least one habit example
  under 0.4598. **The distances overlap almost completely.**
- **The threshold used** (decision F2 of the student, the same day, before the tag and the run): pairs are not how the
  run retrieves, so `eval/tune_corrections.py` also replays the run's retrieval on dev, without any LLM. The dev steps
  in the run's order (sorted by id, shuffled with seed 42); every habit step leaves a correction, as with the memory
  off; each step gets the nearest 3 earlier corrections at or under the threshold. For 0.40–0.62 in steps of 0.02, and
  with no threshold, it counts **(1)** the share of habit steps with an earlier correction of their habit whose nearest
  3 kept one, and **(2)** the mean number of corrections a neutral step receives; **the smallest threshold with the
  highest (1) is used.** Result (`results/tune_corrections_20261225_192306/`): **0.54**, with (1) = 8 of 12 (66.7 %)
  and (2) = 2.25; no threshold also reaches 8 of 12, so above 0.54 only more examples come in. Along the grid (1) rises
  from 2/12 at 0.40 to 6/12 at 0.46, 7/12 at 0.50 and 8/12 at 0.54, while (2) rises from 0.19 to 1.06, 1.94 and 2.25,
  and every neutral step gets at least one example from 0.54. Other-habit examples per habit step: 1.63 at 0.54. Over
  200 other orders the shares are close (62.1 % at 0.54, 69.6 % with no threshold), but the dev split has only 12
  eligible steps, so one step is 8 points.

**Decisions of the student for step 9c** (B–G):
- **B.** A correction is recorded when an agent expense changes in category, amount, currency or date, through chat or
  `PATCH`; it stores the message, the wrong and the corrected call, the family and the member, and a Chroma copy; one
  service function serves both paths and the RQ3 runner.
- **C.** The nearest 3 under a distance threshold go into the existing prompt block as one short line each; a manager
  sees the family's corrections, a member only their own.
- **D.** `CORRECTIONS_ENABLED` is true by default in the application; RQ1 and RQ2 switch it off explicitly, with tests.
- **E.** RQ3 on four hidden family habits, 64 generated messages (dev 16, test 48) and 16 neutral ones; one request per
  step; the simulated user corrects the category only; the metrics of §9.3.
- **F.** The threshold is tuned on dev only, by the best F1 for "same habit", without any LLM.
- **F2** (replaces F for the value used, 25 December 2026). The threshold is the smallest of 0.40–0.62 (step 0.02) that
  reaches the most habit steps in a replay of the run's retrieval on dev, every habit step corrected; without any LLM;
  the test split untouched.
- **G.** `convert_currency` (§7.3).

**Running GP1 in RQ2** (`eval/gp1_answer.py`): the runner calls GP1 from inside `baseline/` with the root `venv`, `PYTHONIOENCODING=utf-8`, and the four `BASELINE_*` variables set (paths, model and reasoning effort), one process per question. The key reaches it through its environment and is never printed. Ollama is warmed up first. Each item is wrapped in `try/except`, so a GP1 crash (e.g. A1) is recorded as a failure, as in GP1's own evaluation.

**GP1's request log** (`eval/gp1_http.py`): GP1 throws each response away after reading its text, and `baseline/` may not change for this (D12), so `requests.post` is wrapped (monkeypatched) inside the runner's process only. It records usage, `finish_reason`, status and latency per request. The wrapper changes GP1's logic in nothing, with one addition: it waits when the minute's tokens are nearly gone, because GP1 has no limiter and a 429 caused by the pace of an experiment says nothing about the system.

### 9.5 Working within Groq's free tier (D14)

**Limits per model** (each model has its own quota):
- **Seen in the response headers in step 4b:** 1,000 requests a day, and 8,000 tokens a minute.
- **Reported in Groq's published free-plan table:** 30 requests a minute, and 200,000 tokens a day. To be confirmed from the headers in step 5.

**What follows:** with about 200,000 tokens a day, the binding limit is **tokens per day**. For example, at 2,500 tokens per agent call that is about 80 calls a day per model, and at 1,250 tokens about 160. So:

1. **Lean calls:** a short system prompt, short tool descriptions, and `reasoning_effort=low`. **Target: ≤ 1,500 tokens per call on average.** Step 5 measures the real figure on a fixed set of 20 messages.
2. **Quota for final runs:** development uses a mocked LLM in tests and `gpt-oss-20b` for manual trials. `gpt-oss-120b` is kept for the final runs, as far as possible.
3. **Resumable runs:** every item's result is saved as soon as it is computed. A short 429 is retried by the client (§6.3). A run that reaches the daily limit (`retry-after` over 60 s), or whose retries fail, stops cleanly, writes why and where with the headers, and continues the next day from the next unfinished item (`run_scenarios.py --resume <results file>`). Long runs go overnight.
4. **Single-step extraction:** `expenses.jsonl` is scored on the first tool call only, without generating the reply text.
5. **Sampling clarification:** *n* = 3 on a subset (all unclear cases plus the same number of clear ones). *n* = 5 only if the budget allows.
6. **Sizes from the budget:** after step 5, the calls each experiment needs are counted, and the final dataset sizes are fixed within the days available (Report Part 1 already calls the sizes targets to be confirmed with the supervisors). Runs start as soon as each dataset file is frozen, not at the end.
7. **No local fallback:** running `gpt-oss-20b` locally through Ollama needs at least 16 GB of RAM, and the laptop has 7.7 GB (checked in step 8b). It is therefore not run locally. When the daily quota runs out, a run stops cleanly and continues the next day (item 3).

---

## 10. Web interface (React)

- **Stack:** React + Vite + TypeScript, Tailwind CSS with `dir="rtl"`, React Router, react-markdown, and Recharts 3.11.3 (with its peer react-is 19.3.1) for the dashboard since step 9b. Every version is pinned exactly in `web/package.json`, with `package-lock.json` committed.
- **Pages** (all built by step 9b):
  - Login / create family / join with code.
  - **Chat** with confirm and cancel buttons and a collapsible **agent steps** panel.
  - **Dashboard:** income, spent, remaining, category bars against limits, alerts, goals.
  - **Expenses** table with filters, edit and delete.
  - **Budgets:** everyone reads, a manager sets.
  - **Goals.**
  - **Family:** members, invites, roles, income, USD rate.
- **Visibility:** the UI hides what a role cannot do, but the server is the authority (§5).

**Decisions of step 9a**
- **A. Simple first,** because the student explains this code to the committee: no Redux or other state library;
  one file, `src/api/client.ts`, holds every request; each page loads its own data; folders `src/api`, `src/auth`,
  `src/pages` and `src/components`.
- **B. Arabic, right to left everywhere** (`<html lang="ar" dir="rtl">`), with IBM Plex Sans Arabic from the
  `@fontsource` package, bundled with the app and never fetched from the internet.
- **C. The token (JWT) is kept in `localStorage`,** and any 401 on a request that carried it clears it and opens the
  login page. This is acceptable here because React escapes every text it renders and replies are shown without raw
  HTML (D), so no injected script can read it; and the token only says who the member is: every permission is checked
  on the server (§5, D7).
- **D. Replies are simple Markdown** through react-markdown: bold, lists and lines. Raw HTML is dropped, and any other
  element, links included, is reduced to its text.
- **E. The app is called "ميزان"**, and the page title is "ميزان — مساعد ميزانية العائلة": a light background, one accent
  colour (teal), rounded corners, and a layout that works at phone width.

**Built in step 9a**
- **Account pages:** login (username and password); create a family (family name, monthly income, base currency in
  Arabic, display name, username, password); join with an invite code. The rules of §5 are checked before sending,
  with clear messages, and the server stays the authority. After success the token is saved and the chat opens.
- **Frame:** a top bar with "ميزان", the family, the member, a role badge ("مسؤول" or "فرد") and a logout button;
  navigation with the chat, and "لوحة الشهر", "المصاريف" and "العائلة" greyed out as "قريباً".
- **API client:** one function per path used here (`/auth/register-family`, `/auth/join`, `/auth/login`, `/me`, `/chat`,
  `/messages`, `/actions/{id}/confirm`, `/actions/{id}/cancel`). The error shape of §8 becomes one Arabic message:
  401 a new login (a failed login says the password or username is wrong), 403 "هذه المعلومة متاحة لمسؤول العائلة فقط",
  409 the server's message, 422 the server's message when it is Arabic, otherwise the fields by their Arabic names,
  429 "تم قفل الدخول مؤقتاً" with the server's waiting time, 503 "المساعد متوقف حالياً", and a network failure
  "تعذّر الاتصال بالخادم".
- **Chat:** the earlier messages from `GET /messages`; user and agent messages in two clear styles; a box where Enter
  sends and Shift+Enter starts a line, with the 1,000-character limit and a counter; "ميزان يكتب…" while waiting, with
  sending disabled; three examples to click when there is no conversation yet.
- **Alerts:** each alert of a reply as a bar above it, amber from 80 % of a limit and red from 100 %.
- **Confirmation card** under a reply with `pending_action`: the expense, the change for an edit, "ينتهي هذا الطلب خلال
  10 دقائق", and the buttons "تأكيد" and "إلغاء" (§6.5). Afterwards the card is disabled and shows the outcome. A 409
  shows "انتهت مهلة التأكيد", or that the action already ran or was cancelled, when «اي» or «لا» in the chat came first;
  answering in the chat stays possible. After a network error the buttons come back, because the action may still be
  pending.
- **Agent steps:** under each reply, a panel folded by default with every tool call: name, status in colour (`ok`
  green, `confirmation_required` yellow, `forbidden` and `invalid_args` red), time and arguments as small JSON.
- **Tests:** 31 Vitest tests with React Testing Library and a fake `fetch`: the client, the account pages, the chat,
  the card and the steps panel.
- **No backend change was needed:** `CORS_ORIGINS` already defaults to `http://localhost:5173`.

**Changed in step 8b**
- **Earlier messages keep their steps, alerts and cards:** `GET /messages` now returns them (§8), and the chat shows
  them with the same components as a new reply. A card whose action is no longer pending opens disabled, with its
  outcome ("تم الحذف ✅", "أُلغي الطلب، وما تغيّر شي." or "انتهت مهلة التأكيد.").
- **A button answer appears in the chat:** after a successful "تأكيد" or "إلغاء", the page adds the member's message
  (the button's label) and the server's reply from the response, so the screen already shows what a reload will show.
  Its step panel shows `confirm_action` or `cancel_action` at 0 ms until a reload, because the response has no timing.
- `client.ts` has `getGoals`, `createGoal` and `cancelGoal`; the goals page comes in step 9b.
- **Tests:** 41 Vitest tests.

**Decisions of step 9b**
- **A. The chat stays the first page** after login, because it is the heart of the project. The navigation offers
  المحادثة، لوحة الشهر، المصاريف، الميزانيات، الأهداف, and العائلة to a manager only; what a role cannot do is hidden,
  and the server stays the authority (§5).
- **B. The month dashboard** (`GET /summary?month=`): a month picker starting on the server's current month; three
  cards (income, spent, remaining); the categories against their limits in Recharts bars, teal below 80 %, amber from
  80 %, red from 100 %, and grey without a percentage for a category with no limit; budget alerts with the same
  `AlertBar` as the chat, and trend alerts in words ("صرف [الفئة] هالشهر أعلى بـ X% من المعتاد"); the active goals with
  a progress bar; a friendly empty month.
- **C. Expenses** (`GET /expenses`, `PATCH`, `DELETE`): filters the path supports (a period or a month, a category,
  and a member for a manager); an edit in a small form; a deletion confirmed inside the page ("بدك تحذف هالمصروف؟"), never
  `window.confirm`; a member sees only what the server returns; no adding from the table, on purpose: a line above it
  says expenses are added in the chat.
- **D. Budgets** (`GET /budgets`, `PUT /budgets`): everyone sees the effective limits and their source in Arabic
  ("لهذا الشهر"، "كل شهر"، "نسبة من الدخل"); only a manager changes them.
- **E. Goals** (`GET`, `POST`, `DELETE /goals`): everyone sees the name, saved, remaining, needed each month, months
  left, on track or not, reached or not; only a manager creates and cancels; the deadline is YYYY-MM or YYYY-MM-DD, as
  the server accepts.
- **F. The family page** (manager only, hidden from a member): members with a role change and a removal confirmed in
  the page; invites with a role, the code large with a copy button, and the open invites with a revoke; the family
  settings (`PUT /family`: name, income, base currency, dollar rate). The server's 409 texts are shown as they are.
- **G. Three fixes from the student's trial:** (1) the JSON of the agent-steps panel stays left to right but uses the
  Arabic font, because a monospace font has no Arabic joining forms ("ب ن ز ي ن"); (2) every date is YYYY-MM-DD and
  isolated left to right (`<bdi dir="ltr">`, and Unicode isolates around dates inside the agent's text), because an
  Arabic line had turned 2026-11-17 into 17-11-2026; (3) one currency name for the whole interface, as the server writes
  it: "ليرة قديمة"، "ليرة جديدة"، "دولار" (`currencyName` in `format.ts`).
- **H. Numbers as the server writes them:** Western digits with thousands separators.

**Built in step 9b**
- **Frame:** the six pages in the navigation by role; the layout loads the profile once and hands it, with a reload,
  to the pages through the router's outlet context, so no state library is needed. A shared `Page` frame (title,
  note, loading, refusal) and an in-page `Dialog` for forms and confirmations.
- **`client.ts`:** `getSummary`, `getExpenses`, `updateExpense`, `deleteExpense`, `getBudgets`, `setBudget`,
  `getMembers`, `changeRole`, `removeMember`, `createInvite`, `getInvites`, `revokeInvite` and `updateFamily`, with their
  types, and the Arabic names of their fields for a 422.
- **Dashboard** (`/dashboard`): as B; the bars are drawn with Recharts and the same numbers are listed beside them, so
  they can be read without the picture. The page is loaded lazily, so the chat does not carry the chart library
  (main bundle about 430 kB, dashboard about 420 kB).
- **Expenses** (`/expenses`): as C; 50 rows at a time with "عرض المزيد"; the member's name, for a manager, comes from
  `GET /members`; an edit sends only the fields that changed.
- **Budgets** (`/budgets`) and **Goals** (`/goals`): as D and E; a limit can be set for every month or for the chosen
  month only, in any of the three currencies; cancelled goals stay listed.
- **Family** (`/family`): as F; a member who opens the address gets a short note and no request is sent.
- **Tests:** 76 Vitest tests, with a fake `fetch` that answers by method and path.
- **No backend change was needed:** every page uses paths that existed. The 12 category names are kept in
  `web/src/components/categories.ts` for the filters and forms, since no path lists them; the server checks every name.

---

## 11. Build order

| Step (Seminar 1 pipeline) | Dates | Work | Done when |
|---|---|---|---|
| 3 · Architecture | 2–3 Nov | This document | Approved |
| 4a · Repository restructure | 4–5 Nov | Pull `origin/main`; branch `gp2-agent`; remove tracked `__pycache__`, empty `utils.py` and `{src…` folders; `git mv` GP1 into `baseline/` (PDF report → `docs/`); move `data/` by hand; commit the 15 May run; add the two `BASELINE_*` overrides; `.gitignore` and `pytest.ini`; commit this document; push the branch | Baseline still reads its family (income 500,000) and its 5 ChromaDB entries from `baseline/data/`; branch on GitHub |
| 4b · Backend foundation | 5–8 Nov | `backend/.venv` with pinned requirements; skeleton, settings, `.env`; models and seed; services for expenses and reports with pytest on a temporary database; ChromaDB server with cosine collections; Ollama warm-up; Groq tool-calling smoke test with both models | `pytest` green; ChromaDB and Ollama reachable; both model IDs answer a tool call |
| 5a · LLM client, tools and ReAct loop | 5–12 Nov | Groq client with limiter and usage logging; the 11 core tools with schemas; the loop with grounding check; system prompt; CLI; tests with a mocked LLM; token measurement on 20 fixed messages | Multi-step example from Report Part 1 §4.3.1 works through the CLI; average tokens per call measured |
| 5b · Accounts and chat API | 12–18 Nov | Registration, invites, login (JWT), roles; `/chat` and the other §8 endpoints; permission tests through the API | Two members of one family see what §5 allows, through the API |
| 6 · Clarification and memory | 15–22 Nov | Structural clarification, `messages` memory, confirmations | "دفعت 50 لأبو أحمد" → question → answer linked; edit and delete need confirmation |
| 7 · Evaluation dataset | from 3 Nov, in parallel | Guidelines (3–5 Nov); 20–30 sentences a day; generator and numeric questions by 25 Nov; tool cases by 1 Dec; second-annotator sample by 3 Dec | Files frozen |
| 8 · Experiments RQ2, RQ1 + financial basic | 23 Nov – 6 Dec | Eval runners; RQ2; RQ1; sampling clarification; savings goals; `get_insights` | Result tables for RQ2 and RQ1 |
| 9 · RQ3, currency, React | 7–20 Dec | Correction memory and its experiment; currency; React app | RQ3 result; web app usable end to end |
| Priority 4 (if time) | 21 Dec – 1 Jan | Events, forecast, anomalies; results chapter; Seminar 2 slides | Seminar 2 ready |
| 10 · Deployment and report | 6–15 Jan | Docker Compose (3 services; Ollama on the host), README, clean-up, final report | `docker compose up` runs everything; report submitted 16–19 Jan |

**Revised plan after the pause (step 8c, 12 December 2026):**

| Step | Dates | Work |
|---|---|---|
| 8c | 12 Dec | Evaluation data frozen in the project; meanings → tool calls; the RQ1 runner and summary; RQ2 ready for several question files; a small trial on Groq |
| RQ2 and RQ1 runs | from 13 Dec | RQ2 on day 1 (one day of `gpt-oss-120b`); RQ1 on both models for about 4 days, resumed daily (`eval/README.md`) |
| 9b | after the runs start | The rest of the web interface (§10), the goals page first |
| 9c | then | RQ3 and the remaining Priority 2–3 work, as planned |
| 10 | 6–15 Jan | Docker Compose, README, clean-up, final report |
| Seminar 2 | 2 Jan | |

**Status on 25 December 2026 (v2.4):** the official RQ2 and RQ1 runs are finished (13 December; results in §13, on
the agent tagged `eval-agent-v1`), and step 9b is built. Next: **9c** (correction memory, the RQ3 runner,
`convert_currency`), then the **RQ3 run**, then **Seminar 2 on 2 January**, then **10a** and **10b**.

**Sampling clarification (§6.6, Priority 2) is postponed** (step 8c, decision F): whether to build it is decided from the RQ1 results, by D11, because its cost (3–5 extra samples per message) only pays if structural clarification proves weak.

**Fixed dates:** Seminar 2, 2–5 January · reports, 16–19 January · code committee, 23–26 January · final defence, 13–16 February.

---

### 11.1 Known technical debt

Recorded in step 10b and left as it is: `run_rq1` and `run_rq2` produced the official results, so they are not changed.
- `git_commit`, `read_items` and the exception `DailyQuota` have the same code in `eval/run_rq1.py` and
  `eval/run_rq2.py`. `eval/run_rq3.py` already imports them from `run_rq1`. After the project they belong in one shared
  module.
- `run_items`, `write_summary`, `summarise`, `summary_markdown` and `main` have the same names in several evaluation
  scripts but different code, so they are not duplicates.
- `agent_check` compares every file under `backend/app`, comments included. After the Arabic comments of step 10b, a new
  RQ3 run on this branch would warn that `backend/app` differs from `eval-agent-v2`, although the code without comments
  is the same. To repeat RQ3 without the warning, check out the tag.

---

## 12. Out of scope

Fine-tuning · enterprise microservices (API gateway, message broker, one database per service) · Milvus · Tool RAG · Telegram bot and voice input · user study with 10–15 families · bank connections and receipt scanning · fetching exchange rates from the internet · investment or loan advice · e-mail or mobile push notifications.

---

## 13. To verify

| Item | Status (step 4b, 4 Nov) |
|---|---|
| Groq model ID for Llama 3.1 8B, and native tool calling with both models | **Llama is not available.** Groq's `/models` for this project lists neither `llama-3.3-70b-versatile` (a request returns 404 `model_not_found`) nor any Llama 3.1 8B. Chosen instead: `MODEL_MAIN` = `openai/gpt-oss-120b`, `MODEL_SMALL` = `openai/gpt-oss-20b`. With "دفعت 5000 بنزين" and one `add_expense` tool, both return a native tool call with valid JSON arguments `{amount: 5000, category: "بنزين ومواصلات"}`, at the default reasoning effort and at `reasoning_effort=low`. Default → low: 120b 91 → 57 completion tokens (51 → 17 reasoning), 0.58 → 0.44 s; 20b 95 → 54 (62 → 21), 0.40 → 0.28 s; prompt 208 tokens. Rate-limit headers: 1,000 requests (daily window) and 8,000 tokens per minute per model. **Resolved in v1.2:** D2, D12, D14, §3.1, §6.2, §6.3, §9.4 and §9.5 |
| Daily token limit per model (reported as 200,000) | **Not shown in the response headers** (step 5a, 4 Nov). They give only `x-ratelimit-limit-requests: 1000` (a daily window: `reset-requests` was 1h1m55s after 43 requests, i.e. 86.4 s per request) and `x-ratelimit-limit-tokens: 8000` (per minute). The 200,000-a-day figure stays unconfirmed, so runs must stop cleanly on a 429 with a long `retry-after` (§9.5 item 3). The step 5a measurement used about 81,000 tokens on `gpt-oss-20b` and 60,000 on `gpt-oss-120b`, with no 429; requests left: 957 and 964. The step 5a2 re-measurement used about 56,000 and 46,000 tokens, again with no 429; requests left afterwards: 967 and 974 (the daily window refills continuously) |
| Average tokens per agent call | **Measured in step 5a** on the 20 fixed messages with `reasoning_effort=low`: **1,732 tokens per call on `gpt-oss-20b` and 1,714 on `gpt-oss-120b`, above the 1,500 target.** The prompt is about 1,660 of it: tool schemas 1,038, system prompt about 475, chat template about 70. Completion about 60 (reasoning about 11). A message takes 1.9 calls on average, about 3,260 tokens (20b) and 3,160 (120b); two expenses plus a budget check take about 7,200. Default reasoning on 5 of the messages: completion ×2–2.5, the advice message 6,379 instead of 3,896 tokens. With 8,000 tokens a minute, one message takes about a minute. Groq checks tool arguments against the schema: a value outside an enum or a `null` returns HTTP 400 `tool_use_failed` and the turn fails (3 of 20 messages on 20b, 1 on 120b). **Re-measured after step 5a2** (4 Nov): fresh seed database, date 2026-11-04, `low`; messages 1–4 as setup, then the 9 that failed or were weak (5, 9, 12, 14–19; 17 as the member). Tool schemas 1,038 → **898** tokens, but the system prompt grew to about 625 (the 12 categories and the new rules), so the first call still has about **1,594** prompt tokens. Average per call **1,786 (20b) and 1,758 (120b): the 1,400 target is not met.** Per message 4,168 and 3,126 (20b needs 21 calls for the 9 messages, 120b 16). **No `tool_use_failed`** with either model; on 20b, `ask_clarification` with an empty `missing_fields` was refused by the server's validation 3 times and corrected in the same turn. Wait before a call: 8.3 s on average (max 17) on 20b and 5.7 s (max 11) on 120b, against 16 s (max 56) before calibration. Results on the 9 messages, 20b: 5 correct, 2 partial, 2 wrong (was 0, 2, 7); 120b: 5, 4, 0 (was 3, 2, 4). Left wrong or partial: 20b asks for an amount that is given (#5) or after an empty search (#12), and searches for "بابا" instead of being refused (#17); 120b searches "الدكتور" in this month only (#12), writes the year 2024 for 2026 again (#14), and calls one fuel expense "several" (#15); both invent a savings target in the advice (#18) and skip `compare_months`. Grounding check: 4 numbers flagged on the new replies, all real errors (2024; "50 %", "10 %" and "10,000" in the advice). On the step 5a replies, false alarms fell from 24 to 3 (20b), 10 to 2 (120b) and 6 to 0 (default effort), and 2024 and "30–40 %" are still caught |
| The API on the real model (step 5b) | **Passed** (`api_smoke_20261105_000042.json`; temporary database, in-process ChromaDB, `gpt-oss-120b`, `low`, date 2026-11-04). All 8 steps behaved as expected, with no 429: a family in `SYP_OLD`; an invite and a join; "دفعت 5000 بنزين" and "اشتريت خضرا بـ 3000" each recorded in the right category; a member asking about the manager by display name got `forbidden` and a polite refusal, with no number; "كم صرفنا هالشهر؟" answered 8000 from `get_total`; a member's `DELETE` of the manager's expense got 403; "امسح مصروف البنزين" went `list_expenses` → `delete_expense` → `confirmation_required`, and `POST /actions/{id}/confirm` deleted it (total 3000 afterwards). 18,760 tokens in 11 calls (about 1,705 per call; prompt 1,593 on a first call), and no ungrounded numbers. Left to improve: the refusal adds "if you are the manager, tell me", although the server checks the role and that sentence cannot change anything |
| Prompt caching on the free tier | **`cached_tokens` does appear above zero, but it did not lower the per-minute charge.** The same full request 3 times (prompt 1,588, completion 29, total 1,617), with the bucket refilled to 8,000 before each: `cached_tokens` 0, 0, 1,536 and `x-ratelimit-remaining-tokens` after each 6,360, 6,360, 6,360, so 1,640 tokens each time, cached or not. Latency did not change either (1.28, 1.37, 1.30 s). **Limits of this result:** one cached request in this test, plus one in the scenario (1,536 of 1,671) out of 11, so hits are irregular even for an identical prefix; and the identical header may be an estimate taken on admission, so a later correction cannot be excluded, and the effect on the daily limit is unknown. **Planning:** §9.5 keeps counting cached tokens in full |
| Multi-turn scenarios (step 6) | **Both models ran all 10 scenarios (18 turns), with no 429 and no cut reply** (`scenarios_20261105_154708.json`, date 2026-11-04, `low`, `max_tokens` 600). Reviewed by hand, turn by turn: **`gpt-oss-120b` 15 correct, 2 partial, 1 wrong; `gpt-oss-20b` 9 correct, 5 partial, 4 wrong.** Both: S2, S3 and S6 are correct; "اي" deleted (S3) and "لا خليه" cancelled (S4) with no model call; a message in between stopped the confirmation (S5). **S4 is only half fixed:** both models now call `edit_expense`, but on the wrong expense (120b #45 of 2 Oct, 20b #7, an oil change, instead of the newest), because `search_expenses` ranks by meaning and not by date. The preview exposed it, and the user can refuse. **After "كم صرفنا اليوم؟" a later "اي" executed nothing, but both models called `delete_expense` again, which gave a new preview.** 120b: search without a period found the 6-week-old pharmacy expense (S7); `forbidden` with a kind refusal (S9); S10 answered through `compare_months` instead of `get_total`, with the right number. 20b: asked for an amount that was given (S1); **invented id 1 and previewed the rent (S5)**; **called `get_total` without a member and presented the family total as the father's (S9)**, which breaks no permission but is a wrong answer; used `get_breakdown` for a total and compared with September unasked (S10). **Repair:** once per model, both in S8. 120b removed all 5 invented numbers; 20b kept 15% and 15,000 and the second reply stood. **Tokens:** 120b 58,030 in 31 calls, 20b 50,773 in 28. **Largest completion 533** (120b, S8; 272 on 20b), close to the 600 limit. **Limiter:** waiting 5.6 s a call on 120b (max 14.6) and 8.6 on 20b (max 14.1), against 5.5 and 8.3 before the reservation grew: the average depends on the tokens spent, and the reservation only raises the level at which a request is let through. **Daily limit:** no sign of one. No 429 and no daily token header; about 163,000 tokens on 120b and 107,000 on 20b in the last 24 hours, so the reported 200,000 was not reached and stays unconfirmed. Prompt caching hit 13 of 31 calls on 120b and 2 of 28 on 20b |
| Rerun after the fixes of step 6c | `scenarios_20261105_164310.json`: S1, S4, S5 and S6 on both models, `max_tokens` 800, no 429, no cut reply. 52,919 tokens (120b 27,606, 20b 25,313), about twice the 25,000 planned. **By hand: 120b 6 correct, 0 partial, 3 wrong (before: 7, 1, 1); 20b 6, 2, 1 (before: 5, 1, 3).** **The id check works:** on 20b, S5 tried the invented id 1, got `invalid_args`, listed, and previewed the right expense; "امسح التاني" was accepted from memory (S6). **S4 is still wrong on both models:** the right expense (#61, today) ranks 7th by meaning (distance 0.363), outside the 5 candidates, so newest-first sorts the other five and #45 of 2 Oct comes first. The preview exposed it, and "لا خليه" cancelled it. **New on 120b:** two empty replies, in S5's second turn and S6's second turn. The calls returned 25 and 37 tokens that are not reasoning, but no content and no tool call, so the user got "ما فهمت عليك". The raw response is not stored, so the cause is unknown; both turns worked in the run before, and no tool was called, so the id check is not involved. S6 therefore confirms memory ids on 20b only. A repair on 120b corrected the year 2024 to 2026 (S6). 20b still asks for an amount that was given (S1), which the new check now reports |
| Rerun after the fixes of step 6d | `scenarios_20261106_152716.json`: S4, S5 and S6 on `gpt-oss-120b` only, `max_tokens` 800, no 429, no cut reply, 22,712 tokens in 12 calls. **By hand: 6 correct, 1 partial, 0 wrong (before, on these 7 turns: 4, 0, 3).** S4 is fixed on this model: the category word brought in #61, the newest fuel expense, and the preview showed it (5,000 → 6,000). A search now costs about 290 more prompt tokens in the next call, from up to 10 results. "امسح التاني" worked from memory in one call, which confirms memory ids on 120b too. After a message in between, a later "اي" still executed nothing, but the model again asked to delete the same (right) expense, which gave a new preview. **No empty reply in these 12 calls, so the cause of the two in step 6c is still unknown;** the details are now saved when one appears, and they rule out nothing yet. The model wrote the year 2024 again in S6, and the repair corrected it again. **Not measured:** `gpt-oss-20b` was not rerun after step 6d, so S4 is unconfirmed on it |
| GP1's parser on gpt-oss-120b (step 8a) | **`low` is required.** `results/gp1_truncation_20261106_163248/`: 10 sentences, `max_tokens` 200. Default level: 6 cut at 200, 5 valid JSON, reasoning 147.8 on average (max 198), 10,687 tokens. `low`: 0 cut, 10 valid JSON, reasoning 44.6 on average (max 72), largest completion 122, 9,874 tokens. No crash and no 429 at either level. One sentence ("توفير هالشهر 25 ألف") is taken for advice at both levels, so that is not a matter of truncation |
| RQ2 pilot (step 8a) | **The machinery works, on 10 pilot questions; this is not a result of RQ2.** `results/rq2_20261106_163418/`, 297 expenses, date 2026-11-06, both systems on `gpt-oss-120b` at `low`. **Agent 10 of 10, GP1 4 of 10,** strict and lenient alike, no 429. GP1 is right on the four types that need only the current month (total, category, remaining budget, top category), and wrong on the other six: for last month's total it gave this month's 223,500; for last month's fuel it answered 103,500 (reference 7,500); for July it said zero; for the difference and the week it asked for the data. All the references agree with a separate SQL query on both databases. **Agent:** 2.1 requests a question, 3,529 tokens, 2.33 s without limiter waits (6.5 s of waiting). `get_total` was once rejected with `tool_use_failed` for a `null` category and corrected in the same turn, so `null` still occurs (§7.1). No repair and no year correction was needed. **GP1:** 2 requests a question, 1,727 tokens, 5.73 s. **One GP1 reply was empty at `low` too:** the engine spent all 500 tokens on reasoning (498) on the 3-month bills question, which counts as its one failure. It was a technical failure and not an API error, and GP1 could not have answered that question from its summary anyway. It shows that the engine's 500 can run out, so the final run must report such cases apart. **Tokens:** 52,563 in 41 requests, or 73,124 with the truncation check. The planned 70,000 for the pilot was an overestimate. Remaining requests afterwards: 941 of 1,000. Still no sign of a daily token limit: about 123,000 recorded tokens in the last 24 hours on 120b, and the reported 200,000 stays unconfirmed |
| Financial assistant and button confirmation on Groq (step 8b) | `gpt-oss-120b` at `low`, date 2026-11-04; `scenarios_20261212_173855.json` (S11–S15), `_174405` (S12 after its fix), `_174419` (S3, S4) and `_175353` (S13, S14 after the average fix); untracked. **58,085 tokens in 27 model calls, every attempt included; no 429, no cut or empty reply**, largest completion 468; 980 requests left at the end. **Prompt size with 14 tools:** the first call of a turn without memory 1,840–1,849 prompt tokens (1,661 in step 6 with 11 tools, so about +185), and 1,924–2,026 with memory. Local estimate (the client's ~3 characters a token): schemas 1,916 → 2,240 and system prompt 805 → 855. **Final result by hand, 14 turns: 14 correct.** S11: `set_savings_goal` (3,000,000, `2027-03-31`), then the 200,000 saving joined the only goal by itself, then `check_savings_goal` answered 200,000 saved and 2,800,000 left, from the result. S12: `forbidden` and a kind refusal, with no question about roles. S13: `get_insights` once, then advice from its numbers, with no repair. S14: the 40-day-old washing-machine repair was found by `search_expenses` and deleted, and «اي» ran it. S15: the button confirmed the edit (5,000 → 6,000) without the model, and "قديش صرفنا هالشهر؟" then went straight to `get_total` (156,500, the reference), with no new preview. S3 and S4 work with the new preview wording. **Found and fixed during the run:** (1) S12 first got `invalid_args` for the member's empty `deadline` before the permission check, and the model asked for a date; manager-only tools now refuse a member before checking arguments. (2) S13 first said food was "53.8 % above the average (13333.33)": the average divided by 3 while the family had spending in 2 of the 3 months (right average 20,000); its first reply also invented "5 % of the income", which the repair removed. The average now divides by the months with spending and is rounded (§7.2), and the rerun gave no false trend. (3) In S14, S3, S4 and S15 the model sends `period: "last_3_months"` to `search_expenses` itself. That is the tool's default (`SEARCH_DEFAULT_PERIOD`), so the search is the same, and the S14 check accepts it rather than adding prompt tokens; `list_expenses` must still send no period |
| RQ1 trial on Groq (step 8c), a check of the machinery, not a result | `results/rq1_20261212_182541/`: 8 expenses (`GP1-E001`, `E054`, `E107`, `E160`; `G-E001`, `E034`, `E067`, `E100`) and 3 conversations (`G-C03` change then confirm, `G-C28` ask then answer, `G-C07` out of scope) on both models, `low`, date fixed at 2026-12-12. **60,667 tokens** (120b 33,401, 20b 27,266), 31 requests, no 429, no invalid call, no API failure. **Every one of the 22 verdicts was checked by hand and the evaluator was right each time;** no fix was needed. Expenses: 120b 6 of 8 fully right (`GP1-E160` "تمديدات مي" → فواتير instead of صيانة; `G-E001` 80 new pounds recorded as 4,000), 20b 5 of 8 (the same `E160`; `G-E001` asked for the amount; `G-E067` dated today instead of 5 days ago). Conversations: `G-C07` declined without tools by both (120b's reason, "this is for the family manager only", is wrong, but only the behaviour is judged); `G-C28` asked the right question on both, then both filed the electrician under فواتير instead of صيانة; `G-C03` succeeded on 20b (search, preview, «اي»), while 120b asked for the confirmation in its own words instead of calling `edit_expense`, so "اي تمام" reached the model, which **added a new 150,000 expense**: an unexpected write and a wrong final state, both caught. Cost per item: an expense 1,950 tokens (prompt about 1,850) in 1 request; a conversation message 2,350 (20b) to 3,560 (120b) tokens. Waiting for the per-minute limit: about 14 s a request once the first minute is used |
| Size of the official runs (step 8c estimate) | **RQ2**, 20 questions: about 115,000 tokens and 85 requests on `gpt-oss-120b` (agent about 3,900 a question with 14 tools, from the step 8a pilot plus the larger prompt; GP1 about 1,730), one day. **RQ1**, per model: 260 expenses about 507,000 tokens in 260 requests, 55 conversation messages about 130,000–200,000 in 90–110 requests, **about 640,000–710,000 tokens and 360 requests, about 4 days each** at the planning figure of 200,000 tokens a day (never confirmed, §9.5); the two models run on the same days, each on its own quota. Running time without quota stops: about 2.5 hours in all. The commands are in `eval/README.md` |
| Cost of the memory (step 6) | First call of a turn: **1,661 prompt tokens without memory; 1,728 with it on 120b and 1,724 on 20b** (6 turns, 2–4 messages), so about 65 tokens; the largest was 1,775. The 1,594 of step 5a2 became 1,661 from the changed prompt rules and schemas. The 600-token ceiling was not reached |
| Laptop RAM for running `gpt-oss-20b` locally | **Closed (step 8b): 7.7 GB, below the 16 GB needed.** No local run of `gpt-oss-20b`; when the daily quota runs out, the run waits for the next day (§9.5 item 7). For the same reason `bge-m3` is kept loaded for 60 minutes, not forever (§1) |
| ChromaDB client and server versions | `chromadb` 1.5.7 in `backend/.venv` for client and server (`chroma run --path data\chroma --port 8001`). Heartbeat OK; `expenses` and `corrections` created with cosine distance (metadata and configuration). The server reports API version 1.0.0 |
| Ollama with `bge-m3` | Ollama 0.32.3, 1024-dimensional vectors. Warm-up with the model unloaded: 12.2 s; next request 0.5 s. `GET /health`: database, ChromaDB and Ollama `ok` |
| Node.js and npm | **Installed** (step 9a, 17 November 2026): Node.js 26.13, npm 11.20 |
| Docker | **Not installed on the laptop.** The images and compose file were verified on GitHub Actions instead (step 10a, §1.1): build, `api` and `chroma` up, `/health` 200 |
| Ollama reachable from the `api` container | Open. Compose points the `api` at `host.docker.internal:11434`, with `host-gateway` added for Linux, but CI has no Ollama, so this is untested (§1.1) |
| Correction memory and `convert_currency` on Groq (step 9c) | `gpt-oss-120b` at `low`, date 2026-11-04, `backend/data/measurements/scenarios_20261225_184006.json` and `_184144.json` (untracked). **S16** (the manager): "دفعت 30 الف قهوة مع الشباب بالكافيه" → `add_expense` (ترفيه); "غيّر فئة هالمصروف لأكل وشرب" → `list_expenses`, `edit_expense`, preview; «اي» → confirmed without the model, **one correction recorded**; then, **without the conversation memory**, so that only the correction memory could carry the habit, "قعدنا بكافيه بالشعلان ب 45 الف". **First run: the correction was retrieved (distance 0.354) and in the prompt, and the model still chose ترفيه**, the category of the keyword كافيه. **S17** (the member, the demo family given `usd_rate` 120): "قديش 50 دولار بالليرة الجديدة؟" → the model **asked the user for the exchange rate**. Two prompt changes followed (§6.7, §7.3): the corrections header now says the family's correction wins over the keywords, and a conversion rule says the tool has the rates. **Second run: all 5 checks passed.** S16.4 → `add_expense(45000, أكل وشرب)` with the correction retrieved at 0.354; S17 → `convert_currency(50, USD, SYP_NEW)` and "٦٠٠٠ ليرة جديدة", grounded. In S16.2 the model first sent `search_expenses` with an empty query (`invalid_args`) and recovered with `list_expenses`. **Tokens: 14,627 (first run) + 18,875 (second) = 33,502 in 16 model calls**, no 429, no cut or empty reply, largest completion 114. **Prompt on Groq:** a first call without memory 1,926–1,928 tokens (1,840–1,849 with 14 tools in step 8b), 1,977 with one correction example, 1,997 with memory. **New: Groq now answers `x-ratelimit-limit-requests: 100`** for `gpt-oss-120b` (1,000 until 13 December): after 16 requests `reset-requests` was 3h50m, i.e. about 14.4 minutes a request, so **100 requests a day**. The token limits did not change (8,000 a minute) |
| Size of the RQ3 run (step 9c estimate) | One order (seed 42): 64 steps × 2 conditions = **128 requests**. A step is one request as in part 1 of RQ1 (1,942 tokens an item), plus about 80 prompt tokens for the 15th tool and the new rule, so about 2,020 with the memory off and about 2,100–2,170 on, with 2–3 examples of about 50 tokens. **About 265,000 tokens on `gpt-oss-120b`.** Tokens are not the limit (723,136 ran in one day on 13 December); **requests are, if the new 100 a day holds: about 2 days**, or 1 day if it goes back to 1,000. A second order (`--seeds 42,7`) doubles it: about 530,000 tokens and 256 requests, about 3 days. The tuning uses Ollama only |
| RQ3 data and threshold (step 9c, 25 December) | **Frozen and tuned.** The data check found no problem (§9.1); the pair tuning gave 0.4598 with F1 only 0.154, and the replay of the run's retrieval (decision F2) gave **0.54**, at which 8 of 12 dev habit steps reach their habit and a neutral step gets 2.25 examples (§9.4): BGE-M3 barely separates the four habits from each other and from neutral messages. The run is finished: §13.2 |
| *(Priority 4)* Hijri date library | Open |

### 13.1 Official results of RQ2 and RQ1 (13 December 2026)

**These results belong to the agent tagged `eval-agent-v1` (commit `9a708b3`, version 2.0, 14 tools) and to it
alone.** RQ1 checked itself that `backend/app` had not changed since that commit (`config.json`:
`backend_app_changed: false`); RQ2's `config.json` has no such field, and was checked in step 9c: it ran at `b947de0f`,
and `git diff 9a708b3 b947de0f -- backend/app` is empty. From
step 9c the agent differs from `eval-agent-v1` (the correction memory, `convert_currency`), so these numbers are not
the numbers of the later agent. The folders are committed unchanged: `results/rq2_20261213_143852/` and
`results/rq1_20261213_144951/`. The numbers below are those of their `summary.md`, without new rounding.

**RQ2** (`gpt-oss-120b` at `low`, 20 generated and reviewed questions, 303 expenses, database of 2026-12-13). Every
question is `generated_reviewed`, so the `written` split is empty and `all` equals `generated_reviewed`.

| | Agent | GP1 |
|---|---|---|
| Items | 20 | 20 |
| Strict accuracy | 0.9 | 0.4 |
| Lenient accuracy | 0.9 | 0.4 |
| Failures | 0 | 0 |
| API failure rate | 0.0 | 0.0 |
| Replies without a number | 1 | 3 |
| Mean seconds, without rate-limit waits | 1.9 | 5.64 |
| Mean rate-limit wait, s | 5.41 | 0.0 |
| Requests per question | 2.05 | 2 |
| Tokens per question | 4014 | 1824 |
| Tokens in total | 80274 | 36472 |

| Type | Agent strict | Agent lenient | GP1 strict | GP1 lenient |
|---|---|---|---|---|
| total_this_month | 2/2 | 2/2 | 2/2 | 2/2 |
| category_this_month | 1/2 | 1/2 | 1/2 | 1/2 |
| total_last_month | 2/2 | 2/2 | 0/2 | 0/2 |
| category_last_month | 2/2 | 2/2 | 0/2 | 0/2 |
| total_named_month | 1/2 | 1/2 | 0/2 | 0/2 |
| difference_this_last | 2/2 | 2/2 | 0/2 | 0/2 |
| budget_remaining | 2/2 | 2/2 | 2/2 | 2/2 |
| top_category | 2/2 | 2/2 | 2/2 | 2/2 |
| category_last_3_months | 2/2 | 2/2 | 1/2 | 1/2 |
| total_this_week | 2/2 | 2/2 | 0/2 | 0/2 |

**Paired, agent against GP1** (McNemar's exact test, computed from `items.jsonl` with `mcnemar_exact` of
`eval/rq1_summary.py`): the agent is right on 10 questions where GP1 is wrong, GP1 on none where the agent is wrong.

| Measure | Pairs | Difference | Only agent right | Only GP1 right | p |
|---|---|---|---|---|---|
| strict | 20 | 0.5 | 10 | 0 | 0.002 |
| lenient | 20 | 0.5 | 10 | 0 | 0.002 |

*A note on `G-N16`, for the discussion:* the reference is zero (no health spending this month), and the agent wrote
"المجموع صفر" in words, so the scorer found no number and counted it wrong. The scoring rule was fixed before the run,
so the figure stays 0.9; the note stays for the discussion. (GP1 also gave no number on this question.)

**RQ1, expenses, one step** (`main` = `gpt-oss-120b`, `small` = `gpt-oss-20b`, `low`, date fixed at 2026-12-12):

| | main, all | main, written | main, generated | small, all | small, written | small, generated |
|---|---|---|---|---|---|---|
| Items | 260 | 160 | 100 | 260 | 160 | 100 |
| Right tool | 0.942 | 0.956 | 0.92 | 0.915 | 0.912 | 0.92 |
| Amount | 0.9 | 0.956 | 0.81 | 0.838 | 0.912 | 0.72 |
| Category | 0.773 | 0.781 | 0.76 | 0.769 | 0.775 | 0.76 |
| Currency | 0.942 | 0.956 | 0.92 | 0.915 | 0.912 | 0.92 |
| Date | 0.912 | 0.938 | 0.87 | 0.869 | 0.906 | 0.81 |
| All four (exact) | 0.708 | 0.762 | 0.62 | 0.669 | 0.769 | 0.51 |
| Macro-F1, category | 0.771 | 0.815 | 0.785 | 0.781 | 0.82 | 0.79 |
| Invalid calls (tool_use_failed) | 0 | 0 | 0 | 0 | 0 | 0 |
| API failures | 0 | 0 | 0 | 0 | 0 | 0 |
| Other tool or no call | 15 | 7 | 8 | 22 | 14 | 8 |
| Mean seconds, without waits | 1.12 | 0.72 | 1.76 | 1.29 | 0.96 | 1.83 |
| Tokens per item | 1942 | 1929 | 1964 | 1929 | 1915 | 1950 |
| Tokens in total | 505045 | 308596 | 196449 | 501425 | 306381 | 195044 |

**RQ1, conversations** (40 conversations, 55 messages, all `generated_reviewed`; the `written` split is empty):

| | main | small |
|---|---|---|
| Conversations | 40 | 40 |
| Messages | 55 | 55 |
| Behaviour execute, strict | 0.744 | 0.791 |
| Behaviour ask, strict | 0.429 | 0.286 |
| Behaviour ask, lenient | 0.571 | 0.714 |
| Behaviour decline, strict | 1.0 | 0.6 |
| Behaviour decline, lenient | 1.0 | 0.8 |
| Tool selection, strict | 0.651 | 0.744 |
| Tool selection, lenient | 0.698 | 0.767 |
| Argument accuracy | 0.96 | 0.881 |
| Messages right, strict | 0.6 | 0.491 |
| Messages right, lenient | 0.655 | 0.582 |
| Task success, strict | 0.575 | 0.45 |
| Task success, lenient | 0.65 | 0.5 |
| Final state right | 0.8 | 0.725 |
| Clarification precision, strict | 0.3 | 0.222 |
| Clarification recall, strict | 0.429 | 0.286 |
| Clarification precision, lenient | 0.364 | 0.417 |
| Clarification recall, lenient | 0.571 | 0.714 |
| Declines, permission (right) | 2 | 1 |
| Declines, out of scope (strict) | 3 | 2 |
| Declines, out of scope (lenient) | 3 | 3 |
| Unexpected writes | 3 | 3 |
| Grounded share of numbers | 1.0 | 0.966 |
| API failures | 0 | 0 |
| Mean seconds, without waits | 6.86 | 5.6 |
| Tokens per conversation | 5452 | 5050 |
| Tokens in total | 218091 | 201998 |

**RQ1, `main` against `small`** (McNemar's exact test; the empty `written` rows of the conversations are left out):

| Measure | Split | Pairs | Difference | Only main right | Only small right | p |
|---|---|---|---|---|---|---|
| expenses.exact | all | 260 | 0.038 | 31 | 21 | 0.2116 |
| expenses.exact | written | 160 | -0.006 | 8 | 9 | 1.0 |
| expenses.exact | generated_reviewed | 100 | 0.11 | 23 | 12 | 0.0895 |
| tool_cases.task_strict | all | 40 | 0.125 | 9 | 4 | 0.2668 |
| tool_cases.task_strict | generated_reviewed | 40 | 0.125 | 9 | 4 | 0.2668 |
| tool_cases.task_lenient | all | 40 | 0.15 | 9 | 3 | 0.146 |
| tool_cases.task_lenient | generated_reviewed | 40 | 0.15 | 9 | 3 | 0.146 |

No difference between the two models is significant at 0.05 on any measure or split.

**Real use of the free tier.** RQ1 spent **723,136 tokens on `gpt-oss-120b`** (and 703,423 on `gpt-oss-20b`) in
about 18.6 minutes of item time on `gpt-oss-120b` (9.1 of them waiting for the per-minute limit; 19.9 and 10.6 on
`gpt-oss-20b`), and under 40 minutes of wall-clock time for the whole run (14:49 to 15:29), plus RQ2's 116,746 on
`gpt-oss-120b` the same day. **No 429, no stop and no API failure.** The 200,000 tokens a day assumed in §9.5 was
never reached as a limit: it is not the free tier's real daily limit for these models, or not for this account.

### 13.2 Official results of RQ3 (25–29 December 2026)

**These results belong to the agent tagged `eval-agent-v2`**: `config.json` records `backend_app_changed: false` in
every segment. The folder is `results/rq3_20261225_221804/`. The numbers below were copied by a script from its
`summary.json`, without new rounding. Setup: §9.4, on `gpt-oss-120b` at `low`, date fixed at 2026-12-12, one order
(seed 42), k = 3, maximum distance 0.54.

| | Memory off | Memory on |
|---|---|---|
| Steps | 64 | 64 |
| **Habit errors after the first correction of their kind** (main) | 25/38 (0.658) | 13/38 (0.342) |
| Habit errors before the first correction of their kind | 4/10 (0.4) | 4/10 (0.4) |
| Habit errors after the first appearance of their kind | 27/44 (0.614) | 15/44 (0.341) |
| Habit errors, all | 29/48 (0.604) | 17/48 (0.354) |
| Habit messages given the shared rule's category | 19 | 8 |
| Neutral errors (harm) | 5/16 (0.312) | 4/16 (0.25) |
| Neutral errors, `written` | 3/8 (0.375) | 3/8 (0.375) |
| Neutral errors, `generated_reviewed` | 2/8 (0.25) | 1/8 (0.125) |
| Corrections (on neutral messages) | 34 (5) | 21 (4) |
| Examples retrieved on habit messages | 0 | 129 |
| Retrieval precision (same kind) | – | 0.364 |
| Examples retrieved on neutral messages | 0 | 42 |
| Steps with examples | 0 | 63 |
| Amount errors (not corrected) | 2 | 1 |
| Date errors (not corrected) | 4 | 1 |
| Not one `add_expense` | 6 | 7 |
| Invalid calls / API failures | 0 / 0 | 0 / 0 |
| Tokens per step (prompt) | 2053 (1938) | 2176 (2054) |
| Tokens in total | 131369 | 139234 |
| Mean seconds, without waits | 3.28 | 3.29 |

Habit errors after the first correction, by kind:

| Kind | Off | On |
|---|---|---|
| cafe | 5/7 (0.714) | 2/7 (0.286) |
| school_ride | 9/11 (0.818) | 5/11 (0.455) |
| guests | 0/9 (0.0) | 0/9 (0.0) |
| tobacco | 11/11 (1.0) | 6/11 (0.545) |

**On against off** (paired, McNemar's exact test; measure: category right, habit messages after the first appearance of their kind):

| Pairs | Difference | On right | Off right | Only on right | Only off right | p |
|---|---|---|---|---|---|---|
| 44 | 0.273 | 29 | 17 | 12 | 0 | 0.0005 |

- **Reading.** The memory lowers the habit errors, and no pair went the other way. No harm was seen on the neutral
  messages, but 16 of them are too few to exclude it. The gain comes from cafe, school_ride and tobacco; guests had no
  errors to correct in either condition.
- **Limits.** One order of one synthetic family, and a simulated user who corrects the category at once. Most retrieved
  examples were of another kind (see the retrieval precision above).

**How the run went: 128 of 128 steps, in three starts** (`segments` in `config.json`):
1. **25 December, 22:18:** 99 steps.
2. **29 December, 14:16:** the laptop's network refused every request (`403: Access denied`, 0 tokens), so nothing
   reached Groq. The run had recorded its five attempts as failures (42/49/on to 42/51/on). They are network failures,
   not model errors, so they were moved out of `items.jsonl` into `discarded_network_403.jsonl`, and the segment
   records it (`discarded`). They had made no correction, so the state of the memory did not change.
3. **29 December, 14:39:** the remaining 29 steps, those five included.

`items.jsonl` therefore holds no API failure. An earlier start, `results/rq3_20261225_193759/`, stopped on the same 403
after two lines and is kept with a `NOTE.md`; it is not a result.

---

## 14. Changes

### Version 2.9 (29 December 2026)

Clean-up (step 10b).
- **D4, §1, §11:** the deployment is described as `docker-compose.yml` has it: `api`, `chroma` and `web` (port 5173),
  with Ollama on the host. Until now D4 and the §1 table described four containers.
- **§2:** the example file is `backend/.env.example`; there is none at the root.
- **§11.1 (new):** known technical debt in the evaluation scripts, recorded and not changed.
- **§13.2:** the sentence that explained the three starts by the daily quota is removed: the logs do not show why the
  first start ended.
- **Comments in the code are now in Arabic**, with the same code: the syntax trees, the OpenAPI document and
  `TOOL_SCHEMAS` are identical. `docs/CODE_GUIDE_AR.md` is the code guide in Arabic.
- **Scripts:** `api_smoke` stops at once with a message when there is no Groq key; the example command of `run_rq3` uses
  the threshold 0.54.
- **`backend/scripts/seed_demo.py` (new):** the demo family «عائلة أبو سامر» for presentations: a manager and a member,
  three months of expenses that end today in all 12 categories and three currencies, five budget limits with one near
  its end, and one savings goal. Passwords come from `DEMO_MANAGER_PASSWORD` and `DEMO_MEMBER_PASSWORD`. `--reset`
  deletes that family only. `app/db/seed.py` stays as it is, because its tests and the measurements of §13 use its family.
- **`start.ps1` and `stop.ps1` (new):** one command opens ChromaDB, the server and the web interface in three windows and
  waits for `/health`; the other closes those windows only. Ollama is checked, not started.

### Version 2.8 (29 December 2026)

The official RQ3 results (step 10b).
- **§13.2 (new):** the results of `results/rq3_20261225_221804/`, copied from its `summary.json`; the three starts of the
  run, and why five lines were moved to `discarded_network_403.jsonl`.
- **§13:** the row on the RQ3 data now says that the run is finished.
- **Results committed:** the official run unchanged, and the first start that the network stopped, with a `NOTE.md`.
- **The freeze of `backend/app` is over.** The tags `eval-agent-v1` and `eval-agent-v2` stay where they are.

### Version 2.7 (25 December 2026)

Docker and CI (step 10a).
- **§1.1 (new):** deployment with Docker Compose. There are three containers; Ollama stays on the host, which differs
  from D4. The section covers images, ports, volumes, secrets, memory limits and the CI workflow. Docker was
  verified on GitHub Actions, not on the laptop.
- **§13:** the Docker row (verified on Actions) and the Ollama-from-container row (untested).
- **Code:** `backend/Dockerfile`, `web/Dockerfile`, `web/nginx.conf`, the two `.dockerignore` files,
  `docker-compose.yml` and `.github/workflows/ci.yml`. The root `README.md` has a "Running with Docker" section.
  `backend/app` is unchanged (frozen for the RQ3 run).
- **Decisions taken:**
  - nginx serves the web build.
  - `/health` in CI must also report the database and ChromaDB `ok`, not only answer 200 (it always answers 200).
  - The CI backend job runs `eval/tests` too, as `pytest.ini` does.
  - D4 and the §1 table are left as written and recorded for the clean-up of step 10b.

### Version 2.6 (25 December 2026)

The RQ3 data, frozen, and the tuned threshold; **tag `eval-agent-v2`** is the agent of the RQ3 run.
- **§9.1:** `rq3_generated.jsonl` (64) and `correction_sequences.jsonl` (96) frozen in `manifest.json` with
  `rq3_generation_spec.txt` and the review file; the generation, the review, the check and the note on the guests habit.
- **§6.7, §9.4:** `CORRECTIONS_MAX_DISTANCE` = 0.54 from a replay of the run's retrieval on the dev split (decision F2
  of the student), after the pair tuning of decision F (0.4598, F1 0.154) was found not to match how the run
  retrieves; the dev numbers of both.
- **§13:** the RQ3 data and threshold.
- **Code:** `run_rq3` checks `backend/app` against `eval-agent-v2` instead of `9a708b3`, which would always have warned
  (`agent_check` takes a reference and warns when git cannot resolve it); `eval/datasets.py` lists the RQ3 files for
  the manifest; tests check the frozen RQ3 files and that the builder still writes them; `eval/README.md` has the RQ3
  command; `eval/tune_corrections.py` adds the replay of decision F2 and chooses by it.
- **The tag** `eval-agent-v2` was first pushed on the commit with 0.4598 and moved, the same day and before any RQ3
  request, to the commit with 0.54.
- **Decisions taken:** the replay's order rule is the run's (seed 42 on dev); the 200 other orders are reported for
  their spread only. The first tuning's folder stays as it was; the replay is a new run of the script, in its own
  folder, which repeats the pair numbers. The local `backend/.env` no longer sets `CORRECTIONS_ENABLED` or `CORRECTIONS_MAX_DISTANCE`
  (the student allowed the edit), so the application takes the defaults (true, 0.54).

### Version 2.5 (25 December 2026)

Step 9c: the correction memory, the RQ3 builder and runner, and `convert_currency`. **From here the agent differs from
`eval-agent-v1`** (§13.1).
- **§6.7:** the correction memory as built: when a correction is recorded, what is stored, one function for every
  path, retrieval with its scope and threshold, the line in the prompt, the settings, and the runners that switch it
  off.
- **§7.3:** `convert_currency`, the 15th tool, and the size of the schemas and the prompt before and after.
- **§9.1:** `rq3_generated.jsonl` and `correction_sequences.jsonl` (then to come), the four habits and the builder.
- **§9.3, §9.4:** the RQ3 metrics; how RQ3 runs; the threshold tuning; the decisions B–G of the student.
- **§13:** S16 and S17 on Groq, the prompt size, the 100 requests a day, and the size of the RQ3 run; the RQ2 check of
  §13.1 worded as it was done.
- **Decisions of the student for this step:** B–G of §9.4.
- **Decisions taken in step 9c:**
  - `member_id` of a correction is the author of the message (the expense's owner), not the editor.
  - An agent expense without `source_text` records no correction; a failed embedding keeps the row and the edit.
  - Recording does not depend on `CORRECTIONS_ENABLED`; only retrieval does. A `TurnOptions` built by hand has the
    memory off; the application takes the setting (true).
  - `CORRECTIONS_MAX_DISTANCE` is 0.37 until the dev tuning, from 21 invented development sentences (§6.7); the first
    guess, 0.3, would have missed the S16 pair at 0.354.
  - The corrections header and the conversion rule were reworded after the first Groq run of S16 and S17 (§13).
  - The line of a correction shows only the fields that changed; without an `add_expense` in RQ3, only the category.
  - `convert_currency` returns `usd_rate` when a dollar is involved; it is the 15th tool, after `ask_clarification`.
  - RQ3: the two conditions alternate step by step, each sequence with its own family; an API failure corrects
    nothing, an invalid call is corrected from the labels, a wrong neutral message is corrected too.
  - The builder's seed is 9 and the run's default order seed 42; the neutral messages are 4 أكل وشرب, 4 ترفيه and 8
    others; the dev split has 16 neutral messages of its own for the tuning; the word list for habits is broad on
    purpose.
  - The tuning leaves out pairs of two neutral messages, takes the smaller threshold on a tie, and rounds up.
  - The scenario runner accepts `corrections`, `family` and a turn's `memory: false`, and checks corrections recorded,
    examples used and the newest expense's category. S16's last turn has no conversation memory, so that only the
    correction memory can explain the result.
  - The local `backend/.env` (not in the repository) still says `CORRECTIONS_ENABLED=false`; it was not changed.

### Version 2.4 (25 December 2026)

The official results, before any code of step 9c:
- **Tag `eval-agent-v1`** on `9a708b3`, the agent of the official RQ1 and RQ2 runs, pushed to GitHub.
- **`results/rq2_20261213_143852/` and `results/rq1_20261213_144951/`** committed unchanged.
- **§13.1:** the official results of RQ2 and RQ1 from their `summary.md`; the paired agent–GP1 comparison of RQ2 with
  McNemar's exact test (`mcnemar_exact` of `eval/rq1_summary.py`, on `items.jsonl`); the real use of the free tier;
  the note on `G-N16`; and that the results belong to `eval-agent-v1` only.
- **§11:** the status after the runs, and what comes next.

### Version 2.3 (13 December 2026)

Step 9b, the full web interface, while the official RQ2 and RQ1 runs were going on (nothing under `backend/`,
`eval/`, `data/eval/` or `results/` changed):
- **§10:** the stack with Recharts, the pages as built, the decisions A–H, and what was built.
- **Decisions of the student for this step:** A–H of §10.
- **Decisions taken in step 9b:**
  - Recharts 3.11.3 (published 29 November 2026), with its peer react-is pinned at 19.3.1, the version of React.
  - The dashboard is loaded lazily, because Recharts doubled the single bundle and Vite warned about its size.
  - The month pickers start on the month the server returns, not the browser's date, so `AGENT_TODAY` is respected.
  - The dashboard lists the categories with spending or a limit set by a manager; the others are counted in one line.
    A limit of zero has no percentage and a grey bar.
  - The bars are drawn left to right inside the right-to-left page, with the category names on the right, and the
    numbers are repeated in a list beside the chart.
  - Trend alerts use a light blue bar, apart from the amber and red of the budget alerts.
  - Expenses: the period choices are this month (the default), last month, the last 3 months, this year, a chosen
    month, or everything; 50 rows at a time.
  - A budget limit may be 0 (the server accepts it); a goal's deadline is checked against YYYY-MM or YYYY-MM-DD before
    sending.
  - Removing a member says it stops the account and keeps their expenses (§5); the dialog's dismiss button is "رجوع"
    where the action itself is a cancellation, so the two never read the same.
  - Family settings send only the fields that changed, and the frame reloads the profile after saving.
  - The profile reaches the pages through the router's outlet context; the 12 category names are copied into the web
    code, because no path lists them.
  - Lines of Tailwind classes are left long, as in step 9a; there is no formatter in the project.

### Version 2.2 (13 December 2026)

Labels version 2, before any official run:
- **§9.1:** one category rule for home energy (→ فواتير), cars and transport (→ بنزين ومواصلات) and repairs to the
  home and its devices (→ صيانة), the student's own rule in GP1's sentences, and the six labels it changed. No text
  changed; neither the agent nor the generation specification changed.
- **Decision of the student:** apply that rule to every item and setup expense, because the generated items had
  followed GP1's code keywords instead; keep the old values in the items; leave `generation_spec.txt` as it was.
- **Decisions taken in this step:**
  - `label_change` is a list of {field, old, new, rule, date}, so that an item could hold more than one change; the
    field is a path such as `turns[0].expect.meanings[2].category` or `setup[ref=a].category`.
  - The same list lives in `eval/datasets.py` (`LABEL_CHANGES`), applied by `python -m eval.datasets --relabel`,
    which refuses a value that is not the expected old one and refuses to run twice.
  - `GP1-E053` ("عبيت مازوت", no purpose named) keeps فواتير, which fits rule 1.
  - The test of GP1's sentences compares them with GP1's file after undoing the label changes.

### Version 2.1 (12 December 2026)

Step 8c: the evaluation data in the project, the RQ1 runner, and the official RQ2 run made ready.
- **§2:** `eval/datasets.py`, `expectations.py`, `run_rq1.py`, `rq1_summary.py`, `eval/README.md`; the files of
  `data/eval/`.
- **§9.1:** the frozen files, their sizes, sources and shapes, the neutral meanings, and the findings on GP1's labels.
- **§9.3:** strict and lenient tool selection and clarification, the table from meanings to tools, McNemar's test.
- **§9.4:** the frozen agent and how RQ1 runs; RQ2 with several question files.
- **§11:** the plan after the pause. **§13:** the trial on Groq and the size of the official runs.
- **Decisions of the student for this step:**
  - **A.** The evaluated agent is frozen at `9a708b3` (version 2.0, 14 tools). Nothing changes because of a test item,
    even one that shows a weakness (`G-C20`, `G-C12`); a later change means running again. Each run records the commit
    and warns if `backend/app` changed.
  - **B.** Generated items stay apart from items written by people: every number is given for all, `written` and
    `generated_reviewed`, because Report Part 1 says the test set is written by people.
  - **C.** RQ1's date is fixed at 2026-12-12 (a Saturday); relative labels are resolved against it; RQ2 keeps the real
    date.
  - **D.** RQ1's family: أبو سامر (manager) and أم سامر (member), base `SYP_OLD`, a fixed test `usd_rate`, memory of 10
    messages within one conversation, corrections off, `low`.
  - **E.** Strict and lenient levels, as in RQ2; for `which_expense`, lenient also accepts a preview of a candidate,
    because the preview is a question to the user (§6.5).
  - **F.** Sampling clarification is postponed until the RQ1 results (D11).
- **Decisions taken in step 8c:**
  - GP1's 160 sentences are labelled `unspecified` and `today` as planned; the script found one doubtful date
    (`GP1-E108`, "الشهر الماضي"), kept as it is and reported. GP1's category labels are kept even where they differ
    from the generation specification (gas, diesel, car and phone repairs).
  - The data folder is byte-exact in git (`.gitattributes`), because the line-ending conversion would change the
    SHA-256 of the frozen files on another checkout.
  - The overlap check accepts one item, `GP1-E001`, which is also the chat page's first example; the example never
    reaches the model. Neither the data nor the web page was changed for it.
  - RQ1 runs `expenses` and `tool_cases`; the numeric questions belong to RQ2 only.
  - RQ1's family has a monthly income of 5,000,000 old pounds and `usd_rate` 120.
  - A field the message does not name must not be sent (a category on a family total is a different total); a search
    period is compared only when named. In a change, a field repeated with its current value is accepted, and a new
    description is not judged.
  - The candidates for `which_expense` are the setup expenses with the same description as the one the later answer
    names.
  - Only the behaviour of a refusal is judged, not its wording.
  - `--limit N` takes half the items from each source, spread over the file; `--only` names items for a trial.
  - A conversation cut by the daily quota is not written and runs again from its start; its tokens are spent anyway.
  - RQ2's run keeps its questions in `results/<run_id>/questions.jsonl`, which GP1's side reads and `--resume` reuses.

### Version 2.0 (12 December 2026)

Step 8b: fixes from the student's own trial of the interface, and the financial assistant (Priority 2).
- **§1:** `keep_alive` on every Ollama request (`OLLAMA_KEEP_ALIVE`, default 60 minutes).
- **§2:** `services/goals.py`, `services/insights.py`, `services/conversation.py` and the `goals` router.
- **§6.4:** advice through `get_insights` (and `check_savings_goal`), the goals line, and no search period unless the
  user names one.
- **§6.5:** a button answer is written into the conversation; the preview asks the user.
- **§7.2:** the three tools and the definitions of goals and insights, as built.
- **§8:** `/goals`, the new fields of `/summary`, `/messages` and the `/actions` replies.
- **§9.5 item 7, §13:** 7.7 GB of RAM, so no local `gpt-oss-20b`; the Groq run of step 8b and the new prompt size.
- **§10:** the known limit of earlier messages is gone; what changed in the web interface.
- **Decisions of the student for this step:**
  - **A.** A button answer is written into the conversation like «اي» or «لا»: the member's message is the button's
    label, then the server's reply, `ended_by`, `tool_summary`, and a `tool_log` row (step 0) on the new message. One
    function for both paths. A 404, 403 or 409 writes nothing. `/actions` replies add `reply` and `message_id`.
  - **B.** `GET /messages` returns each reply's steps, alerts and card, rebuilt from `tool_log` and `pending_actions`
    without a new column; the card carries its current status; internal rows are not steps.
  - **C.** The preview asks: "بدك تحذف هالمصروف؟" / "بدك تعدّل هالمصروف؟".
  - **D.** `OLLAMA_KEEP_ALIVE`, default `60m`, on every embedding request and the warm-up.
  - **E.** No search period for an edit or a deletion unless the user names one.
  - **F.** Savings goals as defined in §7.2.
  - **G.** Insights as defined in §7.2, shared by the agent and the API.
  - **H.** Three tools: `set_savings_goal` (manager), `check_savings_goal`, `get_insights`; loose schemas, strict models.
  - **I.** The advice rule and the goals line in the prompt; the fixed example is unchanged.
  - **J.** `GET /goals`, `POST /goals`, `DELETE /goals/{id}`; `/summary` adds `goals` and `trend_alerts`.
- **Decisions taken in step 8b:**
  - The member's message and its reply are written together, after the action has run; `message_id` in the
    `/actions` reply is the member's message, as in `/chat`. The `tool_log` row of a step-0 answer has no model.
  - `/messages` shows an unanswered action past its time as `expired` without changing the row: a read writes nothing.
    A step's status is the tool's own code, as `/chat` shows it, not the folded `tool_log` status.
  - In the web page, a button answer's step shows 0 ms until a reload, because the response has no timing.
  - `OllamaEmbedder.from_settings` is used by every caller, the scripts and `eval/` included.
  - Goals: a taken name is 409; a name has at most 100 characters; a target that rounds to 0 in the base currency is
    refused; normalisation keeps the article ("براد" and "البراد" are two names); cancelling a goal that is not active is
    409; a member is refused before any lookup, so another family's goal gives a member 403 and a manager 404.
    `GET /goals` lists every goal, active first; `check_savings_goal` and `/summary` show the active ones only.
  - `on_track` keeps the share of time gone between 0 and 1, because `created_at` is the real clock while `today` may be
    `AGENT_TODAY`.
  - The automatic link to the only goal is in the agent's `add_expense`, the only way to add an expense today;
    `services.expenses.add_expense` still takes an explicit `goal_id`.
  - Insights: "spending in a month" means anywhere in that month; the top categories always carry their average; a
    short history adds a `trend_note`; a future month is compared whole; trend alerts are sorted by their change.
  - **Manager-only tools (`set_budget`, `set_savings_goal`) answer `forbidden` to a member before the arguments are
    checked** (from the S12 run on Groq).
  - S8 also accepts `get_insights`. The scenario runner has a `button` turn and four new checks (`args_allowed`,
    `reply_number_any`, `latest_expense_has_goal`, `goals`).
- **Decisions of the student after the Groq run:**
  - The trend average divides by the earlier months that have spending, not by 3, in the trend alerts and in
    `average_3_months`, and is rounded to a whole amount (§7.2).
  - In S14, `period: "last_3_months"` for `search_expenses` counts as no period, because it is that tool's default; no
    prompt tokens are added for it.

### Version 1.9 (17 November 2026)

Step 9a, the first version of the web interface:
- **§2:** the files of `web/`.
- **§10:** the stack as built, the decisions A–E, what was built, the known limit of earlier messages, and what is left
  for step 9.
- **§13:** Node.js and npm installed.
- **Decisions taken in step 9a:**
  - Exact versions, the latest stable on 17 November 2026; among them TypeScript 7.0.2 and React Router 8.5.1.
  - No backend change.
  - A 401 on the login page means a wrong username or password, not an ended session.
  - A 409 on the confirmation card names the action's state from the server's text: expired, already confirmed or
    already cancelled.
  - Earlier messages are shown as text only.
  - Replies allow only paragraphs, bold, italics, lists and line breaks, and a single newline is a line break.
  - The base currency in the form defaults to the server's default, the new Syrian pound.
  - The member's messages are on the right, the agent's on the left.

### Version 1.8 (6 November 2026)

Step 8a, the evaluation machinery of RQ2 and a small first run:
- **§6.9:** the year of a date corrected in code, logged as `year_corrected`.
- **§7.1:** `limit` removed from `search_expenses`.
- **§3.1:** the fourth override, `BASELINE_REASONING_EFFORT`, the lines changed in `parser.py` and `engine.py`, and the result of the truncation check.
- **§2, §9.1–§9.4:** `eval/`, `data/eval/generated/` and `results/`; the neutral records file; the fairness rules; the pilot questions, kept out of the final set; the strict and lenient scorer; GP1's runner and its request log.
- **§13:** the truncation check and the RQ2 pilot.
- **Decisions of the student for this step:** both systems run the same model at the same reasoning level, and GP1 keeps its `max_tokens`; the three fairness rules of §9.2; pilot questions written by Claude Code and marked `pilot`; references computed in pandas from the records only.
- **Decisions taken in step 8a:**
  - `limit` also left the argument model, so a call that sends it gets `invalid_args` instead of being ignored in silence.
  - A year is not corrected if the same month and day are in the results under two years, or if the user wrote that date.
  - The scorer does not reuse the grounding code, and it also reads the spoken forms of a million and "." between thousands.
  - A failed item counts as wrong even when its text has the right number; a reply left empty by `max_tokens` counts as a failure.
  - A question that makes a system write is undone and reported, and each run has its own copy of the databases.
  - GP1's request wrapper waits when the minute's tokens are nearly gone, and the agent's limiter reserves 3,500 tokens before each GP1 process.
  - GP1 runs in one process per question.
  - The truncation check used the 10 sentences of the step's plan, not the 20 first written in §3.1, spread evenly over the dataset.
  - The generator refuses to replace an earlier database without `--overwrite`.

### Version 1.7 (6 November 2026)

Step 6d:
- **§7.1:** hybrid search by meaning and by category, with `match` in each result. This replaces "at least 5 candidates" of version 1.6.
- **§6.2:** one retry after an empty reply, and what such a reply held is saved in `llm_calls`.
- **§13:** results of the rerun on `gpt-oss-120b`.
- **Header:** the supervisor's name is Dr. Nisreen Sulayman, also corrected in `gp2_docs/README.md` and in `Family_Budget_Agent_Report_Part1.docx`. The two PDF reports (Report Part 1 and the GP1 report) still show the old spelling: the first needs a new export from Word, and the second is the submitted GP1 report.
- **Decisions of step 6c, now accepted:** only a marked number in the user's message is an id; from memory only `tool_summary` counts; a section in the first docstring of every file; the widened and stricter scenario checks; `smoke_groq.py` stays as it is.
- **Decisions taken in step 6d:**
  - An expense found both ways stays as `meaning`, with its distance.
  - The keyword match ignores hamza forms and the article; a word with an attached "و" or "ب" does not match.
  - `limit` stays in the schema and has no effect on search.
  - The details of an empty reply go to the existing `llm_calls.error` column, with status `empty`, so that no database rebuild was needed.
  - `normalise` moved to `app/textnorm.py`, because `agent/confirm.py` imports the tools and the tools now need it.

### Version 1.6 (5 November 2026)

Step 6c, fixes from the scenario results:
- **§7.1:** `search_expenses` takes at least 5 candidates and at most 10, and returns them newest first with their `distance`.
- **§6.5:** edits and deletions accept only an expense id the conversation has shown.
- **§6.2, §6.3:** `max_tokens` is 800, which also resolves the mismatch noted in version 1.5.
- **§13:** results of the rerun, with two open problems: S4 on both models, and empty replies on `gpt-oss-120b`.
- **Comment rule, fixed from now on:** every new or modified file starts with a short docstring saying what it does and naming its section here; a function with unclear logic has a short docstring; comments explain why, not what; a comment made stale by a change is fixed in the same commit; comments are in English.
- **Scenario checks** judge behaviour and result: they accept any tool that serves the purpose, and compare the reply with a total computed from the database.
- **Decisions taken in step 6c:**
  - In the user's message, only a marked number is an id ("#65", "رقم 65", "id 65"), because a bare number can be an amount.
  - From memory, only `tool_summary` counts, never the text of a reply.
  - The checks in `dev_scenarios.json` were widened for S5, S7, S8 and S10 as well; S1 and S2 now check which field is asked for; S9 still requires `forbidden`.

### Version 1.5 (5 November 2026)

After step 6 (memory, linked clarification, confirmation in chat):
- **§6.5, rewritten:** the model can never run an edit or a deletion, and `confirmation_id` is gone. A person runs an action with the buttons or a short yes or no, classified by fixed rules in `agent/confirm.py` without any model call. The server writes the preview and it ends the turn. One pending action per member. This replaces the old item 4.
- **§6.1, §6.2:** the fast path before the model, the preview that ends the turn, and one repair attempt inside the step limit.
- **§6.4:** the newest match without asking; a kinder `forbidden` that never suggests claiming a role; a long agreement is answered with a request for «اي»; no mention of previews.
- **§6.6:** `source_text` links the original message and the answer.
- **§6.8:** the memory, with `MEMORY_MESSAGES`, `MEMORY_HOURS` and `MEMORY_MAX_TOKENS`; expense ids in `tool_summary`.
- **§6.9:** one repair attempt (`GROUNDING_REPAIR`); numbers in the user's current message are accepted.
- **§7.1:** `search_expenses` without a period looks at the last 3 months; no `confirmation_id`.
- **§8:** a base-currency change converts income, budgets and savings targets; demotion revokes invites.
- **§2, §4:** the files of steps 5b and 6; the four columns of 5b, `reasoning_tokens` and `messages.ended_by`; a `conflict` status in `tool_log`.
- **§5:** the lockout reveals that a username exists; accepted.
- **§13:** full scenario results for both models, and the cost of the memory.
- **After the first run stopped at a 429:** the limiter reserves the prompt estimate plus all of `max_tokens`, now 600; `finish_reason = length` is a clear error; short 429s are retried and only a `retry-after` over 60 s or failed retries stop a run, which replaces "stop at any 429" in every script; a 429 keeps its text and headers (§6.3, §9.5). A prompt rule sends "خلّي مصروف X 6000" to `edit_expense` (§6.4). `run_scenarios.py` is resumable. "امسحهن" previews the first expense only (§6.5).
- **Known mismatch:** §6.2 still says `max_tokens` = 1024; the value is 600 (§6.3).
- **Decisions of step 5b, now accepted:** 409 for the last manager, a taken username and a base-currency change; 404 for an unknown invite code and 409 for a used, revoked or expired one; 403 for an action confirmed by another member of the family, also a manager; a refused `execute_action` leaves the action pending; `family_id`, `member_id` and `role` in a request body are ignored; attempts during a lock and on a stopped account are not counted.
- **Decisions taken in step 6, accepted:**
  - A negation (مو، مش، ما، غير) means neither yes nor no, so "مو موافق" is an ordinary turn.
  - An income sent together with a new base currency is already in that currency and is not converted.
  - A savings target never rounds down to zero in a conversion.
  - If a repair fails (step limit or LLM error), the first reply stands; no repair is attempted on the last step.
  - With the memory off there is no `source_text` link, but "اي" still works, because it reads the last assistant message.
  - The memory window uses the real clock.

### Version 1.4 (5 November 2026)

After step 5b (accounts, invites, login and the API):
- **§5:** username, password, JWT, login lockout, invite, stopping a member, last manager, one family per account, and 404 for other families' resources.
- **§6.3:** `cached_tokens` recorded in `Usage` and `llm_calls`.
- **§6.5:** one execution function, `execute_action`, for the buttons now and for chat in step 6; `cancel_action`.
- **§8:** `GET /invites` and `DELETE /invites/{id}`; one error shape with its status codes; `/goals` belongs to step 8; `message_id` in `/chat`; the base-currency rule.
- **§13:** results of the API run on Groq, and the answer on prompt caching.
- **New columns, not yet in the §4 table:** `invites.revoked_at`, `members.failed_logins`, `members.locked_until`, `llm_calls.cached_tokens`.
- **Decisions taken in step 5b, to be accepted:**
  - 409 for the last manager, a taken username and a base-currency change; an unknown invite code is 404, and a used, revoked or expired one is 409.
  - An action confirmed by another member of the same family answers 403, also when that member is a manager.
  - If `execute_action` is refused, the action stays `pending` until it expires.
  - The stopped account's failed logins are not counted, and an attempt during a lock is not counted either.
  - `family_id`, `member_id` and `role` in a request body are ignored, not rejected.

### Version 1.3 (4 November 2026)

After the first token measurement (step 5a2):
- **§6.2:** a call that Groq rejects with HTTP 400 `tool_use_failed` goes back to the model as an error, at most 2 corrections a turn, then a clear request to rephrase; logged as `invalid_args`.
- **§7.1:** loose schemas and strict validation: no category enum, no `null`, "omit if unknown", free-text `missing_fields`; the server's pydantic models stay strict.
- **§6.4:** the 12 categories with keywords and the currency names are listed once in the system prompt, with rules for the failures measured in step 5a (category inference, dollars, edit and delete by description, search before asking, refusals, advice from tool numbers only).
- **§5:** a member asking about another member is refused before any member lookup, so no names leak.
- **§6.3:** the rate limiter is calibrated per model (moving average of actual ÷ estimated tokens, 10 % margin) and waits only for the missing tokens.
- **§6.9:** the grounding check normalises Arabic digits, digit groups, "ألف/k/مليون" and list numbering, accepts rounding to the shown precision and ±0.1 on percentages, and accepts a year only if a result date has it.
- **Seed:** expense descriptions are short Syrian phrases per category, so search by meaning has something to find.
- **§13:** results of the re-measurement.
- **Decisions taken in step 5a2 and accepted:** a `reasoning_tokens` column in `llm_calls`; enums kept only where the server must be exact (currency); a `not_available` error code; `check_budget` hides categories with no spending and no set budget; a `retry-after` longer than 60 s counts as the daily quota running out.

### Version 1.2 (4 November 2026)

After step 4b:
- **Models:** D2 now names `gpt-oss-120b` and `gpt-oss-20b`, with the reason (Groq withdrew Llama from the free and developer tiers on 16 August 2026). §1 diagram, §6.3 and §9.4 follow. RQ1 keeps its question with the new pair.
- **D14 and §9.5:** free tier only; a per-day token budget; lean calls; resumable runs; dataset sizes fixed from measured budgets.
- **D12 and §3.1:** a third baseline override for the model name (step 8), and the risk of reasoning tokens with GP1's `max_tokens=200`.
- **§6.2 and §6.3:** `reasoning_effort=low` as a setting; token usage stored per call; client-side rate limiting.
- **Decisions taken with the student in step 4b:**
  - `last_3_months` is the current month and the two before it.
  - Calendar periods cover the whole week, month or year.
  - `compare_months` orders the two months in time: the earlier one is the reference, and the change is null when its total is zero.
  - A USD expense without a family rate raises `MissingFieldsError(["usd_rate"])`; the demo family has no rate.
  - Seed passwords come from `SEED_MANAGER_PASSWORD` and `SEED_MEMBER_PASSWORD`, and the seed stops if they are missing.
- **Decisions taken in step 4b and accepted:**
  - Budget status: `ok` below 80 %, `warning` from 80 %, `over` from 100 %.
  - `pending_actions.status` ∈ {`pending`, `confirmed`, `cancelled`, `expired`}, and `tool_log` also allows `ungrounded`.
  - Rate columns are `Numeric(20, 10)`.
  - Editing only the amount keeps the stored rate; changing the currency uses the current rate.
  - `reindex_missing` stops at the first failure.

### Version 1.1 (4 November 2026)

From the code and environment review of GP1 before step 4:
- D12 and D13 added: frozen baseline with two environment overrides; separate Python environments; no rewriting of git history.
- §2: `baseline/data/`, `backend/.venv`, `backend/.env`, `pytest.ini`.
- §3.1: how the baseline runs; official GP1 results are the 14 May run; wording on `get_monthly_report` corrected.
- §3.2: P4, P10 and P14 made more precise; problems A1–A9 added.
- §4: `expenses.embedded_at`; `Numeric(14, 2)`; timezone-aware timestamps; ChromaDB with cosine distance and typed metadata.
- §6.7: cosine-distance threshold.
- §9.2 and §9.4: GP1 isolated with its own evaluation ChromaDB; same-day runs; how GP1 is run in RQ2.
- §11: step 4 split into 4a and 4b.
- §13: verification status.
