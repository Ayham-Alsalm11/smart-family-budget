"""رموز JWT (§5): خوارزمية HS256، ورقم العضو في `sub`، مع `iat` و`exp`.

لا يُوثق بأي شيء آخر من الرمز: تُقرأ العائلة والدور من قاعدة البيانات في كل طلب.
"""
from datetime import datetime, timedelta

import jwt

from app.db.models import utcnow
from app.services.errors import AuthenticationError, UnavailableError
from app.settings import Settings

ALGORITHM = "HS256"
MIN_SECRET_LENGTH = 32
INVALID_TOKEN = "جلسة الدخول غير صالحة أو منتهية. سجّل الدخول من جديد."


def require_secret(settings: Settings) -> str:
    """تعيد JWT_SECRET، أو ترمي UnavailableError إذا كان فارغاً أو أقصر من 32 محرفاً: توقف تسجيل الدخول أفضل من توقيع
    الرموز بمفتاح ضعيف.
    """
    secret = settings.jwt_secret.get_secret_value() if settings.jwt_secret else ""
    if len(secret) < MIN_SECRET_LENGTH:
        raise UnavailableError(f"الدخول متوقف: JWT_SECRET في إعدادات الخادم فارغ أو أقصر من {MIN_SECRET_LENGTH} حرفاً.")
    return secret


def create_token(settings: Settings, member_id: int, now: datetime | None = None) -> str:
    """رمز موقَّع للعضو `member_id`، صالح JWT_EXPIRE_DAYS يوماً ابتداءً من `now`."""
    now = now or utcnow()
    claims = {"sub": str(member_id), "iat": now, "exp": now + timedelta(days=settings.jwt_expire_days)}
    return jwt.encode(claims, require_secret(settings), algorithm=ALGORITHM)


def read_token(settings: Settings, token: str) -> int:
    """رقم العضو من رمز صالح. وأي شيء آخر (منتهٍ أو معدَّل أو مشوَّه) يرمي AuthenticationError."""
    try:
        claims = jwt.decode(token, require_secret(settings), algorithms=[ALGORITHM],
                            options={"require": ["sub", "iat", "exp"]})
        return int(claims["sub"])
    except (jwt.InvalidTokenError, ValueError) as exc:
        raise AuthenticationError(INVALID_TOKEN) from exc
