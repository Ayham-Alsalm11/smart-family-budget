"""The RQ2 runner (§9.4): the same questions on the agent and on GP1, on the same records. Spends free-tier Groq quota.

    backend\\.venv\\Scripts\\python -m eval.run_rq2 --questions data\\eval\\numeric_questions.jsonl [more files ...]
    backend\\.venv\\Scripts\\python -m eval.run_rq2 --questions data\\eval\\numeric_questions.jsonl --resume <run_id>

For each question the agent answers first: a new member each time, memory off, corrections off, AGENT_TODAY = the
database's date, gpt-oss-120b at `low`. GP1 then answers through eval/gp1_answer.py. GP1 uses the real date, so the run is
refused unless the database was generated today (§9.2). A run stopped by the daily quota continues with --resume after a
new generation: each item keeps the date and the records hash it ran on, and its own reference.

--questions takes several files (the student may add questions written by hand); their ids must not repeat, and the
questions together are written to results/<run_id>/questions.jsonl, which GP1's side reads. Every number of the
summary is given for all questions and per `source` (step 8c, decision B), because generated questions are reported
apart from questions written by people.

Writes results/<run_id>/: config.json, items.jsonl (one line as soon as an item ends), summary.json and summary.md.
Each run works on its own copy of the databases, under data/eval/generated/runs/, so that the generated ones stay clean.
A failed request counts as wrong (§9.3).
"""
import argparse
import hashlib
import json
import os
import secrets
import shutil
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path
from statistics import mean
from typing import Any

from eval import DATA_DIR, EVAL_DIR, GENERATED, GP1_PYTHON, RESULTS, ROOT
from eval.questions import TYPES, load_questions, reference
from eval.scoring import score

import chromadb  # noqa: E402
from sqlalchemy import delete, func, select  # noqa: E402

from app.agent.context import ToolContext  # noqa: E402
from app.agent.loop import TurnOptions, run_turn  # noqa: E402
from app.db.models import Budget, Expense, Family, Member  # noqa: E402
from app.db.session import make_engine, make_session_factory  # noqa: E402
from app.llm.client import MAX_RETRY_WAIT, GroqClient  # noqa: E402
from app.rag.embeddings import OllamaEmbedder  # noqa: E402
from app.rag.vector_store import ChromaVectorStore  # noqa: E402
from app.settings import Settings, get_settings  # noqa: E402

SYSTEMS = ("agent", "gp1")
EFFORT = "low"
GP1_MAX_TOKENS = {"parser": 200, "engine": 500}  # decision A: GP1's limits stay as they are
GP1_TOKENS_RESERVED = 3500  # two GP1 requests with their max_tokens; the agent's limiter must know they are coming
DAILY_QUOTA_EXIT = 2


class DailyQuota(Exception):
    """The run ends here, and the item that hit the limit stays unfinished."""


class WrongDay(Exception):
    """Raised by `load_database` when the generated database is missing or not of today: GP1 always uses the real
    date."""
    pass


def read_items(path: Path) -> list[dict[str, Any]]:
    """The lines of an items.jsonl written so far; an empty list if the file does not exist yet."""
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def load_database(folder: Path, today: date) -> tuple[dict[str, Any], dict[str, Any]]:
    """The manifest and the records, or a clear refusal."""
    manifest_path = folder / "manifest.json"
    if not manifest_path.exists():
        raise WrongDay(f"no generated database in {folder}: run python -m eval.generate_eval_db")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest["today"] != today.isoformat():
        raise WrongDay(f"the database is dated {manifest['today']} and today is {today}. GP1 uses the real date, so the "
                       "experiment must run on the day of the database: run python -m eval.generate_eval_db --overwrite")
    data = (folder / "records.json").read_bytes()
    if hashlib.sha256(data).hexdigest() != manifest["records_sha256"]:
        raise WrongDay("records.json does not match the manifest: generate the database again")
    return manifest, json.loads(data)


def build_item(question: dict[str, Any], system: str, wanted: dict[str, Any], answer: dict[str, Any],
               manifest: dict[str, Any]) -> dict[str, Any]:
    """`answer` is what a system returned; scoring is the same for both, and a failure is wrong whatever the text says."""
    scored = score(answer["reply"], wanted["value"])
    failed = answer.get("error") is not None
    return {
        "id": question["id"], "type": question["type"], "question": question["question"], "system": system,
        "source": question.get("source"),
        "reference": wanted["value"], "reference_detail": wanted.get("detail"), "reply": answer["reply"],
        "numbers": scored["numbers"], "has_number": scored["has_number"],
        "strict": scored["strict"] and not failed, "lenient": scored["lenient"] and not failed,
        "error": answer.get("error"), "tokens": answer["tokens"], "requests": answer["requests"],
        "seconds": answer["seconds"], "waited_s": answer["waited_s"], "db_date": manifest["today"],
        "records_sha256": manifest["records_sha256"], "details": answer.get("details", {}),
    }


def run_items(questions: list[dict[str, Any]], records: dict[str, Any], manifest: dict[str, Any],
              systems: dict[str, Callable[[dict[str, Any]], dict[str, Any]]], items_path: Path) -> int:
    """Appends every missing (question, system) pair. Returns how many were added; DailyQuota passes through."""
    done = {(item["id"], item["system"]) for item in read_items(items_path)}
    added = 0
    for question in questions:
        wanted = reference(question, records)
        for system in SYSTEMS:
            if (question["id"], system) in done:
                continue
            item = build_item(question, system, wanted, systems[system](question), manifest)
            with items_path.open("a", encoding="utf-8") as file:
                file.write(json.dumps(item, ensure_ascii=False) + "\n")
            added += 1
            print(f"{question['id']} {system}: strict {item['strict']}, lenient {item['lenient']}, "
                  f"{item['tokens']['total']} tok, {item['requests']} req, {item['seconds']} s"
                  + (f", error: {item['error'][:80]}" if item["error"] else ""), flush=True)
    return added


def _share(part: int, whole: int) -> float | None:
    return round(part / whole, 3) if whole else None


def _block(items: list[dict[str, Any]]) -> dict[str, Any]:
    """Counts and shares of the strict and lenient right answers among `items`."""
    count = len(items)
    return {
        "items": count, "strict": sum(i["strict"] for i in items), "lenient": sum(i["lenient"] for i in items),
        "strict_accuracy": _share(sum(i["strict"] for i in items), count),
        "lenient_accuracy": _share(sum(i["lenient"] for i in items), count),
    }


SPLITS = ("written", "generated_reviewed")


def _sources(items: list[dict[str, Any]]) -> list[str]:
    """written and generated_reviewed always; any other source present (pilot) after them."""
    return [*SPLITS, *sorted({i.get("source") or "unknown" for i in items} - set(SPLITS))]


def summarise(items: list[dict[str, Any]]) -> dict[str, Any]:
    """{system: the block over all items, with `by_source`: the same block for each source}."""
    summary: dict[str, Any] = {}
    for system in SYSTEMS:
        chosen = [item for item in items if item["system"] == system]
        summary[system] = {**_system_block(chosen), "by_source": {
            source: _system_block([i for i in chosen if (i.get("source") or "unknown") == source])
            for source in _sources(items)}}
    return summary


def _system_block(chosen: list[dict[str, Any]]) -> dict[str, Any]:
    count = len(chosen)
    return {
        **_block(chosen),
        "failures": sum(1 for i in chosen if i["error"]),
        "api_failure_rate": _share(sum(1 for i in chosen if i["error"]), count),
        "replies_without_a_number": sum(1 for i in chosen if not i["has_number"]),
        # Without the time spent waiting for the rate limit: that depends on the experiment, not on the system.
        "mean_seconds": round(mean(i["seconds"] - i["waited_s"] for i in chosen), 2) if chosen else None,
        "mean_waited_s": round(mean(i["waited_s"] for i in chosen), 2) if chosen else None,
        "requests_per_question": round(mean(i["requests"] for i in chosen), 2) if chosen else None,
        "tokens_per_question": round(mean(i["tokens"]["total"] for i in chosen)) if chosen else None,
        "tokens_total": sum(i["tokens"]["total"] for i in chosen),
        "by_type": {kind: _block([i for i in chosen if i["type"] == kind]) for kind in TYPES
                    if any(i["type"] == kind for i in chosen)},
    }


def summary_markdown(config: dict[str, Any], summary: dict[str, Any]) -> str:
    """summary.md: accuracy per system and per source, then cost and failures, from `summarise`'s output and the
    config."""
    rows = [("Items", "items"), ("Strict accuracy", "strict_accuracy"), ("Lenient accuracy", "lenient_accuracy"),
            ("Failures", "failures"), ("API failure rate", "api_failure_rate"),
            ("Replies without a number", "replies_without_a_number"),
            ("Mean seconds, without rate-limit waits", "mean_seconds"), ("Mean rate-limit wait, s", "mean_waited_s"),
            ("Requests per question", "requests_per_question"), ("Tokens per question", "tokens_per_question"),
            ("Tokens in total", "tokens_total")]
    files = config.get("questions_files") or [config.get("questions_file")]  # one file before step 8c
    sources = list(summary["agent"]["by_source"])
    lines = [f"# RQ2 run {config['run_id']}", "",
             f"`{config['model']}` at `{config['reasoning_effort']}`, git `{config['git_commit'][:8]}`, questions "
             + ", ".join(f"`{f}`" for f in files) + f", database of {config['segments'][-1]['today']}.", ""]
    if config.get("stopped"):
        lines += [f"**Stopped:** {config['stopped']}", ""]
    lines += ["| | Agent, all | GP1, all | " + " | ".join(f"Agent, {s} | GP1, {s}" for s in sources) + " |",
              "|---|---|---|" + "---|---|" * len(sources)]
    for title, key in rows:
        cells = [summary["agent"][key], summary["gp1"][key]]
        for source in sources:
            cells += [summary["agent"]["by_source"][source][key], summary["gp1"]["by_source"][source][key]]
        lines.append(f"| {title} | " + " | ".join("–" if c is None else str(c) for c in cells) + " |")
    lines += ["", "| Type | Agent strict | Agent lenient | GP1 strict | GP1 lenient |", "|---|---|---|---|---|"]
    for kind in TYPES:
        cells = []
        for system in SYSTEMS:
            block = summary[system]["by_type"].get(kind)
            cells += [f"{block['strict']}/{block['items']}", f"{block['lenient']}/{block['items']}"] if block else ["-", "-"]
        lines.append(f"| {kind} | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def write_summary(folder: Path, config: dict[str, Any]) -> dict[str, Any]:
    """Writes summary.json and summary.md of the run in `folder` from its items.jsonl; returns the summary."""
    summary = summarise(read_items(folder / "items.jsonl"))
    (folder / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    (folder / "summary.md").write_text(summary_markdown(config, summary), encoding="utf-8")
    return summary


# ---------- the two systems ----------

def agent_options(settings: Any) -> TurnOptions:
    """Memory and the correction memory off for every question (§9.4), the latter said here explicitly so that the
    application's default (on, from step 9c) can never reach RQ2."""
    return replace(TurnOptions.from_settings(settings), memory_messages=0, corrections_enabled=False)


class AgentSystem:
    """The agent as a system under test: called with a question, it answers it through run_turn as a new member with
    memory and correction memory off, then removes any expense the question added. Raises DailyQuota at the quota."""
    def __init__(self, session: Any, settings: Settings, client: GroqClient, model: str, embedder: Any, store: Any,
                 today: date) -> None:
        self.session, self.settings, self.client, self.model = session, settings, client, model
        self.embedder, self.store, self.today = embedder, store, today
        self.family_id = session.scalar(select(Family.id))
        self.newest_id = session.scalar(select(func.max(Expense.id)))

    def _undo_writes(self) -> list[float]:
        """A question must leave the records as they were, or the next reference would not hold."""
        rows = self.session.scalars(select(Expense).where(Expense.id > self.newest_id)).all()
        added = [float(row.amount) for row in rows]
        for row in rows:
            self.session.delete(row)
            self.store.delete("expenses", str(row.id))
        self.session.execute(delete(Budget))
        self.session.commit()
        return added

    def __call__(self, question: dict[str, Any]) -> dict[str, Any]:
        """Answers one question and returns what `build_item` scores: the reply, the error if any, tokens, requests,
        time, and details (tools, repair, ungrounded numbers, expenses removed again)."""
        # A new member, so that nothing of an earlier question can reach this one, even with memory off (§9.4).
        member = Member(family_id=self.family_id, name="مقيّم", username=f"eval_{secrets.token_hex(6)}", password_hash="!",
                        role="manager")
        self.session.add(member)
        self.session.commit()
        ctx = ToolContext(self.family_id, member.id, member.role, self.today, self.model)
        started = time.perf_counter()
        turn = run_turn(self.session, ctx, question["question"], self.client, model=self.model, embedder=self.embedder,
                        vector_store=self.store, max_steps=self.settings.llm_max_steps,
                        options=agent_options(self.settings))
        seconds = time.perf_counter() - started
        last = turn.llm_calls[-1] if turn.llm_calls else None
        if last and last["status"] == "rate_limited" and (last["retry_after"] or 0) > MAX_RETRY_WAIT:
            self._undo_writes()
            raise DailyQuota(f"agent at {question['id']}: retry-after {last['retry_after']}")
        usage = turn.usage.as_dict()
        return {
            "reply": turn.reply, "error": turn.error, "tokens": usage, "requests": len(turn.llm_calls),
            "seconds": round(seconds, 2),
            "waited_s": round(sum(call["waited_ms"] for call in turn.llm_calls) / 1000, 2),
            "details": {"ended_by": turn.ended_by, "tools": [f"{s.tool}:{s.status}" for s in turn.steps],
                        "tool_arguments": [s.arguments for s in turn.steps], "repaired": turn.repaired,
                        "first_reply": turn.first_reply, "ungrounded": turn.ungrounded,
                        "year_corrected": turn.year_corrected, "expense_added": self._undo_writes()},
        }


class Gp1System:
    """One process per question: the order agent → GP1 is kept, and a crash cannot take the next questions with it."""

    def __init__(self, questions_file: Path, out: Path, env: dict[str, str], reserve: Callable[[], Any]) -> None:
        self.questions_file, self.out, self.env, self.reserve = questions_file, out, env, reserve

    def __call__(self, question: dict[str, Any]) -> dict[str, Any]:
        """Answers one question with GP1 in its own process (gp1_answer.py --only <id>) and returns the same shape as
        AgentSystem. Raises DailyQuota at GP1's quota and RuntimeError if the process failed otherwise."""
        self.reserve()
        done = subprocess.run(
            [str(GP1_PYTHON), str(EVAL_DIR / "gp1_answer.py"), "--questions", str(self.questions_file),
             "--out", str(self.out), "--only", question["id"]],
            cwd=ROOT / "baseline", env=self.env, capture_output=True, text=True, encoding="utf-8")
        if done.returncode == DAILY_QUOTA_EXIT:
            raise DailyQuota(f"GP1 at {question['id']}: {done.stderr[-300:]}")
        if done.returncode != 0:
            raise RuntimeError(f"gp1_answer.py failed with code {done.returncode}: {done.stderr[-800:]}")
        found = next(item for item in read_items(self.out) if item["id"] == question["id"])
        calls = found["calls"]
        tokens = {"prompt": sum(c.get("prompt_tokens", 0) for c in calls),
                  "completion": sum(c.get("completion_tokens", 0) for c in calls),
                  "reasoning": sum(c.get("reasoning_tokens", 0) for c in calls),
                  "cached": sum(c.get("cached_tokens", 0) for c in calls)}
        tokens["total"] = tokens["prompt"] + tokens["completion"]
        return {"reply": found["reply"], "error": found["error"], "tokens": tokens, "requests": len(calls),
                "seconds": found["seconds"], "waited_s": found["waited_s"],
                "details": {"gp1_type": found["gp1_type"], "calls": calls, "expense_added": found["expense_added"]}}


# ---------- running ----------

def copy_databases(run_id: str, today: date) -> Path:
    """A copy per run and per day. A resumed run on the same day reuses it, with what was already undone in it."""
    target = GENERATED / "runs" / run_id / today.isoformat()
    if not target.exists():
        target.mkdir(parents=True)
        for name in ("gp1.db", "gp2.db"):
            shutil.copy2(GENERATED / name, target / name)
        for name in ("gp1_chroma", "gp2_chroma"):
            shutil.copytree(GENERATED / name, target / name)
    return target


def git_commit() -> str:
    """The commit checked out now (HEAD), recorded in config.json."""
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()


def load_all_questions(files: list[Path]) -> list[dict[str, Any]]:
    """The questions of every file, in order. An id may appear once in all of them, or items would overwrite each other."""
    questions = [question for path in files for question in load_questions(path)]
    repeated = sorted(qid for qid, count in Counter(q["id"] for q in questions).items() if count > 1)
    if repeated:
        raise ValueError(f"ids repeated across the question files: {', '.join(repeated)}")
    return questions


def new_config(run_id: str, settings: Settings, questions_files: list[Path], today: date) -> dict[str, Any]:
    """The config.json of a new run: model, effort, commit, the database's date, the question files and their hashes,
    both systems' settings."""
    return {
        "run_id": run_id, "model": settings.model_main, "reasoning_effort": EFFORT, "git_commit": git_commit(),
        "date": today.isoformat(),
        "questions_files": [path.relative_to(ROOT).as_posix() for path in questions_files],
        "questions_sha256": {path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                             for path in questions_files},
        "agent": {"memory_messages": 0, "corrections_enabled": False, "max_tokens": settings.llm_max_tokens,
                  "max_steps": settings.llm_max_steps, "grounding_repair": settings.grounding_repair},
        "gp1": {"max_tokens": GP1_MAX_TOKENS}, "segments": [],
    }


def main(argv: list[str] | None = None) -> int:
    """The command line (see the module docstring). Returns 0 when every pair ran, 1 when refused (wrong day, no key,
    repeated ids, Ollama not ready), and DAILY_QUOTA_EXIT (2) at the daily quota (generate again, then --resume)."""
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--questions", type=Path, nargs="+", default=[DATA_DIR / "numeric_questions.jsonl"],
                        help="one or more question files; ids must not repeat across them")
    parser.add_argument("--resume", help="the run_id of a stopped run")
    args = parser.parse_args(argv)

    today = date.today()
    try:
        manifest, records = load_database(GENERATED, today)
    except WrongDay as exc:
        print(f"Refused: {exc}", file=sys.stderr)
        return 1
    base = get_settings()
    if not base.groq_key_present:
        print("Stopped: GROQ_API_KEY is not set.", file=sys.stderr)
        return 1
    settings = base.model_copy(update={"agent_today": today, "reasoning_effort": EFFORT, "memory_messages": 0,
                                       "corrections_enabled": False})
    run_id = args.resume or f"rq2_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    folder = RESULTS / run_id
    questions_file = folder / "questions.jsonl"  # the questions of this run together; GP1's side reads this file
    if args.resume:
        config = json.loads((folder / "config.json").read_text(encoding="utf-8"))
        config.pop("stopped", None)
        questions = read_items(questions_file)  # the same questions as when the run began
    else:
        files = [path.resolve() for path in args.questions]
        try:
            questions = load_all_questions(files)
        except ValueError as exc:
            print(f"Refused: {exc}", file=sys.stderr)
            return 1
        folder.mkdir(parents=True)
        questions_file.write_text("".join(json.dumps(q, ensure_ascii=False) + "\n" for q in questions),
                                  encoding="utf-8")
        config = new_config(run_id, settings, files, today)
    config["segments"].append({"today": today.isoformat(), "records_sha256": manifest["records_sha256"],
                               "seed": manifest["seed"], "expenses": manifest["expenses"], "git_commit": git_commit()})

    def save_config() -> None:
        (folder / "config.json").write_text(json.dumps(config, ensure_ascii=False, indent=1), encoding="utf-8")

    save_config()
    model = settings.model_main
    copies = copy_databases(run_id, today)
    ollama = OllamaEmbedder.from_settings(settings)
    warmup = ollama.warmup()
    if not warmup["ok"]:
        print(f"Stopped before any model call: Ollama is not ready ({warmup['error']}).", file=sys.stderr)
        return 1

    client = GroqClient.from_settings(settings)
    engine = make_engine(f"sqlite:///{(copies / 'gp2.db').as_posix()}")
    env = {k: v for k, v in os.environ.items() if not k.startswith("BASELINE_")}
    env.update(PYTHONIOENCODING="utf-8", GROQ_API_KEY=settings.groq_api_key.get_secret_value(),
               BASELINE_DB_PATH=str(copies / "gp1.db"), BASELINE_CHROMA_DIR=str(copies / "gp1_chroma"),
               BASELINE_LLM_MODEL=model, BASELINE_REASONING_EFFORT=EFFORT)
    code = 0
    with make_session_factory(engine)() as session:
        store = ChromaVectorStore("", 0, client=chromadb.PersistentClient(path=str(copies / "gp2_chroma")))
        systems = {
            "agent": AgentSystem(session, settings, client, model, ollama, store, today),
            "gp1": Gp1System(questions_file, copies / "gp1_items.jsonl", env,
                             lambda: client.limiter(model).acquire(GP1_TOKENS_RESERVED)),
        }
        try:
            run_items(questions, records, manifest, systems, folder / "items.jsonl")
        except DailyQuota as exc:
            config["stopped"] = f"daily quota: {exc}"
            config["rate_limits"] = client.last_rate_limits.get(model)
            print(f"STOPPED: {exc}. Tomorrow: generate the database again, then --resume {run_id}", flush=True)
            code = DAILY_QUOTA_EXIT
    if "rate_limits" not in config:
        config["rate_limits"] = client.last_rate_limits.get(model)
    save_config()
    engine.dispose()
    client.close()
    print(json.dumps(write_summary(folder, config), ensure_ascii=False, indent=1), flush=True)
    print(f"saved {folder}", flush=True)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
