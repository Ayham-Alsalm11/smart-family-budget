"""Budgets (§8): anyone reads the effective limits; only a manager sets one."""
from decimal import Decimal

from fastapi import APIRouter
from pydantic import BaseModel

from app.auth.dependencies import Context, DbSession
from app.services import budgets

router = APIRouter(tags=["budgets"])


class SetBudget(BaseModel):
    category: str
    amount: Decimal
    month: str | None = None  # omitted: the recurring limit of the category
    currency: str | None = None


# Every category's effective limit for `month` (current by default) and where it comes from (§4).
@router.get("/budgets")
def list_budgets(session: DbSession, ctx: Context, month: str | None = None):
    return budgets.list_budgets(session, ctx, month)


# Managers only (403 otherwise): set a category's limit for a month, or its recurring limit.
@router.put("/budgets")
def set_budget(body: SetBudget, session: DbSession, ctx: Context):
    return budgets.set_budget(session, ctx, **body.model_dump())
