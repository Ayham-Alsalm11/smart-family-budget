"""تحليلات المساعد المالي (§7.2، D8، D9): تنبيهات الميزانية، وتنبيهات الاتجاه، وأعلى فئات الشهر.

تستعمل الأداة `get_insights` والمسار /summary في الـ API الدوال نفسها هنا، فلا يمكن أن تختلف تنبيهاتهما. تأتي
تنبيهات الميزانية من `check_budget` نفسها (تحذير من 80 %، وتجاوز من 100 %).

تنبيه الاتجاه (الخطوة 8b، القرار G): إنفاق فئة من أول الشهر إلى اليوم يساوي (1 + TREND_THRESHOLD) على الأقل ×
متوسطها في العدد نفسه من الأيام في كل من الأشهر الثلاثة السابقة. والشهر الماضي يُقارن كاملاً. يشترط أن تكون العائلة
قد صرفت شيئاً في شهرين على الأقل من الثلاثة، والفئة التي متوسطها 0 لا تأخذ تنبيه اتجاه.

يُقسم المتوسط على عدد الأشهر التي فيها إنفاق من هذه الثلاثة، لا على 3: وإلا حصلت عائلة بدأت قبل شهرين على متوسط أقل
بالثلث وتنبيهات كاذبة (السيناريو S13 على Groq). ويُقرَّب إلى عدد صحيح، حتى لا يرى المستخدم «13333.33» أبداً.

تأتي أعلى 3 فئات مع حصتها والمتوسط نفسه، فتحتاج النصيحة إلى استدعاء أداة واحد لا اثنين (§9.5).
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
    """أول `days` يوماً من الشهر (الشهر كله إذا كانت None)، ولا تتجاوز نهايته أبداً."""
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
    """الشهر المسؤول عنه، ومدى الأيام المقارن، ومتوسطات ذلك المدى في الأشهر السابقة التي فيها إنفاق (3 على الأكثر)."""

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
        months = max(self.history_months, 1)  # بلا أي إنفاق تكون كل المجاميع 0 على أي حال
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
    """تنبيهات الاتجاه لشهر واحد وحدها (من أجل /summary)."""
    return _trend_alerts(_Month(session, ctx, month), get_settings().trend_threshold if threshold is None else threshold)


def get_insights(session: Session, ctx: ToolContext, month: str | None = None, threshold: float | None = None) -> dict:
    """كل ما تحتاجه النصيحة في نتيجة واحدة. على مستوى العائلة (§5)."""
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
