"""المقيّم الرقمي (§9.3): مقيّم واحد لمشروع التخرج 1 وللوكيل، ومستقل عن كليهما.

لا يستعمل كود التحقق من الأرقام (grounding) الذي في الوكيل عن قصد: وإلا تغيّر المقيّم كلما تغيّر النظام المختبَر.
يسجّل الاثنان قواعد كتابة الأرقام نفسها، لكنهما يجيبان عن سؤالين مختلفين.

- strict: في الرد رقم يساوي المرجع تماماً.
- lenient: رقم يساوي المرجع بعد تقريب المرجع إلى الدقة التي كُتب بها الرقم (النصف إلى أعلى): «183 ألف» مقبول عن
  182,500، و«180 ألف» غير مقبول.

لماذا الاثنان؟ التقريب في الكلام العادي ليس خطأ، لكنه أقل دقة، فنعرض النتيجتين ولا نخفي الفرق.

يُطبَّع النص أولاً: الأرقام العربية، و"," والفراغات بين الآلاف، و"." بين الآلاف كما في "182.500"،
و«ألف/آلاف/تلاف/k»، و«مليون»، والصيغ المحكية «نص مليون» و«ربع مليون» و«مليون ونص» و«مليون و200 ألف». وتُحذف
التواريخ وترقيم القوائم، ولا تطابق النسب المئوية أبداً لأن المرجع هنا مبلغ. وتُهمل الإشارة: يذكر الرد الاتجاه
بالكلمات («تجاوزت بـ 5000»)، فيُقارن المرجع بقيمته المطلقة.
"""
import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٬٫", "01234567890123456789,.")
_GAP = "[    ]"  # فراغ، وفراغ غير قاطع، وفراغ ضيق غير قاطع، وفراغ رفيع
_THOUSAND = "(?:ألف|الف|آلاف|الاف|تلاف|تالاف)"
_MILLION = "(?:مليون|ملايين)"
_MULTIPLIERS = {"ألف": 1000, "الف": 1000, "آلاف": 1000, "الاف": 1000, "تلاف": 1000, "تالاف": 1000, "k": 1000, "K": 1000,
                "مليون": 1_000_000, "ملايين": 1_000_000}
_DATES = re.compile(r"\d{4}-\d{1,2}(?:-\d{1,2})?|\d{1,2}/\d{1,2}/\d{4}|\d{1,2}/\d{4}|\d{4}/\d{1,2}(?:/\d{1,2})?")
_LIST_NUMBER = re.compile(r"(?m)^[ \t]*(?:[-*•][ \t]*)?\d{1,2}[.)][ \t]+")
_MILLION_AND_THOUSANDS = re.compile(rf"(?:(\d+)\s?)?{_MILLION}\s+و\s?(\d+)\s?{_THOUSAND}")
_SPOKEN = ((re.compile(rf"نص\s+{_MILLION}"), "0.5 مليون"), (re.compile(rf"ربع\s+{_MILLION}"), "0.25 مليون"),
           (re.compile(rf"(?<![\d.])\s*{_MILLION}\s+ونص"), " 1.5 مليون"))
_NUMBER = re.compile(
    rf"(?<![\d.,])(\d{{1,3}}(?:(?:,|{_GAP}|\.)\d{{3}})+(?:\.\d+)?|\d+(?:\.\d+)?)(?!\d)"
    rf"(?:{_GAP}?({_THOUSAND}|{_MILLION}|k(?![A-Za-z])|K(?![A-Za-z])))?"
    rf"(?:{_GAP}?([%٪]))?"
)
_DOTS_AS_THOUSANDS = re.compile(r"\d{1,3}(?:\.\d{3})+")


@dataclass(frozen=True)
class Number:
    """رقم وُجد في رد: قيمته، والدقة التي كُتب بها (`step`)، وهل كان نسبة مئوية."""
    value: Decimal
    step: Decimal  # الدقة التي كُتب بها: 1 لـ "182500"، و1000 لـ «183 ألف»، و100000 لـ «1.2 مليون»
    percent: bool = False


def _expand_million_and_thousands(match: re.Match) -> str:
    return f"{int(match.group(1) or 1) * 1_000_000 + int(match.group(2)) * 1000}"


def _normalised(text: str) -> str:
    """النص بعد إعادة كتابة الأرقام العربية والتواريخ وترقيم القوائم والملايين المحكية، جاهزاً لـ _NUMBER."""
    text = _DATES.sub(" ", (text or "").translate(_DIGITS))
    text = _LIST_NUMBER.sub("", text)
    text = _MILLION_AND_THOUSANDS.sub(_expand_million_and_thousands, text)
    for pattern, spoken in _SPOKEN:
        text = pattern.sub(spoken, text)
    return text


def extract_numbers(text: str) -> list[Number]:
    """كل رقم مكتوب في الرد، بالترتيب، على شكل Number مع الدقة التي كُتب بها."""
    numbers = []
    for match in _NUMBER.finditer(_normalised(text)):
        digits, word, percent = match.groups()
        # "182.500" وحدها كتابة سورية لـ 182,500، أما «1.250 مليون» ففيها فاصلة عشرية.
        if _DOTS_AS_THOUSANDS.fullmatch(digits) and not word:
            digits = digits.replace(".", "")
        clean = re.sub(rf",|{_GAP}", "", digits)
        decimals = len(clean.split(".")[1]) if "." in clean else 0
        multiplier = Decimal(_MULTIPLIERS[word]) if word else Decimal(1)
        numbers.append(Number(Decimal(clean) * multiplier, Decimal(1).scaleb(-decimals) * multiplier, bool(percent)))
    return numbers


def _rounds_to(number: Number, reference: Decimal) -> bool:
    """True إذا كان المرجع، مقرَّباً إلى دقة الرقم (النصف إلى أعلى)، يساوي الرقم (القاعدة المتساهلة)."""
    units = (reference / number.step).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return units * number.step == number.value


def score(reply: str, reference: Any) -> dict[str, Any]:
    """`numbers` هي كل الأرقام الموجودة في الرد، ومنها النسب المئوية، حتى يرى القارئ ما رآه المقيّم."""
    target = abs(Decimal(str(reference)))
    numbers = extract_numbers(reply)
    amounts = [number for number in numbers if not number.percent]
    strict = any(number.value == target for number in amounts)
    return {
        "numbers": [format(number.value.normalize(), "f") for number in numbers],
        "has_number": bool(numbers),
        "strict": strict,
        "lenient": strict or any(_rounds_to(number, target) for number in amounts),
    }
