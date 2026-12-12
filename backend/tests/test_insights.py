"""Insights (§7.2, step 8b decision G): budget alerts, trend alerts over the same days, and the top categories.
The average is over the earlier months that have spending, rounded to a whole amount."""
from datetime import date
from decimal import Decimal

import pytest

from app.services import budgets, expenses, insights

FOOD, FUEL, FUN, BILLS = "أكل وشرب", "بنزين ومواصلات", "ترفيه", "فواتير"


def spend(session, ctx, amount, category, day):
    expenses.add_expense(session, ctx, amount=amount, category=category, expense_date=day)


def history(session, ctx, amount=1000, category=FOOD, months=((2026, 10), (2026, 9), (2026, 8)), day=2):
    for year, month in months:
        spend(session, ctx, amount, category, date(year, month, day))


def test_budget_alerts_at_80_and_100_percent(session, manager_ctx):
    for category in (FUN, FUEL, BILLS):
        budgets.set_budget(session, manager_ctx, category=category, amount=10000)
    spend(session, manager_ctx, 7900, BILLS, date(2026, 11, 1))
    spend(session, manager_ctx, 8000, FUN, date(2026, 11, 1))
    spend(session, manager_ctx, 10000, FUEL, date(2026, 11, 2))
    alerts = insights.get_insights(session, manager_ctx)["budget_alerts"]
    assert {(a["category"], a["status"]) for a in alerts} == {(FUN, "warning"), (FUEL, "over")}
    check = budgets.check_budget(session, manager_ctx)["categories"]
    assert alerts == budgets.budget_alerts(check), "the same rule as check_budget"


def test_a_trend_alert_from_30_percent_above_the_average(session, manager_ctx):
    history(session, manager_ctx)
    spend(session, manager_ctx, 1300, FOOD, date(2026, 11, 2))
    (alert,) = insights.get_insights(session, manager_ctx, threshold=0.3)["trend_alerts"]
    assert alert == {"category": FOOD, "spent": Decimal("1300.00"), "average": Decimal("1000.00"),
                     "change_percent": Decimal("30.0")}


def test_no_trend_alert_just_below_the_threshold(session, manager_ctx):
    history(session, manager_ctx)
    spend(session, manager_ctx, 1299, FOOD, date(2026, 11, 2))
    assert insights.get_insights(session, manager_ctx, threshold=0.3)["trend_alerts"] == []


def test_the_threshold_comes_from_the_settings(session, manager_ctx, monkeypatch):
    from app.settings import get_settings
    history(session, manager_ctx)
    spend(session, manager_ctx, 1200, FOOD, date(2026, 11, 2))
    monkeypatch.setattr(get_settings(), "trend_threshold", 0.2)
    assert [a["category"] for a in insights.trend_alerts(session, manager_ctx)] == [FOOD]


def test_one_month_of_history_is_not_enough(session, manager_ctx):
    history(session, manager_ctx, amount=3000, months=((2026, 10),))
    spend(session, manager_ctx, 9000, FOOD, date(2026, 11, 2))
    result = insights.get_insights(session, manager_ctx)
    assert result["trend_alerts"] == [] and "1 of the 3" in result["trend_note"]
    history(session, manager_ctx, amount=1, category=FUEL, months=((2026, 8),), day=25)
    result = insights.get_insights(session, manager_ctx)
    assert "trend_note" not in result and [a["category"] for a in result["trend_alerts"]] == [FOOD], \
        "any spending in a second month counts, even late in the month"


def test_the_average_covers_the_same_days_only(session, manager_ctx):
    """Today is 4 November: a large expense on the 10th of earlier months is outside the 4 days compared."""
    history(session, manager_ctx)
    history(session, manager_ctx, amount=50000, day=10)
    spend(session, manager_ctx, 1500, FOOD, date(2026, 11, 3))
    spend(session, manager_ctx, 99999, FOOD, date(2026, 11, 20))  # later this month: not yet "to date"
    result = insights.get_insights(session, manager_ctx)
    assert result["days"] == {"from": "2026-11-01", "to": "2026-11-04"}
    (alert,) = result["trend_alerts"]
    assert (alert["spent"], alert["average"]) == (Decimal("1500.00"), Decimal("1000.00"))


def test_a_past_month_is_compared_whole(session, manager_ctx):
    history(session, manager_ctx, months=((2026, 9), (2026, 8), (2026, 7)), day=28)
    spend(session, manager_ctx, 2000, FOOD, date(2026, 10, 30))
    result = insights.get_insights(session, manager_ctx, month="2026-10")
    assert result["days"] == {"from": "2026-10-01", "to": "2026-10-31"}
    assert [(a["category"], a["spent"], a["average"]) for a in result["trend_alerts"]] == [
        (FOOD, Decimal("2000.00"), Decimal("1000.00"))]
    assert insights.get_insights(session, manager_ctx, month="last_month")["month"] == "2026-10"


def test_a_category_without_history_gets_no_trend(session, manager_ctx):
    history(session, manager_ctx)
    spend(session, manager_ctx, 50000, FUN, date(2026, 11, 1))
    assert insights.get_insights(session, manager_ctx)["trend_alerts"] == []


def test_top_three_categories_with_share_and_average(session, manager_ctx):
    history(session, manager_ctx, amount=3000)
    history(session, manager_ctx, amount=600, category=FUEL)
    for amount, category in ((5000, FOOD), (3000, FUEL), (1500, FUN), (500, BILLS)):
        spend(session, manager_ctx, amount, category, date(2026, 11, 1))
    result = insights.get_insights(session, manager_ctx)
    assert result["total"] == Decimal("10000.00") and result["currency"] == "SYP_OLD"
    assert result["top_categories"] == [
        {"category": FOOD, "spent": Decimal("5000.00"), "share_percent": Decimal("50.0"),
         "average_3_months": Decimal("3000.00")},
        {"category": FUEL, "spent": Decimal("3000.00"), "share_percent": Decimal("30.0"),
         "average_3_months": Decimal("600.00")},
        {"category": FUN, "spent": Decimal("1500.00"), "share_percent": Decimal("15.0"),
         "average_3_months": Decimal("0")},
    ]


def test_members_see_the_family_insights(session, manager_ctx, member_ctx):
    spend(session, manager_ctx, 5000, FOOD, date(2026, 11, 1))
    assert insights.get_insights(session, member_ctx)["total"] == Decimal("5000.00")


@pytest.mark.parametrize("month", ["2026-13", "November", "2026-1"])
def test_an_invalid_month(session, manager_ctx, month):
    from app.services.errors import ValidationError
    with pytest.raises(ValidationError):
        insights.get_insights(session, manager_ctx, month=month)


def test_the_average_is_over_the_months_with_spending(session, manager_ctx):
    """Two earlier months of 20,000 and the same this month: no alert. Dividing by 3 gave 13,333.33 and a false
    "53.8 % above the average" in S13 on Groq."""
    history(session, manager_ctx, amount=20000, months=((2026, 10), (2026, 9)))
    spend(session, manager_ctx, 20000, FOOD, date(2026, 11, 2))
    result = insights.get_insights(session, manager_ctx)
    assert result["trend_alerts"] == []
    assert result["top_categories"][0]["average_3_months"] == Decimal("20000.00")


def test_the_average_is_rounded_to_a_whole_amount(session, manager_ctx):
    for amount, month in ((1000, 10), (1001, 9), (1001, 8)):
        spend(session, manager_ctx, amount, FOOD, date(2026, month, 2))
    spend(session, manager_ctx, 5000, FOOD, date(2026, 11, 2))
    result = insights.get_insights(session, manager_ctx)
    assert result["top_categories"][0]["average_3_months"] == Decimal("1001.00")
    (alert,) = result["trend_alerts"]
    assert alert["average"] == Decimal("1001.00") and alert["change_percent"] == Decimal("399.5")
