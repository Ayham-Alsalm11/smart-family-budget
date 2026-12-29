"""الـ system prompt (§6.4). التعليمات بالإنكليزية والردود بالعربية السورية، والنص قصير لأن كل استدعاء للنموذج يدفع
ثمنه (§9.5).

أين يدخل؟ هو أول رسالة في كل طلب إلى النموذج، يُبنى من جديد في كل دور لأن فيه تاريخ اليوم وعملة العائلة وتصحيحاتها
المشابهة.

ما ليس فيه: الصلاحيات. القاعدة عن forbidden هنا للصياغة اللطيفة فقط، أما المنع نفسه ففي طبقة الخدمات (§5)، لأن النص
يمكن أن يتجاهله النموذج أو أن يلتف عليه المستخدم.

جاءت القواعد من قياس الرموز في الخطوة 5a، ومن سيناريوهات الخطوة 6، ومن المساعد المالي في الخطوة 8b (§7.2). المثال
مكتوب خصيصاً للـ prompt وليس من أي بيانات اختبار (قورن مع baseline/evaluation/test_dataset.csv ومع رسائل القياس
العشرين)، حتى لا يعطي النموذج أفضلية في التقييم.
"""
from datetime import date, timedelta

from app.db.categories import CATEGORY_NAMES

# 2 إلى 4 كلمات مفتاحية قصيرة لكل فئة، من db/categories.py. هذا هو الموضع الوحيد الذي يرى فيه النموذج أسماء الفئات الـ
# 12: لا قائمة فئات (enum) في مخططات الأدوات (§7.1).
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
# يجب أن يسرد الـ prompt فئات الخادم الـ 12 نفسها وبترتيبها (§4)، وإلا فشل الاستيراد (import) هنا فوراً.
assert list(CATEGORY_HINTS) == CATEGORY_NAMES


def categories_line() -> str:
    """الفئات الـ 12 مع كلماتها المفتاحية في سطر واحد من الـ prompt: "أكل وشرب (خضرا، لحمة، …); …"."""
    return "; ".join(f"{name} ({'، '.join(words)})" if words else f"{name} (anything else)"
                     for name, words in CATEGORY_HINTS.items())


# الأسماء التي يقولها الوكيل للمستخدم، أما الرموز فلوسائط الأدوات فقط. تستعمل صفحات الويب الأسماء نفسها.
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
    """الـ system prompt لدور واحد: تاريخ اليوم واسمه، وتاريخ أمس للمثال، والعملة الأساسية للعائلة، والفئات والقواعد،
    وكتلة التصحيحات السابقة إن وُجدت.

    corrections: حتى 3 أسطر قصيرة من التصحيحات السابقة المسترجعة (§6.7)، سطر لكل تصحيح، من
    services.corrections.example_line. ولا شيء إذا كانت الذاكرة مطفأة أو لم يكن هناك تصحيح قريب بما يكفي. لا
    يُستعمل إلا أول 3.
    """
    block = ""
    if corrections:
        # الخطوة 9c، السيناريو S16: مع عبارة "follow them" أبقى النموذج فئة قائمة الكلمات المفتاحية (كافيه → ترفيه)
        # وتجاهل تصحيح العائلة نفسها، لذلك تنص الكتلة على أن التصحيح هو الأقوى.
        block = ("This family corrected you before. For a similar message use the corrected value, even against the "
                 "keywords above:\n" + "\n".join(f"- {c}" for c in corrections[:3]) + "\n")
    return SYSTEM_PROMPT.format(
        today=today.isoformat(), weekday=today.strftime("%A"), yesterday=(today - timedelta(days=1)).isoformat(),
        base_currency=f"{base_currency} ({CURRENCY_NAMES[base_currency]})", categories=categories_line(), corrections=block,
    )
