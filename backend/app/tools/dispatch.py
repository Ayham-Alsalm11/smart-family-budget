"""توزيع الأدوات (dispatch): التحقق من وسائط النموذج، واستدعاء الخدمات، وتغليف النتيجة (§7).

أين يدخل في رحلة الرسالة؟ بين قرار النموذج وقاعدة البيانات: تستدعيه الحلقة لكل استدعاء أداة، ولا يصل النموذج إلى أي
خدمة إلا من هنا.

تعيد كل أداة {"ok": true, "data": …} أو {"ok": false, "error": {"code": …, "message": …}}. رموز الأخطاء:
invalid_args وmissing_fields (مع قائمة الحقول) وforbidden وnot_found وconflict وconfirmation_required (مع المعاينة
وconfirmation_id) وnot_available وerror.

جدول الصلاحيات (§5). الفحص الحقيقي في الخدمات، وMANAGER_TOOLS هنا يسبقه فقط ليعطي النموذج جواباً واضحاً:
- add_expense: الجميع، ودائماً باسم السائل.
- edit_expense وdelete_expense: العضو لمصاريفه، والمسؤول لكل مصاريف العائلة، وبعد التأكيد.
- list_expenses وsearch_expenses: العضو يرى مصاريفه، والمسؤول يرى مصاريف العائلة.
- get_total وget_breakdown وcompare_months: مجاميع العائلة للجميع، والتفصيل حسب عضو آخر للمسؤول فقط.
- check_budget وcheck_savings_goal وget_insights وconvert_currency: الجميع.
- set_budget وset_savings_goal: المسؤول فقط.
- ask_clarification: الجميع، ولا تمس البيانات.
"""
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

import pydantic
from sqlalchemy.orm import Session

from app.agent.context import ToolContext
from app.db.categories import categories_in_text
from app.services import budgets, expenses, goals, insights, pending, reports
from app.services.currency import convert_for_family
from app.services.errors import ServiceError
from app.services.periods import resolve_period
from app.tools import arguments as A
from app.tools.schemas import TOOL_NAMES

log = logging.getLogger(__name__)

UNKNOWN_EXPENSE_ID = "Unknown expense id: find it first with list_expenses or search_expenses."
SEARCH_DEFAULT_PERIOD = "last_3_months"
SEARCH_MEANING_CANDIDATES = 10
SEARCH_CATEGORY_CANDIDATES = 5
SEARCH_MAX_RESULTS = 10

# يُرفض طلب العضو قبل فحص الوسائط: وإلا جعل الوسيطُ الناقص النموذجَ يسأل العضو عنه، لعملية لا يحق له أن يجريها أصلاً
# (السيناريو S12، الخطوة 8b).
MANAGER_TOOLS = frozenset({"set_budget", "set_savings_goal"})
FORBIDDEN_FOR_MEMBERS = "only the family manager can do this"

# ليس لهذه الرموز قيمة خاصة في tool_log.status (§4).
_LOG_STATUS = {"missing_fields": "invalid_args", "not_available": "error"}


@dataclass
class ToolDeps:
    """ما تحتاجه المعالِجات (handlers) غير الوسائط: جلسة قاعدة البيانات، ورسالة المستخدم للمصاريف الجديدة، والمضمّن
    ومخزن المتجهات (None إذا كان Ollama أو ChromaDB متوقفاً)، وأرقام المصاريف التي رآها الدور.
    """
    session: Session
    source_text: str = ""  # يُخزَّن مع المصاريف التي يضيفها الوكيل، ويحمل بعد التوضيح السلسلة كلها (§6.6)
    embedder: Any = None
    vector_store: Any = None
    known_expense_ids: set[int] | None = None  # تضبطها حلقة الوكيل، وNone تعني بلا فحص


@dataclass
class ToolResult:
    """نتيجة استدعاء أداة واحد: `data` عند النجاح، وإلا كائن `error` (§7)."""
    name: str
    ok: bool
    data: Any = None
    error: dict | None = None

    @property
    def code(self) -> str:
        """"ok"، أو رمز الخطأ."""
        return "ok" if self.ok else self.error["code"]

    @property
    def log_status(self) -> str:
        """الرمز كما يخزّنه `tool_log.status`: تُحسب missing_fields ضمن invalid_args، وnot_available ضمن error."""
        return _LOG_STATUS.get(self.code, self.code)

    def payload(self) -> dict:
        """النتيجة كما يستلمها النموذج: {"ok": true, "data": …} أو {"ok": false, "error": …}."""
        return {"ok": True, "data": self.data} if self.ok else {"ok": False, "error": self.error}

    def to_json(self) -> str:
        """النتيجة نص JSON مضغوطاً، لرسالة النموذج وللسجل."""
        return dumps(self.payload())


def _json_default(value: Any) -> Any:
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def dumps(value: Any) -> str:
    """JSON مضغوط تبقى فيه العربية كما هي (رموز أقل من Unicode المرمَّز). يصير Decimal الصحيح int، وغيره float،
    والتواريخ نصوص ISO.
    """
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=_json_default)


class ToolFailure(Exception):
    """رفض يُقرَّر في هذا الملف لا في خدمة: confirmation_required مع معاينتها، أو not_available، أو رقم مصروف غير
    معروف. تضيف `extra` حقولاً إلى كائن الخطأ.
    """
    def __init__(self, code: str, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.error = {"code": code, "message": message, **extra}


def _brief(expense: dict, with_member: bool = False) -> dict:
    row = {
        "id": expense["id"], "amount": expense["amount"], "currency": expense["currency"],
        "category": expense["category"], "date": expense["expense_date"], "description": expense["description"],
    }
    if expense["amount"] != expense["amount_base"]:
        row["amount_base"] = expense["amount_base"]
    if with_member:
        row["member_id"] = expense["member_id"]
    return row


# ---------- المعالِجات (handlers) ----------

def _add_expense(args: A.AddExpense, ctx: ToolContext, deps: ToolDeps) -> dict:
    """تضيف المصروف باسم السائل مع رسالته في `source_text`، وتعيده مع تنبيهات ميزانية فئته وشهره، ومع تقدم الهدف إذا
    ذهب إلى هدف ادخار.
    """
    goal = goals.goal_for_expense(deps.session, ctx, args.category, args.goal_name)
    added = expenses.add_expense(
        deps.session, ctx, amount=args.amount, category=args.category, currency=args.currency,
        expense_date=args.date, description=args.description, source_text=deps.source_text,
        goal_id=goal.id if goal else None, created_by_agent=True, embedder=deps.embedder,
        vector_store=deps.vector_store,
    )
    row = budgets.check_budget(deps.session, ctx, category=added["category"],
                               period=added["expense_date"][:7])["categories"][0]
    result = {"expense": {**_brief(added), "amount_base": added["amount_base"]}, "alerts": budgets.budget_alerts([row])}
    if goal is not None:
        # التقدم موجود في النتيجة، فيستطيع الرد أن يذكره بلا استدعاء آخر (§7.2).
        result["goal"] = goals.brief(goals.progress(deps.session, ctx, goal))
    return result


def _require_known_id(expense_id: int, deps: ToolDeps) -> None:
    """يجب ألا يخمّن النموذج: قد يكون الرقم المخمَّن موجوداً، فتعرض المعاينة تغيير مصروف لا علاقة له (§6.5، السيناريو
    S5، حيث عُرض الإيجار للحذف).
    """
    if deps.known_expense_ids is not None and expense_id not in deps.known_expense_ids:
        raise ToolFailure("invalid_args", UNKNOWN_EXPENSE_ID)


def _edit_expense(args: A.EditExpense, ctx: ToolContext, deps: ToolDeps) -> dict:
    _require_known_id(args.expense_id, deps)
    preview = pending.request_change(deps.session, ctx, "edit_expense", args.expense_id,
                                     args.changes.model_dump(exclude_none=True))
    # النجاح هنا رفضٌ شكلاً: confirmation_required توقف الحلقة، ولا يتغير المصروف قبل جواب المستخدم.
    raise ToolFailure("confirmation_required", "Show the preview and ask the user to confirm.", **preview)


def _delete_expense(args: A.DeleteExpense, ctx: ToolContext, deps: ToolDeps) -> dict:
    _require_known_id(args.expense_id, deps)
    preview = pending.request_change(deps.session, ctx, "delete_expense", args.expense_id)
    raise ToolFailure("confirmation_required", "Show the preview and ask the user to confirm.", **preview)


def _list_expenses(args: A.ListExpenses, ctx: ToolContext, deps: ToolDeps) -> dict:
    result = expenses.list_expenses(
        deps.session, ctx, period=args.period, start_date=args.start_date, end_date=args.end_date,
        category=args.category, member=args.member, limit=args.limit,
    )
    return {"period": result["period"],
            "expenses": [_brief(e, with_member=ctx.is_manager) for e in result["expenses"]]}


def _get_total(args: A.GetTotal, ctx: ToolContext, deps: ToolDeps) -> dict:
    return reports.get_total(deps.session, ctx, period=args.period, start_date=args.start_date,
                             end_date=args.end_date, category=args.category, member=args.member)


def _get_breakdown(args: A.GetBreakdown, ctx: ToolContext, deps: ToolDeps) -> dict:
    return reports.get_breakdown(deps.session, ctx, period=args.period, by=args.by,
                                 start_date=args.start_date, end_date=args.end_date)


def _compare_months(args: A.CompareMonths, ctx: ToolContext, deps: ToolDeps) -> dict:
    return reports.compare_months(deps.session, ctx, month_a=args.month_a, month_b=args.month_b,
                                  category=args.category)


def _search_expenses(args: A.SearchExpenses, ctx: ToolContext, deps: ToolDeps) -> dict:
    if deps.embedder is None or deps.vector_store is None:
        raise ToolFailure("not_available", "Search by meaning is not available now; use list_expenses.")
    span = resolve_period(ctx, args.period or SEARCH_DEFAULT_PERIOD, args.start_date, args.end_date)
    where = {"$and": [{"date_key": {"$gte": int(span.start.strftime("%Y%m%d"))}},
                      {"date_key": {"$lte": int(span.end.strftime("%Y%m%d"))}}]}
    try:
        vector = deps.embedder.embed(args.query)
        # عدد ثابت لا رأي للنموذج فيه: مع limit=1 حجب الأقرب معنىً المصروفَ الأحدث المطابق (S4).
        hits = deps.vector_store.query("expenses", ctx, vector, n_results=SEARCH_MEANING_CANDIDATES, where=where)
    except Exception as exc:
        log.warning("search_expenses failed: %s", exc)
        raise ToolFailure("not_available", "Search by meaning is not available now; use list_expenses.") from exc
    found = {}
    for hit in hits:
        try:
            expense = expenses.get_expense(deps.session, ctx, int(hit["metadata"]["expense_id"]))
        except ServiceError:
            continue  # حُذف بعد فهرسته، أو خارج نطاق السائل
        found[expense["id"]] = {**_brief(expense, with_member=ctx.is_manager), "distance": round(hit["distance"], 3),
                                "match": "meaning"}
    # في سجل من 12 شهراً قد يكون أحدث مصروف خارج أقرب 10 بالمعنى، لكن البحث بفئته يصل إليه.
    for category in categories_in_text(args.query):
        recent = expenses.list_expenses(deps.session, ctx, period="custom", start_date=span.start, end_date=span.end,
                                        category=category, limit=SEARCH_CATEGORY_CANDIDATES)
        for expense in recent["expenses"]:
            found.setdefault(expense["id"], {**_brief(expense, with_member=ctx.is_manager), "distance": None,
                                             "match": "category"})
    # يأخذ التعديل والحذف أحدث تطابق (§6.4)، والترتيب بالمعنى لا يضعه أولاً.
    matches = sorted(found.values(), key=lambda row: (row["date"], row["id"]), reverse=True)
    return {"matches": matches[:SEARCH_MAX_RESULTS]}


def _check_budget(args: A.CheckBudget, ctx: ToolContext, deps: ToolDeps) -> dict:
    result = budgets.check_budget(deps.session, ctx, category=args.category, period=args.period)
    if args.category:
        return result
    # من دون فئة محددة، تُحذف الفئات التي لم يُصرف فيها وليس لها إلا الحد الافتراضي (توفيراً للرموز).
    shown = [r for r in result["categories"] if r["spent"] > 0 or r["limit_source"] != "income_percent"]
    hidden = len(result["categories"]) - len(shown)
    return {**result, "categories": shown, "not_shown": f"{hidden} categories with no spending"}


def _set_budget(args: A.SetBudget, ctx: ToolContext, deps: ToolDeps) -> dict:
    return budgets.set_budget(deps.session, ctx, category=args.category, amount=args.amount, month=args.month,
                              currency=args.currency)


def _set_savings_goal(args: A.SetSavingsGoal, ctx: ToolContext, deps: ToolDeps) -> dict:
    return goals.create_goal(deps.session, ctx, name=args.name, target_amount=args.target_amount,
                             deadline=args.deadline, currency=args.currency)


def _check_savings_goal(args: A.CheckSavingsGoal, ctx: ToolContext, deps: ToolDeps) -> dict:
    return goals.check_goals(deps.session, ctx, args.name)


def _get_insights(args: A.GetInsights, ctx: ToolContext, deps: ToolDeps) -> dict:
    return insights.get_insights(deps.session, ctx, args.month)


def _ask_clarification(args: A.AskClarification, ctx: ToolContext, deps: ToolDeps) -> dict:
    return {"question": args.question, "missing_fields": args.missing_fields}


def _convert_currency(args: A.ConvertCurrency, ctx: ToolContext, deps: ToolDeps) -> dict:
    """للقراءة فقط ومفتوحة لكل عضو: لا تستعمل إلا أسعار العائلة، وهي نفسها المستعملة في مصاريف كل الأعضاء."""
    return convert_for_family(expenses.get_family(deps.session, ctx), args.amount, args.from_, args.to)


Handler = Callable[[Any, ToolContext, ToolDeps], dict]
TOOLS: dict[str, tuple[type[A.Arguments], Handler]] = {
    "add_expense": (A.AddExpense, _add_expense),
    "edit_expense": (A.EditExpense, _edit_expense),
    "delete_expense": (A.DeleteExpense, _delete_expense),
    "list_expenses": (A.ListExpenses, _list_expenses),
    "get_total": (A.GetTotal, _get_total),
    "get_breakdown": (A.GetBreakdown, _get_breakdown),
    "compare_months": (A.CompareMonths, _compare_months),
    "search_expenses": (A.SearchExpenses, _search_expenses),
    "check_budget": (A.CheckBudget, _check_budget),
    "set_budget": (A.SetBudget, _set_budget),
    "set_savings_goal": (A.SetSavingsGoal, _set_savings_goal),
    "check_savings_goal": (A.CheckSavingsGoal, _check_savings_goal),
    "get_insights": (A.GetInsights, _get_insights),
    "ask_clarification": (A.AskClarification, _ask_clarification),
    "convert_currency": (A.ConvertCurrency, _convert_currency),
}
assert list(TOOLS) == TOOL_NAMES, "every schema needs a handler, in the same order"


# ---------- التوزيع ----------

def _validation_error(name: str, model: type[A.Arguments], exc: pydantic.ValidationError) -> dict:
    """الخطأ عندما يخطئ النموذج في الوسائط. إذا كان الناقص حقولاً مطلوبة فقط (غائبة أو null) فالرمز missing_fields
    بأسمائها، ليسأل الوكيل المستخدم. وأي خطأ آخر invalid_args مع رسالة قصيرة لكل مشكلة، ليصلح النموذج الاستدعاء.
    """
    required = {field for field, info in model.model_fields.items() if info.is_required()}
    missing, problems = [], []
    for error in exc.errors():
        field = str(error["loc"][0]) if error["loc"] else ""
        if error["type"] == "missing" or (error.get("input") is None and field in required):
            missing.append(field)
        elif error["type"] == "literal_error" and field == "category":
            problems.append(f"category {error.get('input')!r} is not one of the 12 categories in the system prompt")
        else:
            location = ".".join(str(part) for part in error["loc"])
            problems.append(f"{location}: {error['msg']}"[:160])
    if missing and not problems:
        return {"code": "missing_fields", "message": f"{name} needs: {', '.join(missing)}", "missing_fields": missing}
    return {"code": "invalid_args", "message": "; ".join(problems + [f"{m}: required" for m in missing])}


def dispatch(name: str, arguments: dict | None, ctx: ToolContext, deps: ToolDeps,
             parse_error: str | None = None) -> ToolResult:
    """تنفّذ استدعاء أداة واحداً ولا ترمي خطأ أبداً، حتى يعود كل فشل إلى النموذج نتيجةً يقرؤها.

    بالترتيب:
    1. أداة غير معروفة ← invalid_args.
    2. أداة للمسؤول يطلبها عضو ← forbidden، قبل فحص الوسائط.
    3. وسائط ليست JSON صالحاً ← invalid_args مع `parse_error`.
    4. التحقق من الوسائط بنموذج الأداة، ثم المعالِج.

    يصير ServiceError كائن الخطأ الخاص به، والاستثناء غير المتوقع "internal error"، وكلاهما يتراجع عن تغييرات
    الجلسة (rollback).
    """
    if name not in TOOLS:
        return ToolResult(name, False, error={"code": "invalid_args",
                                              "message": f"unknown tool {name!r}; tools: {', '.join(TOOL_NAMES)}"})
    if name in MANAGER_TOOLS and not ctx.is_manager:
        return ToolResult(name, False, error={"code": "forbidden", "message": FORBIDDEN_FOR_MEMBERS})
    if arguments is None:
        return ToolResult(name, False, error={"code": "invalid_args", "message": parse_error or "no arguments"})
    model, handler = TOOLS[name]
    try:
        args = model.model_validate(arguments)
    except pydantic.ValidationError as exc:
        return ToolResult(name, False, error=_validation_error(name, model, exc))
    try:
        return ToolResult(name, True, data=handler(args, ctx, deps))
    except ToolFailure as exc:
        return ToolResult(name, False, error=exc.error)
    except ServiceError as exc:
        deps.session.rollback()
        return ToolResult(name, False, error=exc.to_dict())
    except Exception:
        deps.session.rollback()
        log.exception("tool %s failed", name)
        return ToolResult(name, False, error={"code": "error", "message": "internal error"})
