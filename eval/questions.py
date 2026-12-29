"""أنواع الأسئلة الرقمية العشرة وأجوبتها المرجعية (§9.1 و§9.2).

يُحسب كل جواب مرجعي بـ pandas من ملف السجلات المحايد وحده: لا بأدوات الوكيل ولا بكود مشروع التخرج 1، وإلا اختُبر
النظام بنفسه. يُحسب المرجع عند بدء التشغيل، فيكون دائماً لقاعدة بيانات ذلك اليوم، ولا يُكتب بيد أحد أبداً.

الفترات كما في §7.4: يبدأ الأسبوع يوم السبت (WEEK_START)، و«آخر 3 أشهر» هي الشهر الحالي والشهران السابقان. والشهر
المذكور باسمه أو رقمه هو آخر مرة جاء فيها وليست في المستقبل.
"""
import json
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

TYPES = (
    "total_this_month", "category_this_month", "total_last_month", "category_last_month", "total_named_month",
    "difference_this_last", "budget_remaining", "top_category", "category_last_3_months", "total_this_week",
)
SATURDAY = 5
PILOT_SOURCE = "pilot"


def records_frame(records: dict[str, Any]) -> pd.DataFrame:
    """مصاريف ملف السجلات في جدول pandas (التاريخ والفئة والمبلغ) بتواريخ حقيقية."""
    frame = pd.DataFrame(records["expenses"], columns=["date", "category", "amount"])
    frame["date"] = pd.to_datetime(frame["date"])
    return frame


def _month(today: date, back: int) -> tuple[int, int]:
    index = today.year * 12 + today.month - 1 - back
    return index // 12, index % 12 + 1


def _in_month(frame: pd.DataFrame, year: int, month: int) -> pd.DataFrame:
    return frame[(frame["date"].dt.year == year) & (frame["date"].dt.month == month)]


def _in_category(frame: pd.DataFrame, category: str) -> pd.DataFrame:
    return frame[frame["category"] == category]


def _total(frame: pd.DataFrame) -> int | float:
    total = float(frame["amount"].sum())
    return int(total) if total.is_integer() else total


def _named_month(today: date, month: int) -> tuple[int, int]:
    return (today.year if month <= today.month else today.year - 1), month


def _total_this_month(frame, today, records, params):
    return {"value": _total(_in_month(frame, *_month(today, 0)))}


def _category_this_month(frame, today, records, params):
    return {"value": _total(_in_category(_in_month(frame, *_month(today, 0)), params["category"]))}


def _total_last_month(frame, today, records, params):
    return {"value": _total(_in_month(frame, *_month(today, 1)))}


def _category_last_month(frame, today, records, params):
    return {"value": _total(_in_category(_in_month(frame, *_month(today, 1)), params["category"]))}


def _total_named_month(frame, today, records, params):
    year, month = _named_month(today, params["month"])
    return {"value": _total(_in_month(frame, year, month)), "detail": f"{year}-{month:02d}"}


def _difference_this_last(frame, today, records, params):
    this_month = _total(_in_month(frame, *_month(today, 0)))
    last_month = _total(_in_month(frame, *_month(today, 1)))
    return {"value": abs(this_month - last_month), "detail": f"{this_month} - {last_month}"}


def _budget_remaining(frame, today, records, params):
    """الحد هو الدخل × budget_percent في النظامين: لا توجد أسطر ميزانية (§9.2)."""
    percent = next(c["budget_percent"] for c in records["categories"] if c["name"] == params["category"])
    limit = records["family"]["monthly_income"] * percent / 100
    spent = _total(_in_category(_in_month(frame, *_month(today, 0)), params["category"]))
    value = limit - spent
    return {"value": int(value) if float(value).is_integer() else value, "detail": f"{limit:g} - {spent}"}


def _top_category(frame, today, records, params):
    totals = _in_month(frame, *_month(today, 0)).groupby("category")["amount"].sum()
    if totals.empty:
        return {"value": 0, "detail": ""}
    # يجب ألا يعتمد التعادل على ترتيب الأسطر.
    ordered = totals.sort_index().sort_values(ascending=False, kind="stable")
    return {"value": int(ordered.iloc[0]), "detail": ordered.index[0]}


def _category_last_3_months(frame, today, records, params):
    year, month = _month(today, 2)
    start = pd.Timestamp(year, month, 1)
    chosen = _in_category(frame[(frame["date"] >= start) & (frame["date"] <= pd.Timestamp(today))], params["category"])
    return {"value": _total(chosen), "detail": f"from {start.date()}"}


def _total_this_week(frame, today, records, params):
    start = today - timedelta(days=(today.weekday() - SATURDAY) % 7)
    chosen = frame[(frame["date"] >= pd.Timestamp(start)) & (frame["date"] <= pd.Timestamp(today))]
    return {"value": _total(chosen), "detail": f"from {start}"}


REFERENCES: dict[str, Callable[..., dict[str, Any]]] = {
    "total_this_month": _total_this_month,
    "category_this_month": _category_this_month,
    "total_last_month": _total_last_month,
    "category_last_month": _category_last_month,
    "total_named_month": _total_named_month,
    "difference_this_last": _difference_this_last,
    "budget_remaining": _budget_remaining,
    "top_category": _top_category,
    "category_last_3_months": _category_last_3_months,
    "total_this_week": _total_this_week,
}
assert tuple(REFERENCES) == TYPES, "every type needs a reference"


def reference(question: dict[str, Any], records: dict[str, Any]) -> dict[str, Any]:
    """{"value": الرقم، "detail": كيف حُسب، عندما يفيد ذلك القارئ}."""
    today = date.fromisoformat(records["today"])
    return REFERENCES[question["type"]](records_frame(records), today, records, question.get("params") or {})


def load_questions(path: Path) -> list[dict[str, Any]]:
    """كتب Claude Code أسئلة التجربة الأولية، فيجب ألا تصل أبداً إلى مجموعة الطالب النهائية (§9.1)."""
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    questions = [json.loads(line) for line in lines if line.strip()]
    for question in questions:
        if question["type"] not in TYPES:
            raise ValueError(f"{question['id']}: unknown type {question['type']!r}")
        if question.get("source") == PILOT_SOURCE and not Path(path).name.startswith("pilot_"):
            raise ValueError(f"{question['id']}: a pilot question in {Path(path).name}")
    if len({question["id"] for question in questions}) != len(questions):
        raise ValueError(f"{path}: repeated ids")
    return questions
