"""أهداف الادخار (§7.2، القرار F في الخطوة 8b): الصلاحيات، والتحويل، والمواعيد، والتقدم، وربط المصاريف."""
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

from app.db.models import Expense, SavingsGoal
from app.services import expenses, goals
from app.services.errors import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.tools.dispatch import ToolDeps, dispatch

from conftest import TODAY, ctx_for, make_family, make_member

SAVINGS = "ادخار"


def create(session, ctx, name="براد", target=3_000_000, deadline="2027-03", **extra):
    return goals.create_goal(session, ctx, name=name, target_amount=target, deadline=deadline, **extra)


def save(session, ctx, amount, goal_id=None, category=SAVINGS):
    return expenses.add_expense(session, ctx, amount=amount, category=category, goal_id=goal_id)["id"]


def add_by_tool(session, ctx, **arguments):
    return dispatch("add_expense", arguments, ctx, ToolDeps(session))


# ---------- الإنشاء ----------

def test_only_a_manager_creates_or_cancels(session, manager_ctx, member_ctx):
    with pytest.raises(ForbiddenError):
        create(session, member_ctx)
    goal = create(session, manager_ctx)
    with pytest.raises(ForbiddenError):
        goals.cancel_goal(session, member_ctx, goal["id"])
    assert goals.check_goals(session, member_ctx)["goals"][0]["name"] == "براد", "members see goals"


def test_the_target_is_converted_to_the_base_currency(session, manager_ctx):
    """عائلة الاختبار تحسب بالليرة القديمة، والدولار عندها 110 ليرات جديدة."""
    assert create(session, manager_ctx, "سيارة", 100, currency="USD")["target"] == Decimal("1100000.00")
    assert create(session, manager_ctx, "رحلة", 5000, currency="SYP_NEW")["target"] == Decimal("500000.00")
    assert create(session, manager_ctx, "عرس", 70000)["target"] == Decimal("70000.00")


@pytest.mark.parametrize("target", [0, -5, "abc", 0.001])
def test_the_target_must_be_above_zero(session, manager_ctx, target):
    with pytest.raises(ValidationError):
        create(session, manager_ctx, target=target)


@pytest.mark.parametrize("deadline, day", [("2027-03", "2027-03-31"), ("2027-02", "2027-02-28"),
                                           ("2026-11", "2026-11-30"), ("2026-12-15", "2026-12-15")])
def test_deadline_as_a_day_or_a_month(session, manager_ctx, deadline, day):
    assert create(session, manager_ctx, deadline=deadline)["deadline"] == day


@pytest.mark.parametrize("deadline", [TODAY.isoformat(), "2026-11-03", "2026-10", "2027-13", "next year", "03/2027"])
def test_deadline_must_be_valid_and_after_today(session, manager_ctx, deadline):
    with pytest.raises(ValidationError):
        create(session, manager_ctx, deadline=deadline)


def test_the_name_is_unique_among_active_goals_after_normalisation(session, manager_ctx):
    first = create(session, manager_ctx, "البرّاد")
    for same in ("البراد", " البرّاد ", "البرَّاد"):
        with pytest.raises(ConflictError):
            create(session, manager_ctx, same)
    goals.cancel_goal(session, manager_ctx, first["id"])
    assert create(session, manager_ctx, "البراد")["status"] == "active", "a cancelled goal frees its name"


def test_another_family_may_use_the_same_name(session, manager_ctx):
    create(session, manager_ctx, "براد")
    other = ctx_for(make_member(session, make_family(session), "boss2", "manager"))
    assert create(session, other, "براد")["name"] == "براد"


# ---------- التقدم ----------

def test_progress_of_a_goal(session, manager_ctx):
    goal = create(session, manager_ctx)
    save(session, manager_ctx, 200_000, goal["id"])
    save(session, manager_ctx, 100_000, goal["id"])
    save(session, manager_ctx, 50_000)  # ادخار، لكنه غير مرتبط
    (shown,) = goals.check_goals(session, manager_ctx, "براد")["goals"]
    assert (shown["saved"], shown["remaining"], shown["target"]) == (300_000, 2_700_000, 3_000_000)
    assert shown["months_left"] == 5, "November to March, both counted"
    assert shown["required_per_month"] == Decimal("540000.00")
    assert not shown["reached"] and shown["status"] == "active" and shown["currency"] == "SYP_OLD"


def test_months_left_from_december_to_march_is_four(session, manager_ctx):
    goal = create(session, manager_ctx)
    december = ctx_for_day(manager_ctx, date(2026, 12, 31))
    assert goals.check_goals(session, december)["goals"][0]["months_left"] == 4
    assert goals.check_goals(session, december)["goals"][0]["id"] == goal["id"]


def ctx_for_day(ctx, day):
    from dataclasses import replace
    return replace(ctx, today=day)


def _created_on(session, goal_id, day):
    row = session.get(SavingsGoal, goal_id)
    row.created_at = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
    session.commit()


def test_on_track_compares_with_the_share_of_time_gone(session, manager_ctx):
    """أُنشئ في 1 تشرين الثاني، والموعد 11 تشرين الثاني، واليوم 4 تشرين الثاني: مضت 3 أيام من 10، فالمطلوب 30 % من
    1,000.
    """
    goal = create(session, manager_ctx, target=1000, deadline="2026-11-11")
    _created_on(session, goal["id"], date(2026, 11, 1))
    save(session, manager_ctx, 299, goal["id"])
    assert not goals.check_goals(session, manager_ctx)["goals"][0]["on_track"]
    save(session, manager_ctx, 1, goal["id"])
    assert goals.check_goals(session, manager_ctx)["goals"][0]["on_track"]


def test_reached_does_not_change_the_status(session, manager_ctx):
    goal = create(session, manager_ctx, target=1000)
    save(session, manager_ctx, 1200, goal["id"])
    shown = goals.check_goals(session, manager_ctx)["goals"][0]
    assert shown["reached"] and shown["on_track"] and shown["remaining"] == 0
    assert session.get(SavingsGoal, goal["id"]).status == "active"


def test_a_passed_deadline(session, manager_ctx):
    goal = create(session, manager_ctx, target=1000, deadline="2026-11-20")
    save(session, manager_ctx, 100, goal["id"])
    later = ctx_for_day(manager_ctx, date(2026, 12, 2))
    shown = goals.check_goals(session, later)["goals"][0]
    assert (shown["months_left"], shown["required_per_month"], shown["on_track"]) == (0, None, False)
    assert shown["remaining"] == 900


def test_check_by_an_unknown_name(session, manager_ctx):
    create(session, manager_ctx)
    with pytest.raises(NotFoundError):
        goals.check_goals(session, manager_ctx, "سيارة")


# ---------- ربط المصاريف ----------

def test_a_savings_expense_joins_the_only_active_goal(session, member_ctx, manager_ctx):
    goal = create(session, manager_ctx)
    result = add_by_tool(session, member_ctx, amount=200000, category=SAVINGS, description="عالبراد")
    assert result.ok
    assert session.get(Expense, result.data["expense"]["id"]).goal_id == goal["id"]
    assert result.data["goal"] == {"name": "براد", "saved": 200000, "target": 3000000, "remaining": 2800000}


def test_with_two_active_goals_an_unnamed_saving_joins_none(session, manager_ctx):
    create(session, manager_ctx, "براد")
    create(session, manager_ctx, "سيارة")
    result = add_by_tool(session, manager_ctx, amount=200000, category=SAVINGS)
    assert result.ok and "goal" not in result.data
    assert session.get(Expense, result.data["expense"]["id"]).goal_id is None


def test_another_category_never_joins_a_goal(session, manager_ctx):
    create(session, manager_ctx)
    result = add_by_tool(session, manager_ctx, amount=5000, category="أكل وشرب")
    assert result.ok and "goal" not in result.data


def test_a_cancelled_goal_takes_no_more_savings(session, manager_ctx):
    goal = create(session, manager_ctx)
    goals.cancel_goal(session, manager_ctx, goal["id"])
    result = add_by_tool(session, manager_ctx, amount=1000, category=SAVINGS)
    assert result.ok and "goal" not in result.data


@pytest.mark.parametrize("written", ["البراد", "البرّاد", "  البرَّاد ", "البراد!"])
def test_goal_name_matches_after_normalisation(session, manager_ctx, written):
    create(session, manager_ctx, "البرّاد")
    create(session, manager_ctx, "سيارة")
    result = add_by_tool(session, manager_ctx, amount=1000, category=SAVINGS, goal_name=written)
    assert result.ok and result.data["goal"]["name"] == "البرّاد"


def test_an_unknown_goal_name_is_not_found(session, manager_ctx):
    create(session, manager_ctx)
    result = add_by_tool(session, manager_ctx, amount=1000, category=SAVINGS, goal_name="سيارة")
    assert result.code == "not_found"
    assert session.query(Expense).count() == 0


# ---------- الإلغاء ----------

def test_cancel_keeps_everything(session, manager_ctx):
    goal = create(session, manager_ctx)
    expense = save(session, manager_ctx, 1000, goal["id"])
    assert goals.cancel_goal(session, manager_ctx, goal["id"])["status"] == "cancelled"
    assert session.get(SavingsGoal, goal["id"]) is not None and session.get(Expense, expense).goal_id == goal["id"]
    assert goals.check_goals(session, manager_ctx)["goals"] == [], "only active goals are checked"
    assert [g["status"] for g in goals.list_goals(session, manager_ctx)["goals"]] == ["cancelled"]
    with pytest.raises(ConflictError):
        goals.cancel_goal(session, manager_ctx, goal["id"])


def test_cancel_a_goal_of_another_family_is_not_found(session, manager_ctx):
    other = ctx_for(make_member(session, make_family(session), "boss2", "manager"))
    goal = create(session, other)
    with pytest.raises(NotFoundError):
        goals.cancel_goal(session, manager_ctx, goal["id"])
    with pytest.raises(NotFoundError):
        goals.cancel_goal(session, manager_ctx, 9999)


def test_list_puts_active_goals_first(session, manager_ctx):
    first = create(session, manager_ctx, "براد")
    create(session, manager_ctx, "سيارة")
    goals.cancel_goal(session, manager_ctx, first["id"])
    assert [g["name"] for g in goals.list_goals(session, manager_ctx)["goals"]] == ["سيارة", "براد"]
