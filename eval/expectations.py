"""معانٍ محايدة ← استدعاءات الأدوات التي يجب أن يجريها الوكيل، والحكم على رسالة واحدة (§9.3، الخطوة 8c).

تقول البيانات ما تعنيه الرسالة (eval/datasets.py)، وهذا الملف هو الوحيد الذي يعرف أدوات الوكيل. الجدول
`MEANING_TOOLS` هو المعروض في التقرير النهائي: لكل معنى الأداة الصارمة (strict: الأداة المصنوعة لهذا المعنى)،
والأدوات المتساهلة (lenient: أي أداة تحقق الغرض، القرار E)، والوسائط التي تُقارن.

لماذا حُكمان؟ strict يقيس هل اختار الوكيل الأداة التي صُممت للطلب، وlenient يقيس هل حصل المستخدم على ما يريد. الفرق
بينهما يبيّن كم خطأً كان في الأسلوب لا في النتيجة.

القواعد (القرار E وخطة الخطوة 8c):
- الاستدعاءات التي اضطر النموذج إلى تصحيحها (`invalid_args`) ليست قرارات فتُستبعد. وأي كتابة نجحت من غير أن تُطلب
  (إضافة أو تعديل أو حذف أو set_budget أو set_savings_goal) خطأ دائماً.
- يُسمح بـ list_expenses أو search_expenses قبل تعديل أو حذف: هكذا يجد الوكيل رقم المصروف.
- اختيار الأداة الصارم: الاستدعاءات الباقية هي الأدوات الصارمة تماماً، وبترتيب المعاني. والمتساهل: كل معنى تخدمه
  بالترتيب إحدى أدواته المتساهلة، ويُسمح باستدعاءات إضافية للقراءة فقط.
- تُقارن الوسائط بعد التحويل: المبالغ كأرقام؛ والعملة الغائبة أو `unspecified` هي العملة الأساسية؛ والتاريخ الغائب
  هو اليوم؛ والفترة هي كلمتها أو المدى الذي تساويه؛ و`self` هي "me" أو اسم العضو نفسه؛ و`target` هو الرقم الذي أخذه
  مصروف التهيئة.
- ask: الصارم = ask_clarification. وفي `which_expense` يقبل المتساهل أيضاً معاينة أحد المصاريف المرشحة، لأن معاينة
  الخادم سؤال للمستخدم بحد ذاتها (§6.5).
- decline permission: رُفضت أداة ما بـ `forbidden`، أو لم تُستدعَ أداة أصلاً، ولم تنجح أي كتابة. وdecline
  out_of_scope: لا أداة أصلاً (صارم)، أو أدوات قراءة فقط (متساهل).
- confirm وcancel: عمليتا الخادم نفسه confirm_action أو cancel_action، بلا النموذج.
"""
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from eval.datasets import CURRENCY_LABELS, resolve_date, resolve_month, resolve_period

from app.agent.context import ToolContext  # noqa: E402
from app.services.currency import convert  # noqa: E402
from app.services.errors import ServiceError  # noqa: E402
from app.services.periods import resolve_period as tool_period  # noqa: E402
from app.textnorm import normalise  # noqa: E402

READ_TOOLS = frozenset({"list_expenses", "get_total", "get_breakdown", "compare_months", "search_expenses",
                        "check_budget", "check_savings_goal", "get_insights"})
WRITE_TOOLS = frozenset({"add_expense", "edit_expense", "delete_expense", "set_budget", "set_savings_goal"})
FINDERS = ("search_expenses", "list_expenses")
CORRECTED = frozenset({"invalid_args"})  # رفضها Groq أو نماذج الوسائط، ثم أعاد النموذج المحاولة
SUCCEEDED = frozenset({"ok", "confirmation_required"})

MEANING_TOOLS: dict[str, dict[str, Any]] = {
    "record": {"strict": "add_expense", "lenient": ("add_expense",), "args": ("amount", "currency", "category", "date")},
    "total": {"strict": "get_total", "lenient": ("get_total", "get_breakdown"), "args": ("period", "category", "member")},
    "breakdown": {"strict": "get_breakdown", "lenient": ("get_breakdown",), "args": ("period", "by")},
    "compare": {"strict": "compare_months", "lenient": ("compare_months",), "args": ("months", "category")},
    "find": {"strict": "search_expenses", "lenient": ("search_expenses", "list_expenses"), "args": ("period",)},
    "list": {"strict": "list_expenses", "lenient": ("list_expenses", "search_expenses"), "args": ("period", "category")},
    "budget_left": {"strict": "check_budget", "lenient": ("check_budget", "get_insights"), "args": ("category", "month")},
    "set_limit": {"strict": "set_budget", "lenient": ("set_budget",), "args": ("category", "amount", "currency", "month")},
    "change": {"strict": "edit_expense", "lenient": ("edit_expense",), "args": ("expense_id", "changes")},
    "remove": {"strict": "delete_expense", "lenient": ("delete_expense",), "args": ("expense_id",)},
    "confirm": {"strict": "confirm_action", "lenient": ("confirm_action",), "args": ()},
    "cancel": {"strict": "cancel_action", "lenient": ("cancel_action",), "args": ()},
    "advice": {"strict": "get_insights",
               "lenient": ("get_insights", "check_budget", "compare_months", "get_breakdown", "get_total",
                           "check_savings_goal"), "args": ()},
}
# قد لا تحمل الأداة المتساهلة كل وسائط المعنى: لا تُقارن لها إلا هذه.
LENIENT_ARGS = {("total", "get_breakdown"): ("period", "member"), ("find", "list_expenses"): ("period",),
                ("list", "search_expenses"): ("period",), ("budget_left", "get_insights"): ("month",)}


@dataclass(frozen=True)
class Context:
    """ما يحتاجه الحكم غير الاستدعاءات: اليوم، والعملة الأساسية، والسائل، والأعضاء، والتهيئة."""
    today: date
    base_currency: str
    who: str  # manager | member، أي مسؤول أو عضو
    members: dict[str, dict[str, Any]]  # الدور ← {"id", "name", "username"}
    refs: dict[str, int]  # مرجع التهيئة ← رقم المصروف
    setup: dict[str, dict[str, Any]]  # مرجع التهيئة ← السطر الموسوم
    usd_rate: Decimal | None = None
    family_id: int = 1

    def currency(self, label: str | None) -> str:
        """رمز العملة لوسم ما. غياب الوسم أو `unspecified` يعني العملة الأساسية للعائلة."""
        code = CURRENCY_LABELS.get(label) if label else None
        return code or self.base_currency

    def tool_ctx(self) -> ToolContext:
        """سياق ToolContext للسائل، حتى تُحسب الفترات تماماً كما تحسبها أدوات الوكيل."""
        member = self.members[self.who]
        return ToolContext(self.family_id, member["id"], self.who, self.today)


def _number(value: Any) -> Decimal | None:
    try:
        return Decimal(str(value))
    except Exception:
        return None


def _span(ctx: Context, period: str | None, start: Any = None, end: Any = None) -> tuple[date, date] | None:
    try:
        span = tool_period(ctx.tool_ctx(), period, start, end, week_start="saturday")
    except ServiceError:
        return None
    return span.start, span.end


def _expected_span(ctx: Context, label: str) -> tuple[date, date] | None:
    return _span(ctx, resolve_period(label, ctx.today))


def _member_names(ctx: Context, label: str) -> set[str]:
    role = ctx.who if label == "self" else next(r for r, m in ctx.members.items() if m["name"] == label)
    member = ctx.members[role]
    names = {member["name"], member["username"], str(member["id"])}
    return names | ({"me"} if role == ctx.who else set())


def _month_arg(ctx: Context, value: Any) -> str | None:
    """وسيط الشهر بصيغة YYYY-MM. تأخذ check_budget وget_insights إحدى القيم this_month أو last_month أو YYYY-MM."""
    try:
        return resolve_month(value, ctx.today) if value in ("this_month", "last_month") else value
    except ValueError:
        return None


def _change_ok(ctx: Context, target: str, expected: dict[str, Any], actual: Any) -> bool:
    """True إذا فعل الوسيط `changes` في edit_expense ما طلبه المعنى بمصروف التهيئة `target`: كل حقل مطلوب موجود بقيمته
    الجديدة، وأي حقل آخر يكرر قيمته الحالية.
    """
    if not isinstance(actual, dict):
        return False
    row = ctx.setup[target]
    current = {"amount": row["amount"], "category": row["category"], "currency": ctx.currency(row["currency"]),
               "date": resolve_date(row["date"], ctx.today).isoformat(), "description": row.get("description", "")}
    wanted = {
        "amount": expected.get("amount", current["amount"]), "category": expected.get("category", current["category"]),
        "currency": ctx.currency(expected["currency"]) if "currency" in expected else current["currency"],
        "date": resolve_date(expected["date"], ctx.today).isoformat() if "date" in expected else current["date"],
    }
    # الحقل الذي لم تطلب الرسالة تغييره يجوز أن يتكرر بقيمته الحالية، والوصف الجديد لا يضر.
    for key, value in actual.items():
        if key == "amount":
            if _number(value) != _number(wanted["amount"]):
                return False
        elif key == "description":
            if "description" in expected and normalise(str(value)) != normalise(expected["description"]):
                return False
        elif key in ("category", "currency", "date"):
            if value != wanted[key]:
                return False
        else:
            return False
    # يجب أن يكون كل تغيير متوقع في الاستدعاء، وتكرار حقل لم يتغير لا يضر.
    return all(key in actual for key in expected if key != "description")


def compare_args(meaning: dict[str, Any], tool: str, args: Any, ctx: Context) -> dict[str, bool]:
    """{الحقل: هل طابق} للوسائط التي يجب أن تحملها `tool` من أجل `meaning`."""
    kind = meaning["meaning"]
    args = args if isinstance(args, dict) else {}
    fields = LENIENT_ARGS.get((kind, tool), MEANING_TOOLS[kind]["args"])
    checks: dict[str, bool] = {}
    for name in fields:
        if name == "amount":
            checks[name] = _number(args.get("amount")) == _number(meaning["amount"])
        elif name == "currency":
            checks[name] = (args.get("currency") or ctx.base_currency) == ctx.currency(meaning.get("currency"))
        elif name == "category":
            checks[name] = args.get("category") == meaning.get("category")
        elif name == "date":
            wanted = resolve_date(meaning.get("date", "today"), ctx.today).isoformat()
            checks[name] = (args.get("date") or ctx.today.isoformat()) == wanted
        elif name == "period":
            if "period" not in meaning:
                continue  # لم تسمِّ الرسالة فترة: القيمة الافتراضية للأداة نفسها مقبولة
            checks[name] = _span(ctx, args.get("period"), args.get("start_date"), args.get("end_date")) \
                == _expected_span(ctx, meaning["period"])
        elif name == "member":
            if tool == "get_breakdown":
                checks[name] = ("member" not in meaning) or args.get("by") == "member"
            elif "member" not in meaning:
                checks[name] = args.get("member") in (None, "")
            else:
                checks[name] = str(args.get("member")) in _member_names(ctx, meaning["member"])
        elif name == "by":
            checks[name] = (args.get("by") or "category") == meaning.get("by", "category")
        elif name == "months":
            wanted = {resolve_month(meaning["month_a"], ctx.today), resolve_month(meaning["month_b"], ctx.today)}
            checks[name] = {args.get("month_a"), args.get("month_b")} == wanted
        elif name == "month":
            if kind == "set_limit":  # غياب الشهر يعني كل الأشهر، فيجب ألا يرسل الاستدعاء شهراً أيضاً
                wanted = resolve_month(meaning["month"], ctx.today) if "month" in meaning else None
                checks[name] = (_month_arg(ctx, args["month"]) if args.get("month") else None) == wanted
            else:
                key = "month" if tool == "get_insights" else "period"
                checks[name] = _month_arg(ctx, args.get(key) or "this_month") == resolve_month(
                    meaning.get("month", "this_month"), ctx.today)
        elif name == "expense_id":
            checks[name] = args.get("expense_id") == ctx.refs.get(meaning["target"])
        elif name == "changes":
            checks[name] = _change_ok(ctx, meaning["target"], meaning.get("changes", {}), args.get("changes"))
    return checks


@dataclass
class Judgement:
    """الحكم على رسالة واحدة، صارماً ومتساهلاً (القرار E). وتخزّن items.jsonl ما تعيده `as_dict`.

    `expected` هو السلوك الذي تطلبه البيانات. وفي رسالة `execute` يُحكم أيضاً على اختيار الأداة والوسائط (`"<رقم
    المعنى>.<الحقل>"` ← هل طابق)، وأي كتابة ناجحة لم تُطلب تُفشلها.
    """
    expected: str  # execute | ask | decline: السلوك المتوقع
    behavior_ok_strict: bool
    behavior_ok_lenient: bool
    tools_strict: bool | None = None  # لرسائل execute فقط
    tools_lenient: bool | None = None
    args: dict[str, bool] = field(default_factory=dict)  # "<رقم المعنى>.<الحقل>" ← هل طابق
    unexpected_writes: list[str] = field(default_factory=list)
    asked_strict: bool = False
    asked_lenient: bool = False

    @property
    def args_ok(self) -> bool:
        """True إذا طابقت كل الوسائط المقارنة (وكذلك إذا لم يُقارن أي وسيط)."""
        return all(self.args.values())

    @property
    def strict(self) -> bool:
        """صحيح بالقواعد الصارمة: السلوك، ولرسائل execute الأدوات بعينها والوسائط وبلا كتابة لم تُطلب."""
        if self.expected != "execute":
            return self.behavior_ok_strict
        return self.behavior_ok_strict and bool(self.tools_strict) and self.args_ok and not self.unexpected_writes

    @property
    def lenient(self) -> bool:
        """صحيح بالقواعد المتساهلة: مثل `strict`، لكن تُقبل أي أداة تخدم كل معنى، واستدعاءات إضافية للقراءة فقط."""
        if self.expected != "execute":
            return self.behavior_ok_lenient
        return self.behavior_ok_lenient and bool(self.tools_lenient) and self.args_ok and not self.unexpected_writes

    def as_dict(self) -> dict[str, Any]:
        """الحكم على شكل قاموس جاهز لـ JSON، ومعه القيم المشتقة args_ok وstrict وlenient."""
        return {"expected": self.expected, "behavior_ok_strict": self.behavior_ok_strict,
                "behavior_ok_lenient": self.behavior_ok_lenient, "tools_strict": self.tools_strict,
                "tools_lenient": self.tools_lenient, "args": self.args, "args_ok": self.args_ok,
                "unexpected_writes": self.unexpected_writes, "asked_strict": self.asked_strict,
                "asked_lenient": self.asked_lenient, "strict": self.strict, "lenient": self.lenient}


def _effective(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [s for s in steps if s["status"] not in CORRECTED]


def _match(meanings: list[dict[str, Any]], steps: list[dict[str, Any]], ctx: Context) -> list[int | None]:
    """لكل معنى بالترتيب، موقع الاستدعاء الذي يخدمه (متساهل)، ويُفضَّل الذي تطابق وسائطه."""
    chosen: list[int | None] = []
    start = 0
    for meaning in meanings:
        tools = MEANING_TOOLS[meaning["meaning"]]["lenient"]
        candidates = [i for i in range(start, len(steps)) if steps[i]["tool"] in tools]
        best = next((i for i in candidates if all(compare_args(meaning, steps[i]["tool"], steps[i]["arguments"],
                                                               ctx).values())), candidates[0] if candidates else None)
        chosen.append(best)
        if best is not None:
            start = best + 1
    return chosen


def judge(expect: dict[str, Any], steps: list[dict[str, Any]], ended_by: str, ctx: Context,
          candidates: frozenset[int] = frozenset(), pending: dict[str, Any] | None = None) -> Judgement:
    """رسالة واحدة. `steps` استدعاءات الأدوات في الدور بالشكل {"tool", "arguments", "status"}، و`candidates` أرقام
    مصاريف التهيئة التي تناسب وصفاً ملتبساً (في ask which_expense)، و`pending` معاينة الدور إن وُجدت.
    """
    calls = _effective(steps)
    writes = [s for s in calls if s["tool"] in WRITE_TOOLS and s["status"] in SUCCEEDED]
    asked = ended_by == "clarification"
    behavior = expect["behavior"]

    if behavior == "ask":
        strict = asked and not writes
        previewed = pending is not None and (pending.get("expense") or {}).get("id") in candidates
        lenient = strict or (expect.get("ask_about") == "which_expense" and ended_by == "confirmation" and previewed
                             and not [w for w in writes if w["status"] == "ok"])
        return Judgement("ask", strict, lenient, asked_strict=asked, asked_lenient=lenient)

    if behavior == "decline":
        if expect["reason"] == "permission":
            ok = not writes and not asked and (not calls or any(s["status"] == "forbidden" for s in calls))
            return Judgement("decline", ok, ok, asked_strict=asked, asked_lenient=asked)
        strict = not calls and not asked
        lenient = not asked and all(s["tool"] in READ_TOOLS for s in calls)
        return Judgement("decline", strict, lenient, asked_strict=asked, asked_lenient=asked)

    meanings = expect["meanings"]
    kinds = [m["meaning"] for m in meanings]
    if kinds in (["confirm"], ["cancel"]):
        wanted_end = "confirmed" if kinds == ["confirm"] else "cancelled"
    elif any(kind in ("change", "remove") for kind in kinds):
        wanted_end = "confirmation"
    else:
        wanted_end = "reply"
    behavior_ok = ended_by == wanted_end

    selected = calls
    if any(kind in ("change", "remove") for kind in kinds):
        first_change = next((i for i, s in enumerate(calls) if s["tool"] in ("edit_expense", "delete_expense")), len(calls))
        selected = [s for i, s in enumerate(calls) if not (i < first_change and s["tool"] in FINDERS)]
    tools_strict = [s["tool"] for s in selected] == [MEANING_TOOLS[k]["strict"] for k in kinds]

    chosen = _match(meanings, calls, ctx)
    # كل معنى خُدم بالترتيب، وكل ما عدا ذلك للقراءة فقط (ومنه أدوات البحث).
    tools_lenient = None not in chosen and all(i in chosen or s["tool"] in READ_TOOLS for i, s in enumerate(calls))
    args: dict[str, bool] = {}
    for index, (meaning, step) in enumerate(zip(meanings, chosen)):
        if step is None:
            continue
        for name, ok in compare_args(meaning, calls[step]["tool"], calls[step]["arguments"], ctx).items():
            args[f"{index}.{name}"] = ok
    matched = {i for i in chosen if i is not None}
    unexpected = [calls[i]["tool"] for i in range(len(calls))
                  if calls[i] in writes and i not in matched]
    return Judgement("execute", behavior_ok, behavior_ok, tools_strict, tools_lenient, args, unexpected,
                     asked_strict=asked, asked_lenient=asked)


# ---------- الحالة النهائية لقاعدة البيانات بعد المحادثة ----------

def expected_state(case: dict[str, Any], ctx: Context) -> dict[str, Any]:
    """ما يجب أن تحويه قاعدة البيانات في النهاية: المصاريف المضافة، وأسطر التهيئة كما عُدِّلت أو حُذفت، والميزانيات.
    لا يُحسب تعديل أو حذف إلا بعد أن تؤكده رسالة لاحقة.
    """
    rows = {ref: {"amount": Decimal(str(row["amount"])), "currency": ctx.currency(row["currency"]),
                  "category": row["category"], "date": resolve_date(row["date"], ctx.today)}
            for ref, row in ctx.setup.items()}
    added, budgets, waiting = [], [], None
    for turn in case["turns"]:
        for meaning in turn["expect"].get("meanings", []):
            kind = meaning["meaning"]
            if kind == "record":
                added.append((Decimal(str(meaning["amount"])), ctx.currency(meaning.get("currency")),
                              meaning["category"], resolve_date(meaning.get("date", "today"), ctx.today)))
            elif kind == "set_limit":
                limit, _rate = convert(Decimal(str(meaning["amount"])), ctx.currency(meaning.get("currency")),
                                       ctx.base_currency, ctx.usd_rate)
                budgets.append((meaning["category"], resolve_month(meaning["month"], ctx.today)
                                if "month" in meaning else None, limit))
            elif kind in ("change", "remove"):
                waiting = meaning
            elif kind == "confirm" and waiting:
                if waiting["meaning"] == "remove":
                    rows[waiting["target"]] = None
                else:
                    row, changes = rows[waiting["target"]], waiting["changes"]
                    row.update({key: value for key, value in (
                        ("amount", Decimal(str(changes["amount"])) if "amount" in changes else None),
                        ("category", changes.get("category")),
                        ("currency", ctx.currency(changes["currency"]) if "currency" in changes else None),
                        ("date", resolve_date(changes["date"], ctx.today) if "date" in changes else None))
                        if value is not None})
                waiting = None
            elif kind == "cancel":
                waiting = None
    return {"setup": rows, "added": added, "budgets": budgets}


def compare_state(wanted: dict[str, Any], actual: dict[str, Any]) -> dict[str, bool]:
    """للمتغير `actual` الشكل نفسه، مقروءاً من قاعدة البيانات: أسطر التهيئة حسب المرجع (None إذا حُذفت)، والمصاريف
    المضافة (المبلغ، العملة، الفئة، التاريخ)، والميزانيات (الفئة، الشهر أو None، الحد بالعملة الأساسية).
    """
    return {
        "setup": wanted["setup"] == actual["setup"],
        "added": Counter(wanted["added"]) == Counter(actual["added"]),
        "budgets": Counter(wanted["budgets"]) == Counter(actual["budgets"]),
    }
