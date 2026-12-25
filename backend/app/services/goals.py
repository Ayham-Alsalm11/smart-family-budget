"""Savings goals (§7.2, D8): create and cancel (managers), progress (everyone), and linking a "ادخار" expense.

Progress is computed on every read and never changes the goal's status: a goal that reached its target stays
`active` until a manager cancels it. Definitions (step 8b, decision F):
- saved = the sum of `amount_base` of the "ادخار" expenses linked to the goal; remaining = max(0, target − saved).
- months_left = the months from the current month to the deadline's month, both counted (December to March = 4),
  and 0 once the deadline has passed; required_per_month = remaining ÷ months_left, or None when months_left is 0.
- on_track: saved ≥ target × (days from creation to today ÷ days from creation to the deadline).
- reached: saved ≥ target.
Names are compared after `textnorm.normalise`, so "البراد" and "البرّاد" are the same goal.
"""
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agent.context import ToolContext
from app.db.categories import SAVINGS_CATEGORY
from app.db.models import Category, Expense, SavingsGoal
from app.services.currency import parse_amount, to_base, to_money, validate_currency
from app.services.errors import ConflictError, ForbiddenError, MissingFieldsError, NotFoundError, ValidationError
from app.services.expenses import get_family
from app.services.periods import month_period, parse_date, parse_month
from app.textnorm import normalise

MAX_NAME = 100  # savings_goals.name


def parse_deadline(value: object) -> date:
    """YYYY-MM-DD, or YYYY-MM meaning the last day of that month."""
    if isinstance(value, date):
        return value
    if isinstance(value, str) and len(value.strip()) == 7:
        return month_period(*parse_month(value.strip())).end
    try:
        return parse_date(value.strip() if isinstance(value, str) else value, "deadline")
    except ValidationError:
        raise ValidationError(f"invalid deadline {value!r}: expected YYYY-MM-DD or YYYY-MM", ["deadline"]) from None


def _active_goals(session: Session, ctx: ToolContext) -> list[SavingsGoal]:
    return list(session.scalars(select(SavingsGoal).where(
        SavingsGoal.family_id == ctx.family_id, SavingsGoal.status == "active").order_by(SavingsGoal.id)))


def find_goal(session: Session, ctx: ToolContext, name: str) -> SavingsGoal:
    """An active goal of the family by its name, compared after normalisation."""
    wanted = normalise(name or "")
    for goal in _active_goals(session, ctx):
        if normalise(goal.name) == wanted:
            return goal
    raise NotFoundError(f"no active savings goal named {name!r}")


def goal_for_expense(session: Session, ctx: ToolContext, category: str, goal_name: str | None) -> SavingsGoal | None:
    """The goal a new expense goes to. A named goal must exist. Without a name, a "ادخار" expense joins the family's
    only active goal; with two or more, it joins none, because guessing would put money in the wrong goal."""
    if goal_name:
        return find_goal(session, ctx, goal_name)
    if category != SAVINGS_CATEGORY:
        return None
    goals = _active_goals(session, ctx)
    return goals[0] if len(goals) == 1 else None


def _months_left(today: date, deadline: date) -> int:
    if deadline < today:
        return 0
    return (deadline.year * 12 + deadline.month) - (today.year * 12 + today.month) + 1


def _saved(session: Session, goal: SavingsGoal) -> Decimal:
    total = session.scalar(
        select(func.sum(Expense.amount_base)).join(Category)
        .where(Expense.goal_id == goal.id, Expense.family_id == goal.family_id, Category.name_ar == SAVINGS_CATEGORY))
    return to_money(total or 0)


def progress(session: Session, ctx: ToolContext, goal: SavingsGoal) -> dict:
    """The goal's progress as computed by the definitions above: target, saved, remaining, deadline, months_left,
    required_per_month, on_track and reached, in the family's base currency."""
    target = goal.target_amount
    saved = _saved(session, goal)
    remaining = max(Decimal(0), target - saved)
    months_left = _months_left(ctx.today, goal.deadline)
    # The creation day is the real clock's, while `today` may be AGENT_TODAY; the share of time gone is kept in [0, 1].
    created = goal.created_at.date()
    span = (goal.deadline - created).days
    elapsed = 1.0 if span <= 0 else min(1.0, max(0.0, (ctx.today - created).days / span))
    return {
        "id": goal.id, "name": goal.name, "status": goal.status, "target": target, "saved": saved,
        "remaining": to_money(remaining), "deadline": goal.deadline.isoformat(), "months_left": months_left,
        "required_per_month": to_money(remaining / months_left) if months_left else None,
        "on_track": saved >= target * Decimal(str(elapsed)), "reached": saved >= target,
        "currency": get_family(session, ctx).base_currency,
    }


def brief(goal_progress: dict) -> dict:
    """What add_expense returns about the goal an expense went to."""
    return {key: goal_progress[key] for key in ("name", "saved", "target", "remaining")}


def create_goal(session: Session, ctx: ToolContext, *, name: str | None, target_amount: object,
                deadline: object, currency: str | None = None) -> dict:
    """Managers only (§5). The target is stored in the base currency, converted as in set_budget."""
    if not ctx.is_manager:
        raise ForbiddenError("only a manager can create savings goals")
    missing = [field for field, value in (("name", name), ("target_amount", target_amount), ("deadline", deadline))
               if value is None or (isinstance(value, str) and not value.strip())]
    if missing:
        raise MissingFieldsError(missing)
    name = name.strip()
    if len(name) > MAX_NAME:
        raise ValidationError(f"the name has more than {MAX_NAME} characters", ["name"])
    family = get_family(session, ctx)
    target, _rate = to_base(parse_amount(target_amount, "target_amount"),
                            validate_currency(currency or family.base_currency), family)
    if target <= 0:
        raise ValidationError("target_amount is too small in the base currency", ["target_amount"])
    day = parse_deadline(deadline)
    if day <= ctx.today:
        raise ValidationError(f"the deadline {day.isoformat()} must be after today ({ctx.today.isoformat()})",
                              ["deadline"])
    if any(normalise(goal.name) == normalise(name) for goal in _active_goals(session, ctx)):
        raise ConflictError(f"an active savings goal named {name!r} already exists")
    goal = SavingsGoal(family_id=family.id, name=name, target_amount=target, deadline=day, status="active",
                       created_by=ctx.member_id)
    session.add(goal)
    session.commit()
    return progress(session, ctx, goal)


def check_goals(session: Session, ctx: ToolContext, name: str | None = None) -> dict:
    """One active goal by name, or every active goal. Family level (§5): members see goals too."""
    goals = [find_goal(session, ctx, name)] if name else _active_goals(session, ctx)
    return {"goals": [progress(session, ctx, goal) for goal in goals]}


def list_goals(session: Session, ctx: ToolContext) -> dict:
    """Every goal of the family with its progress, active ones first (for GET /goals)."""
    goals = session.scalars(select(SavingsGoal).where(SavingsGoal.family_id == ctx.family_id)
                            .order_by(SavingsGoal.status != "active", SavingsGoal.id)).all()
    return {"goals": [progress(session, ctx, goal) for goal in goals]}


def cancel_goal(session: Session, ctx: ToolContext, goal_id: int) -> dict:
    """Managers only. Nothing is deleted: the status becomes `cancelled`, and linked expenses stay as they are."""
    if not ctx.is_manager:
        raise ForbiddenError("only a manager can cancel savings goals")
    goal = session.get(SavingsGoal, goal_id)
    if goal is None or goal.family_id != ctx.family_id:
        raise NotFoundError(f"savings goal #{goal_id} not found")
    if goal.status != "active":
        raise ConflictError(f"savings goal #{goal_id} is already {goal.status}")
    goal.status = "cancelled"
    session.commit()
    return progress(session, ctx, goal)
