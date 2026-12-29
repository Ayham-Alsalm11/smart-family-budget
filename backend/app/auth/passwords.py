"""قواعد كلمات السر وتجزئتها بـ bcrypt (§5). تُطبَّق القواعد عند اختيار كلمة السر، لا عند الدخول.

لماذا bcrypt؟ لأنه بطيء عن قصد ويضيف قيمة عشوائية (salt) لكل كلمة سر، فيصعب تخمين الكلمات حتى لو تسربت قاعدة
البيانات.
"""
from functools import lru_cache

import bcrypt

from app.services.errors import ValidationError

MIN_CHARACTERS = 8
MAX_BYTES = 72  # حد bcrypt محسوباً بترميز UTF-8: الحرف العربي يأخذ بايتين
ROUNDS = 12


def _encoded(password: str) -> bytes | None:
    """بايتات UTF-8، أو None لنص ليس له شكل UTF-8 (نصف زوج surrogate منفرد جاء من JSON)."""
    try:
        return password.encode("utf-8")
    except UnicodeEncodeError:
        return None


def validate_password(password: str) -> None:
    """قواعد كلمة السر الجديدة: 8 أحرف على الأقل، وUTF-8 صالح، و72 بايتاً على الأكثر (حد bcrypt). ترمي ValidationError
    برسالة عربية للمستخدم.
    """
    if len(password) < MIN_CHARACTERS:
        raise ValidationError(f"كلمة المرور قصيرة: {MIN_CHARACTERS} أحرف على الأقل.", ["password"])
    encoded = _encoded(password)
    if encoded is None:
        raise ValidationError("كلمة المرور فيها رموز غير صالحة.", ["password"])
    if len(encoded) > MAX_BYTES:
        raise ValidationError(f"كلمة المرور طويلة: الحد {MAX_BYTES} بايت، والحرف العربي بايتان.", ["password"])


def hash_password(password: str) -> str:
    """تجزئة bcrypt (12 دورة) لكلمة سر قبلتها `validate_password`."""
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(ROUNDS)).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    """True إذا طابقت `password` التجزئة. وتعيد False بلا استدعاء bcrypt لنص لا يمكن أن يكون كلمة سر صالحة."""
    encoded = _encoded(password)
    # يرمي bcrypt خطأ على هذه النصوص، ولا توجد كلمة سر صالحة بهذا الشكل
    if encoded is None or len(encoded) > MAX_BYTES:
        return False
    return bcrypt.checkpw(encoded, password_hash.encode("ascii"))


@lru_cache
def _unusable_hash(rounds: int) -> str:
    return bcrypt.hashpw(b"no account", bcrypt.gensalt(rounds)).decode("ascii")


def burn_verification_time(password: str) -> None:
    """تصرف الزمن الذي يأخذه الفحص الحقيقي، حتى لا يأتي الجواب عن اسم مستخدم غير موجود أسرع فيكشف أنه غير موجود."""
    verify_password(password, _unusable_hash(ROUNDS))
