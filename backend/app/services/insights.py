"""Insights for the financial assistant (§7.2, D8, D9): budget alerts, trend alerts and the month's top categories.

The agent's `get_insights` and the API's /summary use the same functions here, so their alerts cannot differ.
Budget alerts come from `check_budget` itself (warning from 80 %, over from 100 %). Trend alert (step 8b, decision G):
a category's spending from the first of the month to today is at least (1 + TREND_THRESHOLD) × its average over the
same number of days in each of the 3 months before; a past month is compared whole. It needs the family to have
spent something in at least 2 of those 3 months, and a category whose average is 0 gets no trend alert.
The average divides by the months of those 3 that have any spending, not by 3: a family that began 2 months ago
would otherwise get an average a third too low and false alerts (S13 on Groq). It is rounded to a whole amount,
so that the user never sees "13333.33".
The top 3 categories come with their share and the same average, so that advice needs one tool call, not two (§9.5).
"""
from calendar import monthrange
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agent.context import ToolContext
from app.db.models import Category, Expense
from app.services.budgets import budget_alerts, check_budget
from app.services.currency import to_money
from app.services.expenses import get_family
from app.services.periods import Period, month_key, parse_month, shift_month
from app.settings import get_settings

HISTORY_MONTHS = 3
MIN_HISTORY_MONTHS = 2
TOP_CATEGORIES = 3
PERCENT_STEP = Decimal("0.1")


def _first_days(year: int, month: int, days: int | None) -> Period:
    """The first `days` days of a month (the whole month for None), never past its end."""
    length = monthrange(year, month)[1]
    return Period(date(year, month, 1), date(year, month, min(days or length, length)))


def _by_category(session: Session, family_id: int, span: Period) -> dict[str, Decimal]:
    rows = session.execute(
        select(Category.name_ar, func.sum(Expense.amount_base)).join(Category)
        .where(Expense.family_id == family_id, Expense.expense_date.between(span.start, span.end))
        .group_by(Category.name_ar))
    return {name: to_money(total or 0) for name, total in rows}


def _has_spending(session: Session, family_id: int, span: Period) -> bool:
    return bool(session.scalar(select(func.count(Expense.id)).where(
        Expense.family_id == family_id, Expense.expense_date.between(span.start, span.end))))


def _percent(part: Decimal, whole: Decimal) -> Decimal | None:
    return None if whole == 0 else (part / whole * 100).quantize(PERCENT_STEP)


class _Month:
    """The month asked about, the day span compared, and the averages over that span of the months before it that
    have spending (at most 3)."""

    def __init__(self, session: Session, ctx: ToolContext, month: str | None) -> None:
        year, number = _resolve_month(ctx, month)
        self.key = month_key(year, number)
        current = (year, number) == (ctx.today.year, ctx.today.month)
        days = ctx.today.day if current else None
        self.span = _first_days(year, number, days)
        self.spent = _by_category(session, ctx.family_id, self.span)
        earlier = [shift_month(year, number, -n) for n in range(1, HISTORY_MONTHS + 1)]
        self.history_months = sum(
            _has_spending(session, ctx.family_id, _first_days(y, m, None)) for y, m in earlier)
        totals: dict[str, Decimal] = {}
        for y, m in earlier:
            for name, total in _by_category(session, ctx.family_id, _first_days(y, m, days)).items():
                totals[name] = totals.get(name, Decimal(0)) + total
        months = max(self.history_months, 1)  # with no spending at all every total is 0 anyway
        self.average = {name: to_money((total / months).quantize(Decimal(1), rounding=ROUND_HALF_UP))
                        for name, total in totals.items()}


def _resolve_month(ctx: ToolContext, month: str | None) -> tuple[int, int]:
    if not month or month == "this_month":
        return ctx.today.year, ctx.today.month
    if month == "last_month":
        return shift_month(ctx.today.year, ctx.today.month, -1)
    return parse_month(month)


def _trend_alerts(data: _Month, threshold: float) -> list[dict]:
    if data.history_months < MIN_HISTORY_MONTHS:
        return []
    factor = 1 + Decimal(str(threshold))
    alerts = []
    for name, spent in data.spent.items():
        average = data.average.get(name, Decimal(0))
        if average > 0 and spent >= factor * average:
            alerts.append({"category": name, "spent": spent, "average": average,
                           "change_percent": _percent(spent - average, average)})
    return sorted(alerts, key=lambda alert: alert["change_percent"], reverse=True)


def trend_alerts(session: Session, ctx: ToolContext, month: str | None = None,
                 threshold: float | None = None) -> list[dict]:
    """The trend alerts of a month alone (for /summary)."""
    return _trend_alerts(_Month(session, ctx, month), get_settings().trend_threshold if threshold is None else threshold)


def get_insights(session: Session, ctx: ToolContext, month: str | None = None, threshold: float | None = None) -> dict:
    """Everything the advice needs, in one result. Family level (§5)."""
    threshold = get_settings().trend_threshold if threshold is None else threshold
    data = _Month(session, ctx, month)
    total = to_money(sum(data.spent.values(), Decimal(0)))
    top = sorted(data.spent.items(), key=lambda item: item[1], reverse=True)[:TOP_CATEGORIES]
    result = {
        "month": data.key,
        "days": {"from": data.span.start.isoformat(), "to": data.span.end.isoformat()},
        "total": total,
        "currency": get_family(session, ctx).base_currency,
        "budget_alerts": budget_alerts(check_budget(session, ctx, period=data.key)["categories"]),
        "trend_alerts": _trend_alerts(data, threshold),
        "top_categories": [{"category": name, "spent": spent, "share_percent": _percent(spent, total),
                            "average_3_months": data.average.get(name, Decimal(0))} for name, spent in top],
    }
    if data.history_months < MIN_HISTORY_MONTHS:
        result["trend_note"] = f"no trend alerts: spending in {data.history_months} of the 3 previous months, 2 needed"
    return result
