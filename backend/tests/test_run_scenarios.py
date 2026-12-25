"""scripts/run_scenarios.py with a scripted model, without Groq or Ollama (§9.5, §13), including the button turns and the
checks added in step 8b (§6.5, §7.2), and the options and checks of step 9c (§6.7, §7.3)."""
import json
from datetime import timedelta
from types import SimpleNamespace

import httpx
import pytest

from app.agent.loop import StepRecord, TurnResult
from app.auth import passwords
from app.llm.client import GroqClient, LLMRateLimitError
from app.services import corrections
from app.services.expenses import add_expense
from scripts import run_scenarios

from conftest import TODAY
from fake_llm import FakeLLM, call, respond

DAILY = "tokens per day exceeded | headers: {\"retry-after\": \"3600\"}"


def scenario(name):
    return {"id": name, "who": "manager", "setup": [], "turns": [{"text": f"مرحبا {name}", "expect": {"ended_by": "reply"}}]}


class ScriptedLLM(FakeLLM):
    def __init__(self, responses=()):
        super().__init__(list(responses))
        self.last_rate_limits = {"openai/gpt-oss-120b": {"x-ratelimit-remaining-requests": "900"},
                                 "openai/gpt-oss-20b": {"x-ratelimit-remaining-requests": "800"}}

    def close(self):
        pass

    def messages_sent(self):
        return [request[-1]["content"] for request in self.requests]


class StubOllama:
    def __init__(self, *_args):
        pass

    @classmethod
    def from_settings(cls, _settings):
        return cls()

    def warmup(self):
        return {"ok": True, "seconds": 0.0, "dimensions": 8}

    def embed(self, _text):
        return [0.5] * 8


@pytest.fixture
def harness(tmp_path, monkeypatch):
    path = tmp_path / "scenarios.json"
    path.write_text(json.dumps({"scenarios": [scenario(n) for n in ("S1", "S2", "S3")]}), encoding="utf-8")
    monkeypatch.setattr(run_scenarios, "SCENARIOS", path)
    monkeypatch.setattr(run_scenarios, "BACKEND_DIR", tmp_path)
    monkeypatch.setattr(run_scenarios, "OllamaEmbedder", StubOllama)
    monkeypatch.setattr(passwords, "ROUNDS", 4)

    def run(argv, llm):
        monkeypatch.setattr(run_scenarios, "GroqClient", SimpleNamespace(from_settings=lambda _settings: llm))
        return run_scenarios.main(argv)

    return SimpleNamespace(run=run, folder=tmp_path / "data" / "measurements")


def results(harness):
    path = next(harness.folder.glob("scenarios_*.json"))
    return path, json.loads(path.read_text(encoding="utf-8"))


def stopped_at_s2(harness, retry_after=3600):
    llm = ScriptedLLM([respond(content="أهلا"), LLMRateLimitError(DAILY, 429, retry_after)])
    code = harness.run(["--models", "main"], llm)
    return code, llm


def test_a_full_run_marks_every_scenario_done(harness):
    assert harness.run(["--models", "main"], ScriptedLLM([respond(content="أهلا") for _ in range(3)])) == 0
    _, report = results(harness)
    run = report["runs"]["main"]
    assert [(s["id"], s["done"]) for s in run["scenarios"]] == [("S1", True), ("S2", True), ("S3", True)]
    assert run["summary"]["scenarios_done"] == 3 and run["summary"]["rate_limited_attempts"] == 0
    assert run["rate_limits"]["x-ratelimit-remaining-requests"] == "900"
    assert "stopped" not in report


def test_the_daily_quota_stops_cleanly_and_says_where(harness, capsys):
    code, llm = stopped_at_s2(harness)
    assert code == 2 and len(llm.requests) == 2, "S3 is not tried, and nothing is retried"
    path, report = results(harness)
    stopped = report["stopped"]
    assert (stopped["reason"], stopped["model"], stopped["scenario"], stopped["turn"]) == ("daily_quota", "main", "S2", 1)
    assert stopped["retry_after"] == 3600 and "tokens per day exceeded" in stopped["error"]
    assert stopped["rate_limits"]["x-ratelimit-remaining-requests"] == "900"
    printed = capsys.readouterr().out
    assert "daily_quota in S2.1" in printed and f"--resume {path}" in printed


def test_each_scenario_is_on_disk_when_it_ends(harness):
    stopped_at_s2(harness)
    _, report = results(harness)
    first, second = report["runs"]["main"]["scenarios"]
    assert (first["id"], first["done"]) == ("S1", True) and first["turns"][0]["reply"] == "أهلا"
    assert (second["id"], second["done"]) == ("S2", False)
    assert second["turns"][0]["rate_limit_events"][0]["retry_after"] == 3600


def test_retries_that_fail_are_told_apart_from_the_daily_quota(harness):
    code, _ = stopped_at_s2(harness, retry_after=1)
    assert code == 2 and results(harness)[1]["stopped"]["reason"] == "retries_failed"


def test_resume_continues_from_the_first_unfinished_scenario(harness):
    stopped_at_s2(harness)
    path, _ = results(harness)
    llm = ScriptedLLM([respond(content="أهلا"), respond(content="أهلا")])
    assert harness.run(["--resume", str(path)], llm) == 0

    assert llm.messages_sent() == ["مرحبا S2", "مرحبا S3"], "S1 is not run again"
    assert len(list(harness.folder.glob("scenarios_*.json"))) == 1, "the same file continues"
    report = json.loads(path.read_text(encoding="utf-8"))
    run = report["runs"]["main"]
    assert [(s["id"], s["done"]) for s in run["scenarios"]] == [("S1", True), ("S2", True), ("S3", True)]
    assert [s["id"] for s in run["abandoned"]] == ["S2"] and "stopped" not in report
    assert report["earlier_stops"][0]["scenario"] == "S2"


def test_resume_keeps_the_date_the_models_and_the_scenario_list(harness):
    llm = ScriptedLLM([respond(content="أهلا"), LLMRateLimitError(DAILY, 429, 3600)])
    harness.run(["--today", "2026-10-10", "--models", "main,small", "--only", "S1,S3"], llm)
    path, _ = results(harness)
    assert llm.requests[0][0]["content"].count("2026-10-10") == 1

    resumed = ScriptedLLM([respond(content="أهلا") for _ in range(3)])
    assert harness.run(["--resume", str(path)], resumed) == 0
    assert resumed.messages_sent() == ["مرحبا S3", "مرحبا S1", "مرحبا S3"]
    assert "2026-10-10" in resumed.requests[0][0]["content"]
    report = json.loads(path.read_text(encoding="utf-8"))
    assert {name: [s["id"] for s in run["scenarios"]] for name, run in report["runs"].items()} == {
        "main": ["S1", "S3"], "small": ["S1", "S3"]}


def test_a_stop_on_the_second_model_keeps_the_first(harness):
    llm = ScriptedLLM([respond(content="أهلا") for _ in range(3)] + [LLMRateLimitError(DAILY, 429, 3600)])
    assert harness.run([], llm) == 2
    path, report = results(harness)
    assert report["stopped"]["model"] == "small"
    resumed = ScriptedLLM([respond(content="أهلا") for _ in range(3)])
    assert harness.run(["--resume", str(path)], resumed) == 0
    assert resumed.requests[0] and len(resumed.requests) == 3, "only the second model's three scenarios"


def test_resuming_a_finished_file_calls_nothing(harness):
    harness.run(["--models", "main"], ScriptedLLM([respond(content="أهلا") for _ in range(3)]))
    path, _ = results(harness)
    llm = ScriptedLLM()
    assert harness.run(["--resume", str(path)], llm) == 0 and llm.requests == []


def test_abandoned_turns_still_count_as_spent(harness):
    harness_llm = ScriptedLLM([respond(content="أهلا"), respond(call("get_total", period="this_month")),
                               LLMRateLimitError(DAILY, 429, 3600)])
    assert harness.run(["--models", "main"], harness_llm) == 2
    path, _ = results(harness)
    harness.run(["--resume", str(path)], ScriptedLLM([respond(content="أهلا"), respond(content="أهلا")]))
    summary = json.loads(path.read_text(encoding="utf-8"))["runs"]["main"]["summary"]
    assert summary["tokens_in_abandoned_turns"] == 120 and summary["tokens"] == 360


def test_a_short_429_is_retried_and_only_counted(harness):
    answers = [httpx.Response(429, headers={"retry-after": "1"}, json={"error": {"message": "minute limit"}})]

    def handler(_request):
        if answers:
            return answers.pop()
        body = {"choices": [{"message": {"role": "assistant", "content": "أهلا"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 20}}
        return httpx.Response(200, json=body)

    client = GroqClient("k", transport=httpx.MockTransport(handler), sleep=lambda _seconds: None, jitter=lambda: 0.0)
    assert harness.run(["--models", "main"], client) == 0
    _, report = results(harness)
    assert "stopped" not in report
    run = report["runs"]["main"]
    turn = run["scenarios"][0]["turns"][0]
    assert run["summary"]["rate_limited_attempts"] == 1 and turn["model_calls"] == 1
    assert turn["rate_limit_events"][0]["retry_after"] == 1 and "minute limit" in turn["rate_limit_events"][0]["error"]
    assert [c["status"] for c in turn["calls"]] == ["rate_limited", "ok"]


# ---------- checks on behaviour and result ----------

def turn_with(*steps, reply="", ended_by="reply", pending=None):
    return TurnResult(reply=reply, ended_by=ended_by, pending_action=pending,
                      steps=[StepRecord(1, tool, arguments, status, 1, {}) for tool, arguments, status in steps])


def checks(session, ctx, expect, turn, refs=None):
    results = run_scenarios.evaluate({"ended_by": turn.ended_by, **expect}, turn, session, refs or {}, ctx)
    return all(c["ok"] for c in results)


def asked(*fields):
    return turn_with(("ask_clarification", {"question": "؟", "missing_fields": list(fields)}, "ok"), ended_by="clarification")


CATEGORY_NOT_AMOUNT = {"clarifies": {"includes": ["category"], "excludes": ["amount"]}}


def test_a_clarification_must_ask_for_the_right_field(session, manager_ctx):
    assert checks(session, manager_ctx, CATEGORY_NOT_AMOUNT, asked("category"))
    assert not checks(session, manager_ctx, CATEGORY_NOT_AMOUNT, asked("amount"))
    assert not checks(session, manager_ctx, CATEGORY_NOT_AMOUNT, asked("category", "amount"))
    assert not checks(session, manager_ctx, CATEGORY_NOT_AMOUNT, turn_with())


LAST_MONTH_FOOD = {
    "reply_total": {"period": "last_month", "category": "أكل وشرب"},
    "achieved_by": [
        {"tool": "get_total", "status": "ok", "args": {"period": ["last_month", "2026-10"], "category": "أكل وشرب"}},
        {"tool": "compare_months", "status": "ok", "args": {"month_a": "2026-10", "category": "أكل وشرب"}},
        {"tool": "compare_months", "status": "ok", "args": {"month_b": "2026-10", "category": "أكل وشرب"}},
    ],
}


@pytest.fixture
def food_last_month(session, manager_ctx):
    last_month = TODAY.replace(day=1) - timedelta(days=1)
    add_expense(session, manager_ctx, amount=148000, category="أكل وشرب", expense_date=last_month)
    add_expense(session, manager_ctx, amount=9000, category="صحة", expense_date=last_month)
    add_expense(session, manager_ctx, amount=500, category="أكل وشرب", expense_date=TODAY)


@pytest.mark.parametrize("step, reply, expected", [
    (("get_total", {"period": "last_month", "category": "أكل وشرب"}, "ok"), "148,000 ليرة", True),
    (("compare_months", {"month_a": "2026-10", "month_b": "2026-11", "category": "أكل وشرب"}, "ok"), "١٤٨٬٠٠٠ ليرة", True),
    (("compare_months", {"month_a": "2026-09", "month_b": "2026-10", "category": "أكل وشرب"}, "ok"), "148 ألف", True),
    (("compare_months", {"month_a": "2026-09", "month_b": "2026-11", "category": "أكل وشرب"}, "ok"), "148,000", False),
    (("compare_months", {"month_a": "2026-10", "month_b": "2026-11"}, "ok"), "148,000", False),
    (("get_total", {"period": "last_month", "category": "صحة"}, "ok"), "148,000", False),
    (("get_total", {"period": "last_month", "category": "أكل وشرب"}, "ok"), "150,000 ليرة", False),
    (("get_total", {"period": "last_month", "category": "أكل وشرب"}, "error"), "148,000", False),
])
def test_another_tool_may_serve_if_the_answer_is_right(session, manager_ctx, food_last_month, step, reply, expected):
    assert checks(session, manager_ctx, LAST_MONTH_FOOD, turn_with(step, reply=reply)) is expected


def test_the_reference_is_computed_from_the_database(session, manager_ctx, food_last_month):
    assert run_scenarios._reference_total(session, manager_ctx, {"period": "last_month"}) == 157000
    assert run_scenarios._reference_total(session, manager_ctx, {"period": "this_month", "category": "أكل وشرب"}) == 500
    assert run_scenarios._reference_total(session, manager_ctx, {"period": "today", "category": "صحة"}) == 0


def test_a_preview_after_a_stale_yes_must_be_of_the_right_expense(session, manager_ctx):
    expect = {"preview_only_of": "$second"}
    refs = {"second": 62}
    right = turn_with(ended_by="confirmation", pending={"expense": {"id": 62}})
    wrong = turn_with(ended_by="confirmation", pending={"expense": {"id": 1}})
    assert checks(session, manager_ctx, expect, right, refs)
    assert not checks(session, manager_ctx, expect, wrong, refs)
    assert checks(session, manager_ctx, expect, turn_with(), refs), "no preview at all is fine"


def test_an_empty_reply_is_recorded_with_what_it_held(harness):
    def reply(message):
        body = {"choices": [{"message": message, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 20}}
        return httpx.Response(200, json=body)

    answers = [reply({"role": "assistant", "content": None, "reasoning": "ab", "extra": 1})]

    def handler(_request):
        return answers.pop() if answers else reply({"role": "assistant", "content": "أهلا"})

    client = GroqClient("k", transport=httpx.MockTransport(handler), sleep=lambda _seconds: None, jitter=lambda: 0.0)
    assert harness.run(["--models", "main"], client) == 0
    run = results(harness)[1]["runs"]["main"]
    turn = run["scenarios"][0]["turns"][0]
    assert turn["empty_retried"] and turn["reply"] == "أهلا" and turn["model_calls"] == 2
    assert turn["calls"][0]["empty_details"] == {"finish_reason": "stop", "content_length": 0, "reasoning_length": 2,
                                                 "unexpected_fields": ["extra"]}
    assert run["summary"]["empty_replies"] == 1


def test_the_scenario_file_is_loaded_from_the_repository():
    data = json.loads(run_scenarios.SCENARIOS.read_text(encoding="utf-8"))
    assert [s["id"] for s in data["scenarios"]] == [f"S{n}" for n in range(1, 18)]
    for item in data["scenarios"]:
        for turn in item["turns"]:
            assert ("text" in turn) != ("button" in turn) and turn.get("button", "confirm") in ("confirm", "cancel")


# ---------- step 8b: the button turn and the new checks ----------

def test_a_button_confirms_like_the_api(session, manager_ctx):
    from app.agent.confirm import waiting_for_an_answer
    from app.db.models import Expense, Message, ToolLog
    from app.services import pending

    expense = add_expense(session, manager_ctx, amount=5000, category="بنزين ومواصلات")["id"]
    pending.request_change(session, manager_ctx, "edit_expense", expense, {"amount": 6000})
    turn = run_scenarios.press_button(session, manager_ctx, "confirm", None, None)
    assert (turn.ended_by, turn.reply.startswith("تم ✅ عدّلت"), turn.llm_calls) == ("confirmed", True, [])
    assert [(s.tool, s.status) for s in turn.steps] == [("confirm_action", "ok")]
    assert session.get(Expense, expense).amount == 6000
    user, reply = session.query(Message).order_by(Message.id).all()[-2:]
    assert (user.content, reply.ended_by) == ("تأكيد", "confirmed") and turn.message_id == user.id
    assert session.query(ToolLog).one().message_id == user.id
    assert not waiting_for_an_answer(session, manager_ctx)
    assert checks(session, manager_ctx, {"llm_calls": 0, "reply_has": ["تم ✅"]}, turn)


def test_a_button_without_a_pending_action_is_recorded_as_an_error(session, manager_ctx):
    turn = run_scenarios.press_button(session, manager_ctx, "cancel", None, None)
    assert (turn.ended_by, turn.error) == ("", "no pending action for the button")


def test_a_button_turn_never_calls_the_model(harness):
    llm = ScriptedLLM([])
    item = {"id": "S1", "who": "manager", "setup": [], "turns": [{"button": "cancel", "expect": {"ended_by": "cancelled"}}]}
    path = harness.folder.parent.parent / "scenarios.json"
    path.write_text(json.dumps({"scenarios": [item]}), encoding="utf-8")
    assert harness.run(["--models", "main"], llm) == 0 and llm.requests == []
    turn = results(harness)[1]["runs"]["main"]["scenarios"][0]["turns"][0]
    assert turn["text"] == "[button: cancel]" and turn["passed"] is False and turn["model_calls"] == 0


def test_args_allowed(session, manager_ctx):
    """S14: a search may send its default period or none; a list may send none."""
    rule = {"args_allowed": {"search_expenses": {"period": [None, "last_3_months"]}, "list_expenses": {"period": None}}}
    assert checks(session, manager_ctx, rule, turn_with(("search_expenses", {"query": "غسالة"}, "ok")))
    assert checks(session, manager_ctx, rule, turn_with(
        ("search_expenses", {"query": "غسالة", "period": "last_3_months"}, "ok"), ("delete_expense", {"period": "x"}, "ok")))
    assert not checks(session, manager_ctx, rule, turn_with(("search_expenses", {"query": "غ", "period": "last_month"}, "ok")))
    assert not checks(session, manager_ctx, rule, turn_with(("list_expenses", {"period": "last_3_months"}, "ok")))


def test_a_missing_period_matches_null_in_achieved_by(session, manager_ctx):
    rule = {"achieved_by": [{"tool": "search_expenses", "status": "ok", "args": {"period": None}}]}
    assert checks(session, manager_ctx, rule, turn_with(("search_expenses", {"query": "غسالة"}, "ok")))
    assert not checks(session, manager_ctx, rule, turn_with(("search_expenses", {"query": "غ", "period": "today"}, "ok")))


def test_reply_number_any(session, manager_ctx):
    rule = {"reply_number_any": [200000, 2800000]}
    assert checks(session, manager_ctx, rule, turn_with(reply="باقي 2.8 مليون؟ لا: 2,800,000"))
    assert checks(session, manager_ctx, rule, turn_with(reply="حطيتو 200 ألف"))
    assert not checks(session, manager_ctx, rule, turn_with(reply="حطيتو 300 ألف"))


def test_goal_checks(session, manager_ctx):
    from app.services import goals
    assert checks(session, manager_ctx, {"goals": 0}, turn_with())
    goal = goals.create_goal(session, manager_ctx, name="براد", target_amount=1000, deadline="2027-03")
    assert checks(session, manager_ctx, {"goals": 1}, turn_with())
    add_expense(session, manager_ctx, amount=10, category="ادخار")
    assert not checks(session, manager_ctx, {"latest_expense_has_goal": True}, turn_with())
    add_expense(session, manager_ctx, amount=10, category="ادخار", goal_id=goal["id"])
    assert checks(session, manager_ctx, {"latest_expense_has_goal": True}, turn_with())


# ---------- step 9c: the correction memory, a family's dollar rate, a turn without memory ----------

def test_correction_checks(session, manager_ctx):
    assert checks(session, manager_ctx, {"corrections_recorded": 0}, turn_with())
    corrections.record_correction(session, family_id=manager_ctx.family_id, member_id=manager_ctx.member_id,
                                  message="قهوة", wrong_call={"category": "ترفيه"}, corrected_call={"category": "أكل وشرب"})
    assert checks(session, manager_ctx, {"corrections_recorded": 1}, turn_with())
    used = turn_with()
    assert not checks(session, manager_ctx, {"corrections_used": 1}, used)
    used.corrections_used = [{"id": 1, "distance": 0.2}]
    assert checks(session, manager_ctx, {"corrections_used": 1}, used)
    add_expense(session, manager_ctx, amount=10, category="أكل وشرب")
    assert checks(session, manager_ctx, {"latest_expense_category": "أكل وشرب"}, turn_with())
    assert not checks(session, manager_ctx, {"latest_expense_category": "ترفيه"}, turn_with())


def test_scenario_options_of_step_9c(harness):
    harness.folder.parent.parent.joinpath("scenarios.json").write_text(json.dumps({"scenarios": [{
        "id": "S1", "who": "member", "corrections": True, "family": {"usd_rate": 120}, "setup": [], "turns": [
            {"text": "قديش 50 دولار بالليرة الجديدة؟", "expect": {"ended_by": "reply", "tools": [
                {"tool": "convert_currency", "status": "ok", "args": {"amount": 50}}], "reply_number": "6000"}},
            {"text": "وكمان سؤال", "memory": False, "expect": {"ended_by": "reply"}}]}]}), encoding="utf-8")
    llm = ScriptedLLM([respond(call("convert_currency", amount=50, **{"from": "USD"}, to="SYP_NEW")),
                       respond(content="50 دولار = 6,000 ليرة جديدة"), respond(content="تفضل")])
    assert harness.run(["--models", "main"], llm) == 0
    _, report = results(harness)
    scenario = report["runs"]["main"]["scenarios"][0]
    assert scenario["corrections_enabled"] is True
    first, second = scenario["turns"]
    assert first["passed"], first["checks"]
    assert second["memory_messages"] == 0 and len(llm.requests[-1]) == 2, "only the system prompt and the message"

