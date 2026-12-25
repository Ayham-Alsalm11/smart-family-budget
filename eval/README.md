# Running the official evaluation (Windows)

The evaluation code is described in docs/ARCHITECTURE.md §9; the data is in `data/eval/` (frozen on 12 December 2026).
Every command below runs **from the repository root** in a normal Command Prompt or PowerShell window, with
`backend\.venv`. Nothing here needs the API server or the ChromaDB server; only Ollama and the Groq key.

## Before each day

1. Ollama is running and has `bge-m3` (the Ollama app in the tray, or `ollama serve`).
   Check: `curl http://localhost:11434/api/tags`.
2. `backend\.env` holds `GROQ_API_KEY` (never printed by the scripts).
3. Go to the repository:

```
cd C:\Users\Ayham\Desktop\smart-budget-final
```

The agent under test is frozen at commit `9a708b3` (version 2.0). Do not change anything under `backend\app` while
the runs are going on: each run checks it and writes a warning into `config.json` and `summary.md` if it changed.

## Day 1: RQ2 first, then RQ1

RQ2 must run on the day its database is generated, because GP1 always uses the real date (§9.2). It uses
`gpt-oss-120b`, the same model as half of RQ1, so it goes first.

### RQ2

```
backend\.venv\Scripts\python -m eval.generate_eval_db --overwrite
backend\.venv\Scripts\python -m eval.run_rq2 --questions data\eval\numeric_questions.jsonl
```

- The generation builds the records, the GP2 database and GP1's database with its embeddings; it takes about
  13 minutes, almost all of it GP1's embeddings.
- To add questions written by hand, name more files after `--questions`
  (e.g. `--questions data\eval\numeric_questions.jsonl data\eval\written_numeric_questions.jsonl`); an id may appear
  only once across them.
- The run prints one line per question and system, and ends with `saved results\rq2_<date>_<time>`.
- **If it stops** (`STOPPED: …`, exit code 2, the daily quota): note the run id it printed. **On a later day**, the
  database must be generated again for that day, then the run continues where it stopped:

```
backend\.venv\Scripts\python -m eval.generate_eval_db --overwrite
backend\.venv\Scripts\python -m eval.run_rq2 --resume rq2_<date>_<time>
```

  Each item keeps the date and records hash it ran on, and its own reference answer; `config.json` lists every day
  as a segment. The questions come from `results\<run id>\questions.jsonl`, so `--questions` is not needed again.

### RQ1

```
backend\.venv\Scripts\python -m eval.run_rq1
```

- Both models (`main` = gpt-oss-120b, `small` = gpt-oss-20b), both parts (260 expenses in one step, then 40
  conversations), date fixed at 2026-12-12. It does not depend on the real date, so it can continue on any day.
- When one model reaches its daily quota it stops cleanly (`STOPPED main: …`) and the other model goes on.
- **Every following day**, until the run ends with exit code 0 and no `STOPPED` line:

```
backend\.venv\Scripts\python -m eval.run_rq1 --resume rq1_<date>_<time>
```

- A conversation cut by the quota is run again from its start on the next day; an expense is a single request.

## RQ3: the correction memory (step 9c)

The agent under test is the tag **`eval-agent-v2`** (version 2.6, 15 tools, `CORRECTIONS_MAX_DISTANCE` 0.54 from the
dev tuning, decision F2), not `9a708b3`; the run compares `backend\app` with that tag and warns if it changed. One order (seed 42),
`gpt-oss-120b`, the test split of `data\eval\correction_sequences.jsonl`, memory off and on step by step:

```
backend\.venv\Scripts\python -m eval.run_rq3 --seeds 42
```

- 64 steps × 2 conditions = 128 requests, about 265,000 tokens; with 100 requests a day on `gpt-oss-120b` it stops
  cleanly at the quota (`STOPPED`, exit code 2) and goes on the next day:

```
backend\.venv\Scripts\python -m eval.run_rq3 --resume rq3_<date>_<time>
```

- `--resume` rebuilds the corrections from `items.jsonl` with Ollama, without any model call. Do not pass
  `--max-distance`: the run takes the tuned value from the settings and writes it into `config.json`.
- Results in `results\rq3_<date>_<time>\` (`config.json`, `items.jsonl`, `summary.json`, `summary.md`).

## Results

Each run writes `results\<run id>\`: `config.json` (models, commit, the agent check, stops), `items.jsonl` (one line
per item), `summary.json` and `summary.md`. Every number is given for all items, for `written` and for
`generated_reviewed` (decision B of step 8c).

## How much it costs

From real measurements: the RQ2 pilot of step 8a (10 questions) and the RQ1 trial of step 8c (8 expenses and
3 conversations per model, `results\rq1_20261212_182541`).

| Run | Model | Tokens | Requests | Days |
|---|---|---|---|---|
| RQ2, 20 questions | gpt-oss-120b (agent and GP1) | about 115,000 (agent about 3,900 a question with the 14 tools, GP1 about 1,730) | about 85 | 1 |
| RQ1, 260 expenses | each model | about 507,000 (1,950 a request) | 260 | about 2.5 |
| RQ1, 40 conversations, 55 messages | each model | about 130,000–200,000 (2,300–3,600 a message) | about 90–110 | about 1 |
| **RQ1 in all** | each model | **about 640,000–710,000** | **about 360** | **about 3.5–4** |

- Groq's daily token limit for these models never appeared in a header and was never reached (§13); about 200,000
  a model is the planning figure. With it, RQ2 takes most of day 1 on gpt-oss-120b, and RQ1 then needs about 4 days on
  each model, the two models in parallel days because each has its own quota.
- Requests are never the limit (1,000 a day per model). The per-minute limit (8,000 tokens) makes a request wait about
  14 s once the first minute is used up (measured in the trial): about 70 minutes of running for the 260 expenses on
  one model, and about 2.5 hours for both parts of both models, spread over the days the quota allows.
