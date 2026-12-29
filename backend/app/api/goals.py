"""أهداف الادخار (§8 و§7.2): يقرؤها الجميع مع تقدمها، وينشئها المسؤول ويلغيها.

تستعمل `services/goals.py` نفسها التي تستعملها أدوات الوكيل، فلا يمكن أن تختلف الصلاحيات أو حساب التقدم بين
الطريقين (§2). هدف عائلة أخرى يجيب بـ 404 (§5).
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
    deadline: str  # YYYY-MM-DD، أو YYYY-MM لآخر يوم من ذلك الشهر
    currency: str | None = None  # إن لم تُرسل: العملة الأساسية للعائلة


# كل أهداف العائلة مع تقدمها، والنشطة أولاً.
@router.get("/goals")
def list_goals(session: DbSession, ctx: Context):
    return goals.list_goals(session, ctx)


# للمسؤولين فقط: هدف جديد، ويُحوَّل مبلغه إلى العملة الأساسية.
@router.post("/goals", status_code=201)
def create_goal(body: NewGoal, session: DbSession, ctx: Context):
    return goals.create_goal(session, ctx, **body.model_dump())


# للمسؤولين فقط: يصير الهدف ملغى، ولا يُحذف شيء.
@router.delete("/goals/{goal_id}")
def cancel_goal(goal_id: ResourceId, session: DbSession, ctx: Context):
    return goals.cancel_goal(session, ctx, goal_id)
