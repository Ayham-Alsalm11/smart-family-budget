"""التحويل إلى العملة الأساسية للعائلة (§4، D10)، وبين أي عملتين للأداة `convert_currency` (§7.3).

التحويل بين الليرة القديمة والجديدة ثابت (1 جديدة = 100 قديمة)، ويمر الدولار بسعر العائلة `usd_rate` (ليرات جديدة
لكل دولار). ويُعاد السعر المستعمل حتى يُخزَّن في `rate_to_base`، وحتى يكون لكل مبلغ محوَّل يذكره الوكيل سند من
نتيجة أداة (D3).
"""
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from app.db.models import CURRENCIES, Family
from app.services.errors import MissingFieldsError, ValidationError

CENT = Decimal("0.01")
RATE_STEP = Decimal("1e-10")
MAX_AMOUNT = Decimal("1e12")  # Numeric(14, 2)
MAX_RATE = Decimal("1e10")  # Numeric(20, 10)


def to_money(value: Decimal | int | float | str) -> Decimal:
    """القيمة `value` مقرّبة إلى منزلتين (النصف إلى أعلى)، وهي دقة كل مبلغ مخزَّن."""
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


def parse_amount(value: object, field: str = "amount", allow_zero: bool = False) -> Decimal:
    """مبلغ مالي من وسيط أداة أو من طلب. ترمي MissingFieldsError إذا كان غائباً، وValidationError إذا لم يكن رقماً
    منتهياً، أو كان سالباً (أو صفراً من دون `allow_zero`)، أو لم يتسع له العمود (1e12).
    """
    if value is None or value == "":
        raise MissingFieldsError([field])
    if isinstance(value, bool):
        raise ValidationError(f"invalid {field} {value!r}")
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        raise ValidationError(f"invalid {field} {value!r}") from None
    if not amount.is_finite() or amount < 0 or (amount == 0 and not allow_zero) or amount >= MAX_AMOUNT:
        raise ValidationError(f"invalid {field} {value!r}: must be {'≥' if allow_zero else '>'} 0")
    return to_money(amount)


def parse_rate(value: object, field: str = "usd_rate") -> Decimal:
    """سعر دولار (ليرات جديدة لكل دولار) مقرَّب إلى 10 منازل. ترمي ValidationError ما لم يكن رقماً منتهياً أكبر من 0
    وأصغر من 1e10.
    """
    if isinstance(value, bool):
        raise ValidationError(f"invalid {field} {value!r}", [field])
    try:
        rate = Decimal(str(value))
    except InvalidOperation:
        raise ValidationError(f"invalid {field} {value!r}", [field]) from None
    if not rate.is_finite() or rate <= 0 or rate >= MAX_RATE:
        raise ValidationError(f"invalid {field} {value!r}: must be > 0", [field])
    return rate.quantize(RATE_STEP, rounding=ROUND_HALF_UP)


def validate_currency(currency: str) -> str:
    """تعيد `currency` إذا كانت SYP_OLD أو SYP_NEW أو USD، وإلا ترمي ValidationError."""
    if currency not in CURRENCIES:
        raise ValidationError(f"unknown currency {currency!r}: expected one of {', '.join(CURRENCIES)}")
    return currency


def _in_new_syp(currency: str, usd_rate: Decimal | None) -> Decimal:
    """قيمة وحدة واحدة من `currency` بالليرة الجديدة."""
    if currency == "SYP_NEW":
        return Decimal(1)
    if currency == "SYP_OLD":
        return Decimal("0.01")
    if usd_rate is None:
        raise MissingFieldsError(["usd_rate"], "the family's USD rate is not set; a manager has to set it")
    return Decimal(usd_rate)


def convert(amount: Decimal, currency: str, base_currency: str, usd_rate: Decimal | None) -> tuple[Decimal, Decimal]:
    """تعيد (المبلغ بالعملة الأساسية، rate_to_base)."""
    validate_currency(currency)
    validate_currency(base_currency)
    if currency == base_currency:
        return to_money(amount), Decimal(1)
    rate = _in_new_syp(currency, usd_rate) / _in_new_syp(base_currency, usd_rate)
    return to_money(amount * rate), rate.quantize(RATE_STEP, rounding=ROUND_HALF_UP)


def to_base(amount: Decimal, currency: str, family: Family) -> tuple[Decimal, Decimal]:
    """المبلغ `amount` بالعملة الأساسية للعائلة مع سعره (انظر `convert`)، وترمي MissingFieldsError للدولار بلا سعر."""
    return convert(amount, currency, family.base_currency, family.usd_rate)


def convert_for_family(family: Family, amount: object, from_currency: str, to_currency: str) -> dict:
    """المبلغ `amount` من `from_currency` معبَّراً عنه بـ `to_currency` وبأسعار العائلة. من دون سعر دولار يجيب التحويل
    الذي يحتاجه بـ missing_fields، كما في المصروف. الحقل `rate` هو عدد وحدات `to` لكل وحدة من `from`.
    """
    value = parse_amount(amount)
    validate_currency(from_currency)
    converted, rate = convert(value, from_currency, to_currency, family.usd_rate)
    result = {"amount": value, "from": from_currency, "to": to_currency, "converted": converted, "rate": rate}
    if "USD" in (from_currency, to_currency) and from_currency != to_currency:
        result["usd_rate"] = family.usd_rate  # ليرات جديدة لكل دولار، القيمة التي وضعها المسؤول
    return result
