"""لوحة المعلومات (§8): التقرير الشهري، وتنبيهات ميزانيته، وأهداف الادخار النشطة، وتنبيهات الاتجاه (trend).

بقي `alerts` لتنبيهات الميزانية كما كان قبل الخطوة 8b. وتأتي الأهداف والاتجاهات من الخدمات نفسها التي تستعملها
الأداتان check_savings_goal وget_insights (§7.2).
"""
from fastapi import APIRouter

from app.auth.dependencies import Context, DbSession
from app.services import goals, insights, reports

router = APIRouter(tags=["summary"])


# لوحة `month` (الشهر الحالي افتراضياً): التقرير الشهري مع تنبيهات ميزانيته، والأهداف النشطة، وتنبيهات الاتجاه.
@router.get("/summary")
def summary(session: DbSession, ctx: Context, month: str | None = None):
    report = reports.monthly_report(session, ctx, month)
    return {**report, "goals": goals.check_goals(session, ctx)["goals"],
            "trend_alerts": insights.trend_alerts(session, ctx, report["month"])}
