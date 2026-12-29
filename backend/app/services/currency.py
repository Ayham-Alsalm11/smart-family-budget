"""Conversion to the family's base currency (§4, D10), and between any two currencies for `convert_currency` (§7.3).

Old ↔ new Syrian pound is fixed (1 new = 100 old); USD goes through the family's `usd_rate`
(new SYP per 1 USD). The rate used is returned so that it can be stored in `rate_to_base`, and so that a converted
amount the agent states is backed by a tool result (D3).
"""
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from app.db.models import CURRENCIES, Family
from app.services.errors import MissingFieldsError, ValidationError

CENT = Decimal("0.01")
RATE_STEP = Decimal("1e-10")
MAX_AMOUNT = Decimal("1e12")  # Numeric(14, 2)
MAX_RATE = Decimal("1e10")  # Numeric(20, 10)


def to_money(value: Decimal | int | float | str) -> Decimal:
    """`value` rounded half up to 2 decimals, the precision of every stored amount."""
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


def parse_amount(value: object, field: str = "amount", allow_zero: bool = False) -> Decimal:
    """An amount from a tool argument or a request, as money. Raises MissingFieldsError when it is absent, and
    ValidationError when it is not a finite number, is negative (or zero unless `allow_zero`), or does not fit the
    column (1e12)."""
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
    """A USD rate (new SYP per 1 USD) rounded to 10 decimals. Raises ValidationError unless it is a finite number
    above 0 and under 1e10."""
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
    """`currency` if it is one of SYP_OLD, SYP_NEW, USD; ValidationError otherwise."""
    if currency not in CURRENCIES:
        raise ValidationError(f"unknown currency {currency!r}: expected one of {', '.join(CURRENCIES)}")
    return currency


def _in_new_syp(currency: str, usd_rate: Decimal | None) -> Decimal:
    """Value of one unit of `currency` in new SYP."""
    if currency == "SYP_NEW":
        return Decimal(1)
    if currency == "SYP_OLD":
        return Decimal("0.01")
    if usd_rate is None:
        raise MissingFieldsError(["usd_rate"], "the family's USD rate is not set; a manager has to set it")
    return Decimal(usd_rate)


def convert(amount: Decimal, currency: str, base_currency: str, usd_rate: Decimal | None) -> tuple[Decimal, Decimal]:
    """Returns (amount in base currency, rate_to_base)."""
    validate_currency(currency)
    validate_currency(base_currency)
    if currency == base_currency:
        return to_money(amount), Decimal(1)
    rate = _in_new_syp(currency, usd_rate) / _in_new_syp(base_currency, usd_rate)
    return to_money(amount * rate), rate.quantize(RATE_STEP, rounding=ROUND_HALF_UP)


def to_base(amount: Decimal, currency: str, family: Family) -> tuple[Decimal, Decimal]:
    """`amount` in the family's base currency with its rate (see `convert`); MissingFieldsError for USD without a
    rate."""
    return convert(amount, currency, family.base_currency, family.usd_rate)


def convert_for_family(family: Family, amount: object, from_currency: str, to_currency: str) -> dict:
    """`amount` in `from_currency` expressed in `to_currency` with the family's rates. Without a USD rate, a conversion
    that needs it is missing_fields, as for an expense. `rate` is units of `to` per one unit of `from`."""
    value = parse_amount(amount)
    validate_currency(from_currency)
    converted, rate = convert(value, from_currency, to_currency, family.usd_rate)
    result = {"amount": value, "from": from_currency, "to": to_currency, "converted": converted, "rate": rate}
    if "USD" in (from_currency, to_currency) and from_currency != to_currency:
        result["usd_rate"] = family.usd_rate  # new pounds per dollar, the figure a manager set
    return result
