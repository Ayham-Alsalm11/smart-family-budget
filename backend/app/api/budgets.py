"""الميزانيات (§8): يقرأ الجميع الحدود السارية، ولا يضعها إلا المسؤول."""
from decimal import Decimal

from fastapi import APIRouter
from pydantic import BaseModel

from app.auth.dependencies import Context, DbSession
from app.services import budgets

router = APIRouter(tags=["budgets"])


class SetBudget(BaseModel):
    category: str
    amount: Decimal
    month: str | None = None  # إن لم يُرسل: الحد المتكرر للفئة
    currency: str | None = None


# الحد الساري لكل فئة في `month` (الشهر الحالي افتراضياً)، ومن أين أتى (§4).
@router.get("/budgets")
def list_budgets(session: DbSession, ctx: Context, month: str | None = None):
    return budgets.list_budgets(session, ctx, month)


# للمسؤولين فقط (وإلا 403): وضع حد لفئة في شهر معيّن، أو حدها المتكرر.
@router.put("/budgets")
def set_budget(body: SetBudget, session: DbSession, ctx: Context):
    return budgets.set_budget(session, ctx, **body.model_dump())
