"""convert_currency (§7.3, step 9c decision G): read-only, for every member, with the family's rates; the result
carries the rate used, so that a converted number in the reply is grounded (D3)."""
import json

import pytest

from app.agent.grounding import ungrounded_numbers
from app.db.models import Expense, Family
from app.services.currency import convert_for_family
from app.tools.dispatch import ToolDeps, dispatch
from app.tools.schemas import TOOL_NAMES, TOOL_SCHEMAS

from conftest import ctx_for, make_family, make_member


def convert(session, ctx, **arguments):
    return dispatch("convert_currency", arguments, ctx, ToolDeps(session))


def test_it_is_the_fifteenth_tool_with_a_short_strict_schema():
    assert len(TOOL_SCHEMAS) == 15 and TOOL_NAMES[14] == "convert_currency"
    parameters = TOOL_SCHEMAS[14]["function"]["parameters"]
    assert parameters["required"] == ["amount", "from", "to"]
    assert parameters["properties"]["from"]["enum"] == ["SYP_NEW", "SYP_OLD", "USD"] == \
        sorted(parameters["properties"]["to"]["enum"])
    assert len(json.dumps(TOOL_SCHEMAS[14], ensure_ascii=False)) < 400


@pytest.mark.parametrize("amount, source, target, converted, rate", [
    (50, "USD", "SYP_NEW", 5500, 110),
    (50, "USD", "SYP_OLD", 550000, 11000),
    (300000, "SYP_OLD", "SYP_NEW", 3000, 0.01),
    (30, "SYP_NEW", "SYP_OLD", 3000, 100),
    (11000, "SYP_NEW", "USD", 100, 0.0090909091),
    (7, "SYP_NEW", "SYP_NEW", 7, 1),
])
def test_conversions_with_the_familys_rates(session, member_ctx, amount, source, target, converted, rate):
    """usd_rate of the test family is 110 new pounds per dollar."""
    result = convert(session, member_ctx, amount=amount, **{"from": source}, to=target)
    assert result.ok, result.error
    data = json.loads(result.to_json())["data"]
    assert (data["converted"], data["rate"]) == (converted, rate)
    assert (data["amount"], data["from"], data["to"]) == (amount, source, target)
    assert ("usd_rate" in data) == ("USD" in (source, target) and source != target)


def test_usd_without_a_rate_is_missing_fields(session):
    family = make_family(session, usd_rate=None)
    ctx = ctx_for(make_member(session, family, "mother", "member"))
    result = convert(session, ctx, amount=50, **{"from": "USD"}, to="SYP_NEW")
    assert result.code == "missing_fields" and result.error["missing_fields"] == ["usd_rate"]
    assert convert(session, ctx, amount=500, **{"from": "SYP_OLD"}, to="SYP_NEW").ok, "pounds need no USD rate"


@pytest.mark.parametrize("arguments", [
    {"amount": 0, "from": "USD", "to": "SYP_NEW"},
    {"amount": 5, "from": "EUR", "to": "SYP_NEW"},
    {"amount": 5, "from": "USD"},
    {"amount": 5, "from_": "USD", "to": "SYP_NEW"},
    {"amount": 5, "from": "USD", "to": "SYP_NEW", "family_id": 2},
])
def test_wrong_arguments(session, member_ctx, arguments):
    assert convert(session, member_ctx, **arguments).code in ("invalid_args", "missing_fields")


def test_it_writes_nothing(session, manager_ctx):
    before = (session.query(Expense).count(), session.get(Family, manager_ctx.family_id).usd_rate)
    assert convert(session, manager_ctx, amount=50, **{"from": "USD"}, to="SYP_NEW").ok
    assert (session.query(Expense).count(), session.get(Family, manager_ctx.family_id).usd_rate) == before


def test_the_converted_number_is_grounded(session, member_ctx):
    text = convert(session, member_ctx, amount=50, **{"from": "USD"}, to="SYP_NEW").to_json()
    assert ungrounded_numbers("50 دولار = 5,500 ليرة جديدة، بسعر 110", [text], "قديش 50 دولار؟") == []


def test_the_service_alone(family):
    result = convert_for_family(family, "2.5", "USD", "SYP_NEW")
    assert result["converted"] == 275 and result["usd_rate"] == 110
