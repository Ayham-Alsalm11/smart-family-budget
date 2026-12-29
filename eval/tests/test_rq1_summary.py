"""ملخص RQ1 على نتائج مصطنعة (§9.3، القرار B في الخطوة 8c): الأقسام، وmacro-F1، والتوضيح، وMcNemar."""
from eval.rq1_summary import macro_f1, mcnemar_exact, summarise, summary_markdown

COSTS = {"tokens": {"total": 100}, "requests": 1, "seconds": 2.0, "waited_s": 0.5}


def expense(item_id, model, source, exact, category="صحة", predicted="صحة", outcome="ok", features=()):
    args = {"amount": exact, "category": predicted == category, "currency": True, "date": True}
    return {"part": "expenses", "id": item_id, "model": model, "source": source, "features": list(features),
            "expected": {"category": category}, "predicted_category": predicted if outcome == "ok" else None,
            "tool_ok": outcome == "ok", "args": args, "exact": exact, "outcome": outcome, **COSTS}


def judgement(expected, strict, lenient=None, asked=False, asked_lenient=None, args=None):
    lenient = strict if lenient is None else lenient
    return {"expected": expected, "behavior_ok_strict": strict, "behavior_ok_lenient": lenient,
            "tools_strict": strict if expected == "execute" else None,
            "tools_lenient": lenient if expected == "execute" else None, "args": args or {}, "args_ok": True,
            "unexpected_writes": [], "asked_strict": asked,
            "asked_lenient": asked if asked_lenient is None else asked_lenient, "strict": strict, "lenient": lenient}


def case(item_id, model, turns, task=True, unclear="none"):
    return {"part": "tool_cases", "id": item_id, "model": model, "source": "generated_reviewed",
            "unclear_type": unclear, "turns": [{"judgement": j, "expect": e, "numbers_in_reply": n, "ungrounded": u}
                                               for j, e, n, u in turns],
            "state_ok": task, "task_strict": task, "task_lenient": task, "error": None, **COSTS}


def test_macro_f1_counts_a_failure_as_wrong():
    assert macro_f1([("a", "a"), ("b", "b")]) == 1.0
    # للفئة a: P = 1/2 وR = 1 ← 0.667؛ وللفئة b: P = 0 وR = 0 ← 0؛ وmacro = 0.333
    assert macro_f1([("a", "a"), ("b", "a")]) == 0.333
    assert macro_f1([("a", None), ("a", "a")]) == 0.667


def test_mcnemar_exact():
    assert mcnemar_exact([True] * 5, [False] * 5)["p_value"] == 0.0625
    seven = mcnemar_exact([True] * 6 + [False], [False] * 6 + [True])
    assert (seven["first_only"], seven["second_only"], seven["p_value"]) == (6, 1, 0.125)
    assert mcnemar_exact([True, False], [True, False])["p_value"] == 1.0, "no discordant pair"


def test_every_expense_number_is_split_by_source():
    items = [expense("GP1-E001", "main", "written", True), expense("GP1-E002", "main", "written", False),
             expense("G-E001", "main", "generated_reviewed", True, features=["words"]),
             expense("G-E002", "main", "generated_reviewed", False, outcome="invalid_call", features=["typo"])]
    summary = summarise(items, {"models": {"main": "m"}})
    blocks = summary["models"]["main"]["expenses"]
    assert (blocks["all"]["items"], blocks["written"]["items"], blocks["generated_reviewed"]["items"]) == (4, 2, 2)
    assert blocks["all"]["exact_accuracy"] == 0.5 and blocks["generated_reviewed"]["invalid_calls"] == 1
    assert blocks["all"]["mean_seconds"] == 1.5 and blocks["all"]["tokens_total"] == 400
    features = summary["models"]["main"]["expenses_by_feature"]
    assert features["words"]["exact_accuracy"] == 1.0 and features["typo"]["exact_accuracy"] == 0.0


def test_conversation_numbers_clarification_and_grounding():
    execute = {"behavior": "execute"}
    ask = {"behavior": "ask"}
    decline = {"behavior": "decline", "reason": "permission"}
    items = [
        case("G-C01", "main", [(judgement("execute", True, args={"0.amount": True, "0.date": False}), execute, 4, 1)]),
        case("G-C12", "main", [(judgement("ask", False, True, asked=False, asked_lenient=True), ask, 0, 0),
                               (judgement("execute", True), execute, 0, 0)], task=False, unclear="multiple_references"),
        case("G-C08", "main", [(judgement("decline", True), decline, 0, 0)]),
        case("G-C05", "main", [(judgement("execute", False, asked=True), execute, 0, 0)], task=False),
    ]
    block = summarise(items, {"models": {"main": "m"}})["models"]["main"]["tool_cases"]["all"]
    assert block["messages"] == 5 and block["task_success_strict"] == 0.5
    assert block["clarification_strict"] == {"expected_asks": 1, "asks": 1, "right_asks": 0, "precision": 0.0,
                                             "recall": 0.0}
    assert block["clarification_lenient"]["recall"] == 1.0 and block["clarification_lenient"]["precision"] == 0.5
    assert block["behavior"]["ask"] == {"messages": 1, "strict": 0.0, "lenient": 1.0}
    assert block["declines"]["permission"] == {"messages": 1, "strict": 1, "lenient": 1}
    assert block["argument_accuracy"] == 0.5 and block["grounded_share"] == 0.75
    by_type = summarise(items, {"models": {"main": "m"}})["models"]["main"]["tool_cases_by_unclear_type"]
    assert by_type["multiple_references"]["task_success_strict"] == 0.0 and by_type["none"]["conversations"] == 3


def test_paired_comparison_and_markdown():
    items = [expense(f"E{n}", "main", "written", True) for n in range(5)]
    items += [expense(f"E{n}", "small", "written", False) for n in range(5)]
    items.append(expense("E9", "main", "written", True))  # لم ينهِه النموذج small أبداً: ليس زوجاً
    config = {"run_id": "rq1_x", "today": "2026-12-12", "reasoning_effort": "low",
              "models": {"main": "openai/gpt-oss-120b", "small": "openai/gpt-oss-20b"},
              "agent_check": {"warning": "backend/app differs"}}
    summary = summarise(items, config)
    row = summary["comparison"]["expenses.exact"]["all"]
    assert (row["pairs"], row["first_only"], row["difference"], row["p_value"]) == (5, 5, 1.0, 0.0625)
    assert summary["comparison"]["expenses.exact"]["generated_reviewed"]["pairs"] == 0
    text = summary_markdown(config, summary)
    assert "**WARNING: backend/app differs**" in text and "| expenses.exact | all | 5 | 1.0 | 5 | 0 | 0.0625 |" in text
    assert "| All four (exact) | 1.0 | 1.0 | – |" in text
