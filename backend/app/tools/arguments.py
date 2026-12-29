"""نماذج وسائط الأدوات الـ 15 (§7.1 و§7.2 و§7.3). تُفحص وسائط النموذج هنا قبل أن تعمل أي خدمة.

هذا هو الجانب الصارم: المخطط الذي يراه النموذج (schemas.py) فضفاض، والتحقق الحقيقي على الخادم. هكذا يعود الخطأ إلى
النموذج برسالة نكتبها نحن ويستطيع أن يصلحه بها.
"""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.db.categories import CATEGORY_NAMES
from app.db.models import CURRENCIES

Category = Literal[tuple(CATEGORY_NAMES)]
Currency = Literal[tuple(CURRENCIES)]


class Arguments(BaseModel):
    """أساس كل النماذج: الوسيط غير المعروف خطأ، فلا يُتجاهل اسم مكتوب خطأً بصمت."""
    model_config = ConfigDict(extra="forbid")


class AddExpense(Arguments):
    """add_expense: يجب أن تكون الفئة إحدى الـ 12. العملة والتاريخ افتراضياً هما العملة الأساسية واليوم."""
    amount: float = Field(gt=0)
    category: Category
    currency: Currency | None = None
    date: str | None = None
    description: str = ""
    goal_name: str | None = None


class Changes(Arguments):
    """الحقول التي يحق للتعديل أن يغيّرها، ولا يتغير إلا ما أُعطي منها."""
    amount: float | None = Field(None, gt=0)
    category: Category | None = None
    currency: Currency | None = None
    date: str | None = None
    description: str | None = None


class EditExpense(Arguments):
    """edit_expense: رقم المصروف وتغييراته، والنتيجة معاينة تنتظر التأكيد (§6.5)."""
    expense_id: int
    changes: Changes


class DeleteExpense(Arguments):
    """delete_expense: رقم المصروف، والنتيجة معاينة تنتظر التأكيد (§6.5)."""
    expense_id: int


class ListExpenses(Arguments):
    """list_expenses: مرشحات اختيارية، حتى 100 سطر."""
    period: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    category: Category | None = None
    member: str | int | None = None
    limit: int = Field(10, ge=1, le=100)


class GetTotal(Arguments):
    """get_total: كلمة فترة (§7.4)، ومرشحا الفئة والعضو اختياريان."""
    period: str
    start_date: str | None = None
    end_date: str | None = None
    category: Category | None = None
    member: str | int | None = None


class GetBreakdown(Arguments):
    """get_breakdown: فترة، موزعة حسب الفئة أو حسب العضو."""
    period: str
    start_date: str | None = None
    end_date: str | None = None
    by: Literal["category", "member"] = "category"


class CompareMonths(Arguments):
    """compare_months: شهران بصيغة YYYY-MM، ويمكن تحديد فئة واحدة."""
    month_a: str
    month_b: str
    category: Category | None = None


class SearchExpenses(Arguments):
    """search_expenses: نص حر للبحث بالمعنى، ضمن آخر 3 أشهر افتراضياً."""
    query: str = Field(min_length=1)
    period: str | None = None
    start_date: str | None = None
    end_date: str | None = None


class CheckBudget(Arguments):
    """check_budget: فئة واحدة أو كلها، للشهر الحالي افتراضياً."""
    category: Category | None = None
    period: str = "this_month"


class SetBudget(Arguments):
    """set_budget: حد لفئة، لشهر واحد أو متكرر (بلا شهر)، والقيمة 0 مسموحة."""
    category: Category
    amount: float = Field(ge=0)
    month: str | None = None
    currency: Currency | None = None


class SetSavingsGoal(Arguments):
    """set_savings_goal: اسم ومبلغ وموعد نهائي (YYYY-MM أو YYYY-MM-DD)."""
    name: str = Field(min_length=1, max_length=100)
    target_amount: float = Field(gt=0)
    deadline: str = Field(min_length=7)
    currency: Currency | None = None


class CheckSavingsGoal(Arguments):
    """check_savings_goal: هدف واحد بالاسم، أو كلها."""
    name: str | None = Field(None, min_length=1)


class GetInsights(Arguments):
    """get_insights: شهر (الحالي افتراضياً)."""
    month: str | None = None


class ConvertCurrency(Arguments):
    """convert_currency: مبلغ وعملتان، تُقرآن باسميهما في المخطط: `from` و`to`."""
    amount: float = Field(gt=0)
    from_: Currency = Field(alias="from")  # الكلمة "from" محجوزة في Python، والنموذج يرسلها باسمها في المخطط
    to: Currency


class AskClarification(Arguments):
    """ask_clarification: السؤال الموجَّه إلى المستخدم وما ينقص."""
    question: str = Field(min_length=1)
    missing_fields: list[str] = Field(min_length=1)  # نص حر: للمعلومة فقط
