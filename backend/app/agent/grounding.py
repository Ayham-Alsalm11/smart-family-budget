"""التحقق من الأرقام (grounding) (§6.9): إيجاد الأرقام الواردة في الرد النهائي ولا تدعمها نتائج أدوات هذا الدور.

لماذا؟ لأن النموذج اللغوي قد يخترع رقماً يبدو معقولاً، والرقم الخاطئ في تطبيق ميزانية أسوأ من غياب الجواب. القاعدة
في المشروع (D3): كل رقم يحسبه SQL داخل أداة، والنموذج ينقله فقط. هذا الملف يتحقق من ذلك بالكود، بلا نموذج ثانٍ.

أين يدخل في رحلة الرسالة؟ بعد أن يكتب النموذج رده وقبل أن يصل إلى المستخدم. تستدعيه agent/loop.py، فإن وجد أرقاماً
بلا سند أعادت الحلقة الرد إلى النموذج ليصلحه مرة واحدة فقط، لأن كل محاولة تكلّف طلباً ورموزاً (tokens) من الحصة
المجانية. وما بقي بعدها يُسجَّل في tool_log ليحصيه التقييم.

جهة الرد:
- تُوحَّد الأرقام العربية (٠–٩) والفاصلتان "٬" و"," والفراغات بين كل ثلاث خانات («١٥ ٠٠٠» = 15000).
- «ألف/آلاف/تلاف/k» تضرب بـ 1,000 و«مليون» بـ 1,000,000 («15 ألف» = 15000، و"26k" = 26000).
- يُهمَل ترقيم القوائم في أول السطر ("1." و"2)").
- يحتفظ كل رقم بالدقة التي كُتب بها، فتُقبل القيمة المقرّبة: «183 ألف» عن 182,500، و"65%" عن 65.4.
- يجب أن تطابق النسبة المئوية نسبةً في النتائج، أو حاصل قسمة رقمين من كائن (object) النتيجة نفسه، بفارق ±0.1 (أو
  بقدر الدقة المكتوبة).
- لا تُقبل السنة (2000–2100) إلا إذا وردت في تاريخ من النتائج، فتُكشف السنة الخاطئة أيضاً.

جهة الأدوات: كل رقم في النتائج، وأجزاء كل تاريخ، والنسب داخل كل كائن. ورسالة المستخدم الحالية تُحسب سنداً أيضاً:
تكرار رقم قاله المستخدم ليس اختراعاً.

تعمل correct_years أولاً، وتصلح بالكود الخطأ الوحيد الذي لا يحتاج إلى طلب إصلاح: تاريخ يومه وشهره موجودان في
النتائج لكن بسنة أخرى.
"""
import json
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from itertools import permutations
from typing import Any

# الأرقام العربية (٠–٩) والفارسية (۰–۹) إلى 0–9، والفاصلة العربية للآلاف "٬" إلى ","، والعشرية "٫" إلى ".".
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٬٫", "01234567890123456789,.")
_LIST_NUMBER = re.compile(r"(?m)^[ \t]*(?:[-*•][ \t]*)?\d{1,2}[.)][ \t]+")
_MULTIPLIERS = {"ألف": 1000, "الف": 1000, "آلاف": 1000, "الاف": 1000, "تلاف": 1000, "k": 1000, "K": 1000,
                "مليون": 1_000_000, "ملايين": 1_000_000}
_NUMBER = re.compile(
    r"(?<![\d.])(\d{1,3}(?:[,   ]\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)(?!\d)"
    r"(?:[  ]?(ألف|الف|آلاف|الاف|تلاف|مليون|ملايين|k(?![A-Za-z])|K(?![A-Za-z])))?"
    r"(?:[  ]?([%٪]))?"
)
_DATE = re.compile(r"\b(\d{4})-(\d{2})(?:-(\d{2}))?\b")
_FULL_DATE = re.compile(r"(?<![0-9٠-٩۰-۹-])[0-9٠-٩۰-۹]{4}-[0-9٠-٩۰-۹]{2}-[0-9٠-٩۰-۹]{2}(?![0-9٠-٩۰-۹])")
_PLAIN = re.compile(r"\d+(?:\.\d+)?")
PERCENT_TOLERANCE = Decimal("0.1")


@dataclass(frozen=True)
class ShownNumber:
    """رقم كما كُتب في الرد: قيمته، والدقة التي كُتب بها (step)، وهل هو نسبة مئوية."""
    value: Decimal
    step: Decimal  # الدقة كما كُتبت: 1 للرقم "15000"، و1000 للرقم "26k"، و0.1 للرقم "61.7"
    percent: bool

    @property
    def is_year(self) -> bool:
        """True لعدد صحيح بين 2000 و2100 ليس نسبة مئوية: يُقارن بالتواريخ لا بالمبالغ."""
        return not self.percent and self.step == 1 and 2000 <= self.value <= 2100


def shown_numbers(text: str) -> list[ShownNumber]:
    """كل رقم مكتوب في text بعد التطبيع (الأرقام والفواصل وألف/مليون)، وبلا ترقيم القوائم."""
    text = _LIST_NUMBER.sub("", (text or "").translate(_DIGITS))
    numbers = []
    for match in _NUMBER.finditer(text):
        digits, word, percent = match.groups()
        clean = re.sub(r"[,   ]", "", digits)
        try:
            value = Decimal(clean)
        except InvalidOperation:
            continue
        decimals = len(clean.split(".")[1]) if "." in clean else 0
        multiplier = Decimal(_MULTIPLIERS[word]) if word else Decimal(1)
        numbers.append(ShownNumber(value * multiplier, Decimal(1).scaleb(-decimals) * multiplier, bool(percent)))
    return numbers


def extract_numbers(text: str) -> set[Decimal]:
    """قيم كل الأرقام في text. تستعملها فحوص run_scenarios، وrun_rq1 لعدّ الأرقام في الردود."""
    return {n.value for n in shown_numbers(text)}


@dataclass
class Evidence:
    """ما تدعمه نتائج الأدوات: قيم عادية، ونسب مئوية (واردة أو محسوبة)، وسنوات التواريخ."""
    values: set[Decimal]
    percents: set[Decimal]
    years: set[int]


def _number(value: Any) -> Decimal | None:
    """رقم JSON على شكل Decimal، أو None لأي شيء آخر (ومنه القيم المنطقية، لأن bool في Python نوع من int)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return Decimal(str(value))


def _collect(node: Any, evidence: Evidence) -> None:
    """تضيف إلى evidence ما تدعمه قيمة JSON واحدة، بشكل تعاودي (recursive): أرقامها؛ والأرقام التي في اسم مفتاحها
    "percent" أو "share" كنسب مئوية؛ ونسب أرقام الكائن نفسه بعضها إلى بعض كنسب مئوية؛ وفي النصوص: الأرقام وسنوات
    التواريخ.
    """
    if isinstance(node, dict):
        direct = []
        for key, value in node.items():
            number = _number(value)
            if number is not None:
                direct.append(number)
                if "percent" in key or "share" in key:
                    evidence.percents.add(number)
            else:
                _collect(value, evidence)
        evidence.values.update(direct)
        # نسبة رقمين من كائن واحد مقبولة لأن للرقمين معنى مشتركاً (المصروف من الحد مثلاً). أما رقمان من نتيجتين
        # مختلفتين فلا، وإلا وُجد سند لأي نسبة تقريباً.
        for a, b in permutations(direct, 2):
            if b != 0:
                evidence.percents.add(a / b * 100)
    elif isinstance(node, list):
        for item in node:
            _collect(item, evidence)
    elif isinstance(node, str):
        for match in _DATE.finditer(node):
            evidence.years.add(int(match.group(1)))
        evidence.values.update(Decimal(n) for n in _PLAIN.findall(node.translate(_DIGITS)))
    else:
        number = _number(node)
        if number is not None:
            evidence.values.add(number)


def collect_evidence(tool_results: list[str]) -> Evidence:
    """سند كل نتائج أدوات هذا الدور. النتيجة التي ليست JSON تُقرأ نصاً."""
    evidence = Evidence(set(), set(), set())
    for text in tool_results:
        try:
            _collect(json.loads(text), evidence)
        except ValueError:
            _collect(text, evidence)
    return evidence


def _close(number: ShownNumber, candidates: set[Decimal], tolerance: Decimal) -> bool:
    """المقارنة بلا إشارة: الرد يذكر الاتجاه بالكلمات («نقص 61.7%» عن -61.7)."""
    return any(abs(abs(number.value) - abs(c)) <= tolerance for c in candidates)


def correct_years(reply: str, tool_results: list[str], user_message: str = "") -> tuple[str, list[dict[str, str]]]:
    """تعيد إلى تواريخ الرد السنة الصحيحة من النتائج (§6.9)، وترجع الرد وما تغيّر فيه.

    يكتب النموذج كثيراً 2024 بدل 2026 (السيناريو S6)، وكان ذلك يكلّف طلب إصلاح في كل مرة. يبقى التاريخ كما هو إذا
    كتبته النتائج أو كتبه المستخدم، وكذلك إذا ورد يومه وشهره في النتائج بسنتين مختلفتين: هذا ممكن في سجل من 12
    شهراً، وعندها لا يعرف المقصودَ إلا النموذج.
    """
    found = {match.group().translate(_DIGITS) for text in tool_results for match in _FULL_DATE.finditer(text)}
    said = {match.group().translate(_DIGITS) for match in _FULL_DATE.finditer(user_message)}
    corrections = []

    def fix(match: re.Match) -> str:
        shown = match.group().translate(_DIGITS)
        same_day = [day for day in found if day[5:] == shown[5:]]
        if shown in found or shown in said or len(same_day) != 1:
            return match.group()
        corrections.append({"from": shown, "to": same_day[0]})
        return same_day[0]

    return _FULL_DATE.sub(fix, reply), corrections


def ungrounded_numbers(reply: str, tool_results: list[str], user_message: str = "") -> list[Decimal]:
    """أرقام reply التي لا يدعمها شيء، مرتبة. السند هو نتائج الأدوات ورسالة المستخدم نفسها. يُقبل الرقم إذا كان بعيداً
    عن قيمة مدعومة بنصف دقته المكتوبة على الأكثر (بلا اعتبار للإشارة)، وتُقبل النسبة بفارق ±0.1 أو نصف دقتها، ولا
    تُقبل السنة إلا إذا وردت في تاريخ من النتائج أو في رسالة المستخدم.
    """
    evidence = collect_evidence(tool_results)
    for number in shown_numbers(user_message):
        (evidence.percents if number.percent else evidence.values).add(number.value)
        if number.is_year:
            evidence.years.add(int(number.value))
    flagged = set()
    for number in shown_numbers(reply):
        # نصف خطوة الدقة هو مجال التقريب: «183 ألف» خطوتها 1000، فتغطي من 182,500 إلى 183,500.
        half_step = number.step / 2
        if number.percent:
            ok = _close(number, evidence.percents, max(PERCENT_TOLERANCE, half_step))
        elif number.is_year:
            ok = int(number.value) in evidence.years
        else:
            ok = _close(number, evidence.values, half_step)
        if not ok:
            flagged.add(number.value)
    return sorted(flagged)
