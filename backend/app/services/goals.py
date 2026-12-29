"""أهداف الادخار (§7.2، D8): الإنشاء والإلغاء (للمسؤولين)، والتقدم (للجميع)، وربط مصروف «ادخار» بهدف.

يُحسب التقدم عند كل قراءة ولا يغيّر حالة الهدف أبداً: الهدف الذي بلغ مبلغه يبقى `active` حتى يلغيه المسؤول.

التعريفات (الخطوة 8b، القرار F):
- saved = مجموع `amount_base` لمصاريف «ادخار» المرتبطة بالهدف؛ وremaining = max(0, target − saved).
- months_left = الأشهر من الشهر الحالي إلى شهر الموعد النهائي، وكلاهما محسوب (من كانون الأول إلى آذار = 4)، و0 بعد
  مرور الموعد؛ وrequired_per_month = remaining ÷ months_left، أو None إذا كانت months_left تساوي 0.
- on_track: saved ≥ target × (الأيام من الإنشاء إلى اليوم ÷ الأيام من الإنشاء إلى الموعد النهائي).
- reached: saved ≥ target.

تُقارن الأسماء بعد `textnorm.normalise`، فيكون «البراد» و«البرّاد» الهدف نفسه.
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
    """YYYY-MM-DD، أو YYYY-MM بمعنى آخر يوم من ذلك الشهر."""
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
    """هدف نشط في العائلة باسمه، والمقارنة بعد التطبيع."""
    wanted = normalise(name or "")
    for goal in _active_goals(session, ctx):
        if normalise(goal.name) == wanted:
            return goal
    raise NotFoundError(f"no active savings goal named {name!r}")


def goal_for_expense(session: Session, ctx: ToolContext, category: str, goal_name: str | None) -> SavingsGoal | None:
    """الهدف الذي يذهب إليه مصروف جديد. الهدف المسمّى يجب أن يكون موجوداً. ومن دون اسم ينضم مصروف «ادخار» إلى الهدف
    النشط الوحيد في العائلة، وإذا كان هناك هدفان أو أكثر لا ينضم إلى أي منها، لأن التخمين قد يضع المال في الهدف
    الخاطئ.
    """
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
    """تقدم الهدف محسوباً بالتعريفات أعلاه: target وsaved وremaining وdeadline وmonths_left وrequired_per_month
    وon_track وreached، بالعملة الأساسية للعائلة.
    """
    target = goal.target_amount
    saved = _saved(session, goal)
    remaining = max(Decimal(0), target - saved)
    months_left = _months_left(ctx.today, goal.deadline)
    # يوم الإنشاء من الساعة الحقيقية، بينما قد يكون `today` هو AGENT_TODAY، لذلك تُحصر نسبة الزمن المنقضي بين 0 و1.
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
    """ما تعيده add_expense عن الهدف الذي ذهب إليه المصروف."""
    return {key: goal_progress[key] for key in ("name", "saved", "target", "remaining")}


def create_goal(session: Session, ctx: ToolContext, *, name: str | None, target_amount: object,
                deadline: object, currency: str | None = None) -> dict:
    """للمسؤولين فقط (§5). يُخزَّن مبلغ الهدف بالعملة الأساسية، ويُحوَّل كما في set_budget."""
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
    """هدف نشط واحد بالاسم، أو كل الأهداف النشطة. على مستوى العائلة (§5): يرى الأعضاء الأهداف أيضاً."""
    goals = [find_goal(session, ctx, name)] if name else _active_goals(session, ctx)
    return {"goals": [progress(session, ctx, goal) for goal in goals]}


def list_goals(session: Session, ctx: ToolContext) -> dict:
    """كل أهداف العائلة مع تقدمها، والنشطة أولاً (من أجل GET /goals)."""
    goals = session.scalars(select(SavingsGoal).where(SavingsGoal.family_id == ctx.family_id)
                            .order_by(SavingsGoal.status != "active", SavingsGoal.id)).all()
    return {"goals": [progress(session, ctx, goal) for goal in goals]}


def cancel_goal(session: Session, ctx: ToolContext, goal_id: int) -> dict:
    """للمسؤولين فقط. لا يُحذف شيء: تصير الحالة `cancelled`، وتبقى المصاريف المرتبطة كما هي."""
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
