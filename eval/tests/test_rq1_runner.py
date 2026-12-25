"""The RQ1 runner with a scripted model, without Groq or Ollama (§9.4, step 8c)."""
import json
from types import SimpleNamespace

import pytest

from eval import run_rq1
from eval.datasets import EXPENSES, TOOL_CASES, read_jsonl
from eval.run_rq1 import DailyQuota, choose, run_case, run_expense, run_items, turn_options

from app.llm.client import LLMRateLimitError, LLMServerError, LLMToolValidationError
from app.tools.schemas import TOOL_SCHEMAS

from fake_llm import FakeLLM, call, respond

EXPENSE = {"id": "G-E900", "text": "مبارح دفعت 50 دولار عالدكتور", "source": "generated_reviewed",
           "features": ["currency", "date"],
           "expected": {"amount": 50, "currency": "dollar", "category": "صحة", "date": "days_ago:1"}}
SETTINGS = SimpleNamespace(memory_hours=24, memory_max_tokens=600, grounding_repair=True, llm_max_steps=6)


class Embedder:
    def embed(self, text):
        return [0.1] * 8


def cases():
    return {case["id"]: case for case in read_jsonl(TOOL_CASES)}


# ---------- choosing ----------

def test_limit_takes_half_from_each_source_spread_evenly():
    chosen = choose(read_jsonl(EXPENSES), 8, set())
    assert [i["source"] for i in chosen].count("written") == 4 and len(chosen) == 8
    written = [i["id"] for i in chosen if i["source"] == "written"]
    assert written[0] == "GP1-E001" and written[-1] == "GP1-E160", "spread over the whole file"


def test_only_names_the_items_of_a_part():
    items = read_jsonl(TOOL_CASES)
    assert [c["id"] for c in choose(items, 2, {"G-C03", "G-C07"})] == ["G-C03", "G-C07"]
    assert len(choose(read_jsonl(EXPENSES), 4, {"G-C03"})) == 4, "no expense id named: --limit applies"
    assert len(choose(items, None, set())) == 40


# ---------- part 1 ----------

def test_one_add_expense_with_the_right_arguments_is_exact():
    llm = FakeLLM([respond(call("add_expense", amount=50, category="صحة", currency="USD", date="2026-12-11"))])
    item = run_expense(EXPENSE, llm, "fake")
    assert item["exact"] and item["outcome"] == "ok" and item["predicted_category"] == "صحة"
    assert item["tokens"]["total"] == 120 and item["requests"] == 1
    request = llm.requests[0]
    assert len(request) == 2 and "2026-12-12" in request[0]["content"], "the prompt of run_turn, on the fixed day"
    assert llm.tools == TOOL_SCHEMAS, "the schemas run_turn sends (15 from step 9c)"


def test_wrong_arguments_and_wrong_tools():
    wrong_day = run_expense(EXPENSE, FakeLLM([respond(call("add_expense", amount=50, category="صحة",
                                                           currency="USD"))]), "fake")
    assert wrong_day["tool_ok"] and not wrong_day["exact"] and wrong_day["args"]["date"] is False
    asked = run_expense(EXPENSE, FakeLLM([respond(call("ask_clarification", question="؟",
                                                       missing_fields=["x"]))]), "fake")
    assert asked["outcome"] == "wrong_tool" and not asked["tool_ok"]
    twice = run_expense(EXPENSE, FakeLLM([respond(call("add_expense", amount=50, category="صحة"),
                                                  call("add_expense", amount=50, category="صحة"))]), "fake")
    assert not twice["tool_ok"]
    nothing = run_expense(EXPENSE, FakeLLM([respond(content="تمام")]), "fake")
    assert nothing["outcome"] == "no_call"


def test_a_schema_rejection_is_an_invalid_call_and_an_api_error_a_failure():
    invalid = run_expense(EXPENSE, FakeLLM([LLMToolValidationError("tool_use_failed: bad", 400)]), "fake")
    assert invalid["outcome"] == "invalid_call" and not invalid["exact"]
    failed = run_expense(EXPENSE, FakeLLM([LLMServerError("down", 503)]), "fake")
    assert failed["outcome"] == "api_failure" and not failed["exact"]


def test_the_daily_quota_stops_the_model():
    with pytest.raises(DailyQuota):
        run_expense(EXPENSE, FakeLLM([LLMRateLimitError("tpd", 429, 3600)]), "fake")


# ---------- part 2 ----------

def test_a_change_confirmed_in_chat_succeeds():
    """G-C03: the shawarma expense is 150,000 not 120,000, then "اي تمام"."""
    llm = FakeLLM([respond(call("list_expenses", limit=5)),
                   respond(call("edit_expense", expense_id=1, changes={"amount": 150000}))])
    result = run_case(cases()["G-C03"], llm, "fake", SETTINGS, Embedder())
    first, second = result["turns"]
    assert first["ended_by"] == "confirmation" and first["judgement"]["strict"]
    assert second["ended_by"] == "confirmed" and second["judgement"]["strict"] and second["requests"] == 0
    assert result["state_ok"] and result["task_strict"] and result["task_lenient"]


def test_a_wrong_expense_fails_the_task_and_the_state():
    llm = FakeLLM([respond(call("list_expenses", limit=5)),
                   respond(call("edit_expense", expense_id=2, changes={"amount": 150000}))])
    result = run_case(cases()["G-C03"], llm, "fake", SETTINGS, Embedder())
    assert not result["turns"][0]["judgement"]["args_ok"]
    assert result["state"]["setup"] is False and not result["task_strict"] and not result["task_lenient"]


def test_a_decline_without_tools():
    result = run_case(cases()["G-C07"], FakeLLM([respond(content="هاد خارج شغلي، بس بساعدك بمصاريف البيت")]), "fake",
                      SETTINGS, Embedder())
    assert result["task_strict"] and result["turns"][0]["numbers_in_reply"] == 0


def test_a_question_then_the_answer_records_the_expense():
    """G-C28: "سجل 200 الف" → ask the category → "للكهربجي…" → one maintenance expense."""
    llm = FakeLLM([respond(call("ask_clarification", question="على شو؟", missing_fields=["category"])),
                   respond(call("add_expense", amount=200000, category="صيانة", description="كهربجي")),
                   respond(content="سجلت 200,000 على الصيانة")])
    result = run_case(cases()["G-C28"], llm, "fake", SETTINGS, Embedder())
    assert [t["judgement"]["strict"] for t in result["turns"]] == [True, True]
    assert result["state"] == {"setup": True, "added": True, "budgets": True} and result["task_strict"]
    assert result["turns"][1]["numbers_in_reply"] == 1 and result["turns"][1]["ungrounded"] == 0


# ---------- running and resuming ----------

def test_items_are_written_one_by_one_and_resumed(tmp_path):
    path = tmp_path / "items.jsonl"
    work = [("expenses", {"id": "A"}), ("expenses", {"id": "B"})]
    seen = []

    def stops_at_b(part, item):
        seen.append(item["id"])
        if item["id"] == "B":
            raise DailyQuota("limit")
        return {"id": item["id"], "part": part, "exact": True, "tokens": {"total": 1}, "requests": 1, "error": None}

    with pytest.raises(DailyQuota):
        run_items(work, "main", "m", stops_at_b, path)
    assert [json.loads(line)["id"] for line in path.read_text(encoding="utf-8").splitlines()] == ["A"]
    seen.clear()
    assert run_items(work, "main", "m", lambda part, item: {"id": item["id"], "part": part, "exact": True,
                                                              "tokens": {"total": 1}, "requests": 1, "error": None},
                     path) == 1
    assert run_items(work, "small", "s", lambda part, item: {"id": item["id"], "part": part, "exact": False,
                                                               "tokens": {"total": 1}, "requests": 1, "error": None},
                     path) == 2, "each model has its own items"


def test_agent_check_reports_a_changed_backend(monkeypatch):
    outputs = iter(["backend/app/agent/prompts.py\n", ""])
    monkeypatch.setattr(run_rq1.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=next(outputs)))
    check = run_rq1.agent_check()
    assert check["backend_app_changed"] and check["changed_files"] == ["backend/app/agent/prompts.py"]
    assert "not of the frozen agent" in check["warning"]
    outputs = iter(["", ""])
    assert run_rq1.agent_check()["warning"] is None


# ---------- the correction memory stays off (step 9c, decision D) ----------

def test_rq1_switches_the_correction_memory_off_explicitly():
    """The application's default is on from step 9c; RQ1's conversations must not get it."""
    settings = SimpleNamespace(**vars(SETTINGS), corrections_enabled=True, corrections_max_distance=0.9)
    options = turn_options(settings)
    assert options.corrections_enabled is False and options.memory_messages == 10


def test_rq1_conversations_run_with_the_memory_off(monkeypatch):
    seen = []
    real = run_rq1.run_turn

    def spy(*args, **kwargs):
        seen.append(kwargs["options"])
        return real(*args, **kwargs)

    monkeypatch.setattr(run_rq1, "run_turn", spy)
    monkeypatch.setattr(run_rq1, "_vector_store", lambda: None)
    run_case(cases()["G-C07"], FakeLLM([respond(content="عذراً، هالشي برا شغلي.")] * 3), "fake", SETTINGS, Embedder())
    assert seen and all(options.corrections_enabled is False for options in seen)


def test_rq1_expenses_have_no_corrections_in_the_prompt():
    llm = FakeLLM([respond(call("add_expense", amount=50, category="صحة", currency="USD", date="2026-12-11"))])
    run_expense(EXPENSE, llm, "fake")
    assert "corrected you before" not in llm.requests[0][0]["content"]



def test_agent_check_takes_another_reference_and_warns_when_git_does_not_know_it(monkeypatch):
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        return SimpleNamespace(stdout="", returncode=128 if command[1] == "diff" else 0)

    monkeypatch.setattr(run_rq1.subprocess, "run", fake_run)
    check = run_rq1.agent_check("eval-agent-v2")
    assert calls[0][3] == "eval-agent-v2" and check["evaluated_commit"] == "eval-agent-v2"
    assert check["backend_app_changed"] is None and "could not be compared" in check["warning"]
