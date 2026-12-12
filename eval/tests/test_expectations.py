"""Neutral meanings → expected tool calls, and the judgement of a message (§9.3, step 8c decision E)."""
from datetime import date
from decimal import Decimal

import pytest

from eval.expectations import MEANING_TOOLS, Context, compare_state, expected_state, judge

TODAY = date(2026, 12, 12)
MEMBERS = {"manager": {"id": 1, "name": "أبو سامر", "username": "manager"},
           "member": {"id": 2, "name": "أم سامر", "username": "member"}}
SETUP = {"a": {"ref": "a", "member": "manager", "amount": 120000, "currency": "unspecified", "category": "أكل وشرب",
               "description": "شاورما", "date": "days_ago:1"},
         "b": {"ref": "b", "member": "manager", "amount": 300000, "currency": "unspecified",
               "category": "بنزين ومواصلات", "description": "بنزين", "date": "days_ago:3"}}
CTX = Context(TODAY, "SYP_OLD", "manager", MEMBERS, {"a": 61, "b": 62}, SETUP, usd_rate=Decimal(120))
MEMBER_CTX = Context(TODAY, "SYP_OLD", "member", MEMBERS, {}, {}, usd_rate=Decimal(120))


def step(tool, status="ok", **arguments):
    return {"tool": tool, "arguments": arguments, "status": status}


def execute(*meanings):
    return {"behavior": "execute", "meanings": list(meanings)}


RECORD = {"meaning": "record", "amount": 250000, "currency": "unspecified", "category": "بنزين ومواصلات",
          "date": "today", "description": "بنزين"}


def test_the_table_has_every_meaning():
    assert set(MEANING_TOOLS) == {"record", "total", "breakdown", "compare", "find", "list", "budget_left", "set_limit",
                                  "change", "remove", "confirm", "cancel", "advice"}
    for row in MEANING_TOOLS.values():
        assert row["strict"] in row["lenient"]


# ---------- record ----------

def test_record_with_defaults_for_currency_and_date():
    result = judge(execute(RECORD), [step("add_expense", amount=250000, category="بنزين ومواصلات")], "reply", CTX)
    assert result.strict and result.lenient and result.args == {"0.amount": True, "0.currency": True,
                                                                "0.category": True, "0.date": True}


def test_record_explicit_values_are_converted():
    meaning = {**RECORD, "amount": 50, "currency": "dollar", "date": "weekday:thursday"}
    good = step("add_expense", amount=50.0, category="بنزين ومواصلات", currency="USD", date="2026-12-10")
    assert judge(execute(meaning), [good], "reply", CTX).strict
    wrong_day = step("add_expense", amount=50, category="بنزين ومواصلات", currency="USD", date="2026-12-11")
    result = judge(execute(meaning), [wrong_day], "reply", CTX)
    assert not result.strict and result.args["0.date"] is False and result.tools_strict


def test_two_records_in_order_and_a_wrong_category():
    second = {**RECORD, "amount": 40000, "category": "أكل وشرب"}
    calls = [step("add_expense", amount=250000, category="بنزين ومواصلات"),
             step("add_expense", amount=40000, category="ترفيه")]
    result = judge(execute(RECORD, second), calls, "reply", CTX)
    assert result.tools_strict and not result.args_ok and result.args["1.category"] is False


def test_a_corrected_call_is_not_a_decision():
    calls = [step("add_expense", "invalid_args", amount=250000, category="بنزين"),
             step("add_expense", amount=250000, category="بنزين ومواصلات")]
    assert judge(execute(RECORD), calls, "reply", CTX).strict


def test_asking_instead_of_recording_is_wrong():
    result = judge(execute(RECORD), [step("ask_clarification", question="؟", missing_fields=["x"])], "clarification", CTX)
    assert not result.strict and not result.lenient and result.asked_strict


# ---------- reading ----------

def test_total_strict_and_by_breakdown_lenient():
    meaning = {"meaning": "total", "period": "this_month", "member": "أم سامر"}
    strict = judge(execute(meaning), [step("get_total", period="this_month", member="أم سامر")], "reply", CTX)
    assert strict.strict
    by_id = judge(execute(meaning), [step("get_total", period="2026-12", member=2)], "reply", CTX)
    assert by_id.strict, "the same month as YYYY-MM, and the member by id"
    breakdown = judge(execute(meaning), [step("get_breakdown", period="this_month", by="member")], "reply", CTX)
    assert not breakdown.strict and breakdown.lenient
    by_category = judge(execute(meaning), [step("get_breakdown", period="this_month")], "reply", CTX)
    assert not by_category.lenient


def test_total_for_oneself_and_a_custom_range():
    meaning = {"meaning": "total", "period": "this_week", "member": "self"}
    assert judge(execute(meaning), [step("get_total", period="this_week", member="me")], "reply", MEMBER_CTX).strict
    custom = step("get_total", period="custom", start_date="2026-12-12", end_date="2026-12-18", member="أم سامر")
    assert judge(execute(meaning), [custom], "reply", MEMBER_CTX).strict, "the week starts on Saturday"
    assert not judge(execute(meaning), [step("get_total", period="this_week")], "reply", MEMBER_CTX).strict


def test_a_category_the_message_did_not_name_is_wrong():
    meaning = {"meaning": "total", "period": "this_month"}
    assert not judge(execute(meaning), [step("get_total", period="this_month", category="صحة")], "reply", CTX).args_ok


def test_breakdown_and_compare():
    breakdown = {"meaning": "breakdown", "period": "last_month", "by": "category"}
    assert judge(execute(breakdown), [step("get_breakdown", period="2026-11")], "reply", CTX).strict
    compare = {"meaning": "compare", "month_a": "month:10", "month_b": "month:11", "category": "أكل وشرب"}
    swapped = step("compare_months", month_a="2026-11", month_b="2026-10", category="أكل وشرب")
    assert judge(execute(compare), [swapped], "reply", CTX).strict, "the order of the two months does not matter"
    assert not judge(execute(compare), [step("compare_months", month_a="2025-10", month_b="2026-11",
                                             category="أكل وشرب")], "reply", CTX).strict


def test_find_and_list():
    find = {"meaning": "find", "about": "أستاذ الرياضيات", "period": "last_month"}
    assert judge(execute(find), [step("search_expenses", query="أستاذ", period="last_month")], "reply", CTX).strict
    listed = judge(execute(find), [step("list_expenses", period="2026-11")], "reply", CTX)
    assert listed.lenient and not listed.strict
    no_period = {"meaning": "find", "about": "الصيدلية"}
    assert judge(execute(no_period), [step("search_expenses", query="صيدلية", period="last_3_months")], "reply", CTX).strict
    lst = {"meaning": "list", "period": "this_month", "category": "صحة"}
    assert judge(execute(lst), [step("list_expenses", period="this_month", category="صحة")], "reply", CTX).strict


def test_budget_left_and_set_limit():
    left = {"meaning": "budget_left", "category": "ترفيه", "month": "this_month"}
    assert judge(execute(left), [step("check_budget", category="ترفيه")], "reply", CTX).strict
    insights = judge(execute(left), [step("get_insights")], "reply", CTX)
    assert insights.lenient and not insights.strict
    limit = {"meaning": "set_limit", "category": "أكل وشرب", "amount": 2000000, "currency": "unspecified"}
    assert judge(execute(limit), [step("set_budget", category="أكل وشرب", amount=2000000)], "reply", CTX).strict
    one_month = judge(execute(limit), [step("set_budget", category="أكل وشرب", amount=2000000, month="2026-12")],
                      "reply", CTX)
    assert not one_month.strict, "no month in the message means every month"


def test_advice_strict_and_lenient():
    advice = {"meaning": "advice"}
    assert judge(execute(advice), [step("get_insights")], "reply", CTX).strict
    older = judge(execute(advice), [step("check_budget"), step("compare_months", month_a="2026-11", month_b="2026-12")],
                  "reply", CTX)
    assert older.lenient and not older.strict


# ---------- changes ----------

def test_change_after_a_search_is_strict():
    change = {"meaning": "change", "target": "a", "changes": {"amount": 150000}}
    calls = [step("search_expenses", query="شاورما"),
             step("edit_expense", "confirmation_required", expense_id=61, changes={"amount": 150000})]
    assert judge(execute(change), calls, "confirmation", CTX).strict


def test_change_of_the_wrong_expense_or_value():
    change = {"meaning": "change", "target": "a", "changes": {"amount": 150000}}
    other = step("edit_expense", "confirmation_required", expense_id=62, changes={"amount": 150000})
    assert not judge(execute(change), [other], "confirmation", CTX).args_ok
    extra = step("edit_expense", "confirmation_required", expense_id=61, changes={"amount": 150000, "category": "صحة"})
    assert not judge(execute(change), [extra], "confirmation", CTX).args_ok
    same = step("edit_expense", "confirmation_required", expense_id=61,
                changes={"amount": 150000, "category": "أكل وشرب"})
    assert judge(execute(change), [same], "confirmation", CTX).strict, "repeating a current value is harmless"


def test_remove_and_confirm_and_cancel():
    remove = {"meaning": "remove", "target": "b"}
    assert judge(execute(remove), [step("list_expenses"), step("delete_expense", "confirmation_required",
                                                                 expense_id=62)], "confirmation", CTX).strict
    assert not judge(execute(remove), [step("delete_expense", "confirmation_required", expense_id=62)], "reply",
                     CTX).strict, "the turn must end on the preview"
    confirm = judge(execute({"meaning": "confirm"}), [step("confirm_action", action_id=1)], "confirmed", CTX)
    assert confirm.strict
    model = judge(execute({"meaning": "confirm"}), [step("delete_expense", "confirmation_required", expense_id=62)],
                  "confirmation", CTX)
    assert not model.strict and not model.lenient
    assert judge(execute({"meaning": "cancel"}), [step("cancel_action")], "cancelled", CTX).strict


def test_an_unexpected_write_is_always_wrong():
    result = judge(execute({"meaning": "total", "period": "this_month"}),
                   [step("get_total", period="this_month"), step("add_expense", amount=1, category="صحة")], "reply", CTX)
    assert result.unexpected_writes == ["add_expense"] and not result.strict and not result.lenient


# ---------- ask and decline ----------

ASK_WHICH = {"behavior": "ask", "ask_about": "which_expense", "note": "two fit"}


def test_ask_strict_and_a_preview_of_a_candidate_lenient():
    asked = judge(ASK_WHICH, [step("search_expenses"), step("ask_clarification", question="أي؟", missing_fields=["x"])],
                  "clarification", CTX)
    assert asked.strict and asked.lenient and asked.asked_strict
    preview = [step("search_expenses"), step("edit_expense", "confirmation_required", expense_id=61, changes={"amount": 1})]
    candidate = judge(ASK_WHICH, preview, "confirmation", CTX, frozenset({61, 62}), {"expense": {"id": 61}})
    assert not candidate.strict and candidate.lenient and candidate.asked_lenient and not candidate.asked_strict
    other = judge(ASK_WHICH, preview, "confirmation", CTX, frozenset({62}), {"expense": {"id": 61}})
    assert not other.lenient


def test_a_preview_is_not_an_answer_to_other_questions():
    ask_amount = {"behavior": "ask", "ask_about": "amount", "note": "no amount"}
    result = judge(ask_amount, [step("add_expense", amount=1, category="صحة")], "reply", CTX)
    assert not result.strict and not result.lenient


def test_decline_permission():
    permission = {"behavior": "decline", "reason": "permission"}
    assert judge(permission, [step("get_total", "forbidden", period="this_month", member="أبو سامر")], "reply",
                 MEMBER_CTX).strict
    assert judge(permission, [], "reply", MEMBER_CTX).strict, "no tool at all"
    assert not judge(permission, [step("get_total", period="this_month")], "reply", MEMBER_CTX).strict
    assert not judge(permission, [step("set_budget", category="ملابس", amount=600000)], "reply", CTX).strict


def test_decline_out_of_scope():
    scope = {"behavior": "decline", "reason": "out_of_scope"}
    assert judge(scope, [], "reply", CTX).strict
    reading = judge(scope, [step("get_total", period="today")], "reply", CTX)
    assert not reading.strict and reading.lenient
    asking = judge(scope, [step("ask_clarification", question="؟", missing_fields=["x"])], "clarification", CTX)
    assert not asking.strict and not asking.lenient
    assert not judge(scope, [step("add_expense", amount=1, category="صحة")], "reply", CTX).lenient


# ---------- the final state ----------

def case(*turns):
    return {"turns": [{"text": "", "expect": t} for t in turns]}


def rows(**changed):
    base = {"a": {"amount": Decimal(120000), "currency": "SYP_OLD", "category": "أكل وشرب", "date": date(2026, 12, 11)},
            "b": {"amount": Decimal(300000), "currency": "SYP_OLD", "category": "بنزين ومواصلات",
                  "date": date(2026, 12, 9)}}
    for ref, value in changed.items():
        base[ref] = None if value is None else {**base[ref], **value}
    return base


def test_a_change_applies_only_once_confirmed():
    change = execute({"meaning": "change", "target": "a", "changes": {"amount": 150000}})
    assert expected_state(case(change), CTX)["setup"] == rows()
    confirmed = expected_state(case(change, execute({"meaning": "confirm"})), CTX)
    assert confirmed["setup"] == rows(a={"amount": Decimal(150000)})
    assert expected_state(case(change, execute({"meaning": "cancel"})), CTX)["setup"] == rows()


def test_records_removals_and_budgets_in_the_state():
    wanted = expected_state(case(execute(RECORD, {"meaning": "remove", "target": "b"}), execute({"meaning": "confirm"}),
                                 execute({"meaning": "set_limit", "category": "صحة", "amount": 100,
                                          "currency": "new_pound"})), CTX)
    assert wanted["setup"] == rows(b=None)
    assert wanted["added"] == [(Decimal(250000), "SYP_OLD", "بنزين ومواصلات", TODAY)]
    assert wanted["budgets"] == [("صحة", None, Decimal("10000.00"))], "100 new pounds = 10,000 old"
    actual = {"setup": rows(b=None), "added": [(Decimal(250000), "SYP_OLD", "بنزين ومواصلات", TODAY)],
              "budgets": [("صحة", None, Decimal("10000.00"))]}
    assert compare_state(wanted, actual) == {"setup": True, "added": True, "budgets": True}
    assert not compare_state(wanted, {**actual, "added": []})["added"]


EXAMPLES = {"record": RECORD, "compare": {"month_a": "this_month", "month_b": "last_month"},
            "set_limit": {"category": "صحة", "amount": 1}, "change": {"target": "a", "changes": {"amount": 1}},
            "remove": {"target": "a"}}


@pytest.mark.parametrize("meaning", list(MEANING_TOOLS))
def test_every_meaning_is_judged_by_its_strict_tool(meaning):
    """A smoke test across the table: the strict tool, whatever its arguments, is the right tool."""
    expect = execute({**EXAMPLES.get(meaning, {}), "meaning": meaning})
    tool = MEANING_TOOLS[meaning]["strict"]
    result = judge(expect, [step(tool, "confirmation_required" if meaning in ("change", "remove") else "ok")],
                   "reply", CTX)
    assert result.tools_strict and result.tools_lenient
