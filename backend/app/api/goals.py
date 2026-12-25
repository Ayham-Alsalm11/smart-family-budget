"""Savings goals (§8, §7.2): everyone reads them with their progress; a manager creates and cancels them.

The same `services/goals.py` as the agent's tools, so the permissions and the progress cannot differ (§2). A goal of
another family answers 404 (§5).
"""
from decimal import Decimal

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import ResourceId
from app.auth.dependencies import Context, DbSession
from app.services import goals

router = APIRouter(tags=["goals"])


class NewGoal(BaseModel):
    name: str
    target_amount: Decimal
    deadline: str  # YYYY-MM-DD, or YYYY-MM for the last day of that month
    currency: str | None = None  # omitted: the family's base currency


# Every goal of the family with its progress, active ones first.
@router.get("/goals")
def list_goals(session: DbSession, ctx: Context):
    return goals.list_goals(session, ctx)


# Managers only: a new goal, its target converted to the base currency.
@router.post("/goals", status_code=201)
def create_goal(body: NewGoal, session: DbSession, ctx: Context):
    return goals.create_goal(session, ctx, **body.model_dump())


# Managers only: the goal becomes cancelled; nothing is deleted.
@router.delete("/goals/{goal_id}")
def cancel_goal(goal_id: ResourceId, session: DbSession, ctx: Context):
    return goals.cancel_goal(session, ctx, goal_id)
