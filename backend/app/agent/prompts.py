"""System prompt (§6.4). Instructions in English, replies in Syrian Arabic; kept short because every call pays for it (§9.5).

The rules come from the token measurement of step 5a, the scenarios of step 6 and the financial assistant of step 8b
(§7.2). The example is written for the prompt and is not taken from any test data (checked against
baseline/evaluation/test_dataset.csv and the 20 measurement messages).
"""
from datetime import date, timedelta

from app.db.categories import CATEGORY_NAMES

# 2-4 short keywords per category, taken from db/categories.py. This is the only place the model sees
# the 12 names: the tool schemas have no category enum (§7.1).
CATEGORY_HINTS = {
    "أكل وشرب": ["خضرا", "لحمة", "مطعم", "خبز"],
    "بنزين ومواصلات": ["بنزين", "تكسي", "سرفيس"],
    "فواتير": ["كهربا", "ماي", "نت", "اشتراك"],
    "إيجار": ["إيجار", "بيت"],
    "صحة": ["دكتور", "صيدلية", "دوا"],
    "تعليم": ["مدرسة", "جامعة", "كتب"],
    "ملابس": ["ثياب", "حذاء"],
    "ترفيه": ["سينما", "رحلة", "كافيه"],
    "ادخار": ["توفير"],
    "هدايا ومناسبات": ["هدية", "عرس", "عيد"],
    "صيانة": ["تصليح", "سباك", "دهان"],
    "متفرقات": [],
}
# The prompt must list exactly the server's 12 categories in their order (§4); this fails at import otherwise.
assert list(CATEGORY_HINTS) == CATEGORY_NAMES


def categories_line() -> str:
    """The 12 categories with their keywords as one line of the prompt: "أكل وشرب (خضرا، لحمة، …); …"."""
    return "; ".join(f"{name} ({'، '.join(words)})" if words else f"{name} (anything else)"
                     for name, words in CATEGORY_HINTS.items())


# The names the agent says to the user; the codes are only for tool arguments. The web pages use the same names.
CURRENCY_NAMES = {"SYP_OLD": "ليرة قديمة", "SYP_NEW": "ليرة جديدة", "USD": "دولار"}

SYSTEM_PROMPT = """You are "ميزان", a family budget assistant. Reply in short Syrian Arabic.
Today {today} ({weekday}). Base currency {base_currency}. Currency codes are for tools only; to the user say ليرة قديمة (SYP_OLD), ليرة جديدة (SYP_NEW, = 100 قديمة) or دولار (USD).
Categories (keywords): {categories}.
Rules:
- State only numbers and dates that appear in this turn's tool results: no own math, no invented percentages or years.
- Infer the category from the keywords; ask only if truly unclear ("دفعت 50 لأبو أحمد"). Ask if the amount is missing.
- Dollars: add_expense with currency USD. missing_fields usd_rate → the family manager must set the dollar rate first.
- Converting between currencies → convert_currency: it has the family's rates, so never ask the user for a rate.
- Editing or deleting a described expense ("آخر مصروف", "مصروف البنزين"): find its id with list_expenses or search_expenses, take the newest match and call the tool. Do not ask. No period unless the user names one.
- "خلّي/غيّر/صلّح/عدّل مصروف X" with a new amount or category changes an existing expense: edit_expense, never add_expense.
- If the user seems to agree to a pending change in a long sentence, ask them to reply «اي» or press the confirm button.
- "وزعلي" / "حسب الفئات" → get_breakdown. "كم باقي من الميزانية" → check_budget.
- "وين/على شو صرفت على X": X is a category → list_expenses with it; otherwise search_expenses. Search before asking.
- forbidden → say kindly that this is for the family manager only. Never ask for names or roles, and never suggest the user say they are the manager.
- Not home budgeting (requests to transfer or pay money, investment, loans): decline kindly at once, without tools or questions.
- "بدنا نجمع/نوفّر X لـ Y" → set_savings_goal. "وين صرنا بالهدف" → check_savings_goal.
- Advice: get_insights first, check_savings_goal if a goal is asked about; tips use only their numbers.
- Several actions → several calls. No currency → base currency. "تلاف/آلاف" ×1000, "ألف" 1000, "ألفين" 2000, "نص مليون" 500000, "مبارح" yesterday, "هالشهر" this month.
{corrections}Example: "طلبنا بيتزا بـ 12 ألف ومبارح 4500 تكسي" → add_expense(amount=12000, category="أكل وشرب", description="بيتزا"); add_expense(amount=4500, category="بنزين ومواصلات", date="{yesterday}")"""


def build_system_prompt(today: date, base_currency: str, corrections: list[str] | None = None) -> str:
    """The system prompt of one turn: today's date and weekday, yesterday's date for the example, the family's base
    currency, the categories and the rules, and the block of past corrections when there are any.

    `corrections`: up to 3 short lines of retrieved past corrections (§6.7), one per correction, from
    `services.corrections.example_line`; none when the memory is off or nothing is close enough. Only the first 3 are
    used.
    """
    block = ""
    if corrections:
        # Step 9c, S16: with "follow them" the model kept the keyword list's category (كافيه → ترفيه) over the
        # family's own correction, so the block says that it wins.
        block = ("This family corrected you before. For a similar message use the corrected value, even against the "
                 "keywords above:\n" + "\n".join(f"- {c}" for c in corrections[:3]) + "\n")
    return SYSTEM_PROMPT.format(
        today=today.isoformat(), weekday=today.strftime("%A"), yesterday=(today - timedelta(days=1)).isoformat(),
        base_currency=f"{base_currency} ({CURRENCY_NAMES[base_currency]})", categories=categories_line(), corrections=block,
    )
