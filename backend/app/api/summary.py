"""The dashboard (§8): the monthly report, its budget alerts, the active savings goals and the trend alerts.

`alerts` stays the budget alerts, as before step 8b; goals and trends come from the same services as the agent's
check_savings_goal and get_insights (§7.2).
"""
from fastapi import APIRouter

from app.auth.dependencies import Context, DbSession
from app.services import goals, insights, reports

router = APIRouter(tags=["summary"])


# The dashboard of `month` (current by default): the monthly report with its budget alerts, the active goals and the
# trend alerts.
@router.get("/summary")
def summary(session: DbSession, ctx: Context, month: str | None = None):
    report = reports.monthly_report(session, ctx, month)
    return {**report, "goals": goals.check_goals(session, ctx)["goals"],
            "trend_alerts": insights.trend_alerts(session, ctx, report["month"])}
