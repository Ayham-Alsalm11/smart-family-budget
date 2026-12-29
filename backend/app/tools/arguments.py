"""Argument models of the 15 tools (§7.1, §7.2, §7.3). The model's arguments are validated here before any service
runs."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.db.categories import CATEGORY_NAMES
from app.db.models import CURRENCIES

Category = Literal[tuple(CATEGORY_NAMES)]
Currency = Literal[tuple(CURRENCIES)]


class Arguments(BaseModel):
    """The base of every model: an unknown argument is an error, so a misspelled name is never silently dropped."""
    model_config = ConfigDict(extra="forbid")


class AddExpense(Arguments):
    """add_expense: the category must be one of the 12; currency and date default to the base currency and today."""
    amount: float = Field(gt=0)
    category: Category
    currency: Currency | None = None
    date: str | None = None
    description: str = ""
    goal_name: str | None = None


class Changes(Arguments):
    """The fields an edit may change; only those given are changed."""
    amount: float | None = Field(None, gt=0)
    category: Category | None = None
    currency: Currency | None = None
    date: str | None = None
    description: str | None = None


class EditExpense(Arguments):
    """edit_expense: the expense's id and its changes; the result is a preview to confirm (§6.5)."""
    expense_id: int
    changes: Changes


class DeleteExpense(Arguments):
    """delete_expense: the expense's id; the result is a preview to confirm (§6.5)."""
    expense_id: int


class ListExpenses(Arguments):
    """list_expenses: optional filters, up to 100 rows."""
    period: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    category: Category | None = None
    member: str | int | None = None
    limit: int = Field(10, ge=1, le=100)


class GetTotal(Arguments):
    """get_total: a period keyword (§7.4) and optional category and member filters."""
    period: str
    start_date: str | None = None
    end_date: str | None = None
    category: Category | None = None
    member: str | int | None = None


class GetBreakdown(Arguments):
    """get_breakdown: a period, grouped by category or by member."""
    period: str
    start_date: str | None = None
    end_date: str | None = None
    by: Literal["category", "member"] = "category"


class CompareMonths(Arguments):
    """compare_months: two months as YYYY-MM, optionally one category."""
    month_a: str
    month_b: str
    category: Category | None = None


class SearchExpenses(Arguments):
    """search_expenses: free text to search by meaning, within the last 3 months by default."""
    query: str = Field(min_length=1)
    period: str | None = None
    start_date: str | None = None
    end_date: str | None = None


class CheckBudget(Arguments):
    """check_budget: one category or all, for the current month by default."""
    category: Category | None = None
    period: str = "this_month"


class SetBudget(Arguments):
    """set_budget: a limit for a category, for one month or recurring (no month); 0 is allowed."""
    category: Category
    amount: float = Field(ge=0)
    month: str | None = None
    currency: Currency | None = None


class SetSavingsGoal(Arguments):
    """set_savings_goal: a name, a target and a deadline (YYYY-MM or YYYY-MM-DD)."""
    name: str = Field(min_length=1, max_length=100)
    target_amount: float = Field(gt=0)
    deadline: str = Field(min_length=7)
    currency: Currency | None = None


class CheckSavingsGoal(Arguments):
    """check_savings_goal: one goal by name, or all of them."""
    name: str | None = Field(None, min_length=1)


class GetInsights(Arguments):
    """get_insights: a month (current by default)."""
    month: str | None = None


class ConvertCurrency(Arguments):
    """convert_currency: an amount and two currencies, read under the schema names `from` and `to`."""
    amount: float = Field(gt=0)
    from_: Currency = Field(alias="from")  # "from" is a Python keyword; the model sends it under its schema name
    to: Currency


class AskClarification(Arguments):
    """ask_clarification: the question for the user and what is missing."""
    question: str = Field(min_length=1)
    missing_fields: list[str] = Field(min_length=1)  # free text: informational only
