"""أخطاء الخدمات بأنواعها. يصير `code` فيها رمز الخطأ في نتيجة الأداة (§7) وفي الـ API (§8)."""
from collections.abc import Iterable


class ServiceError(Exception):
    """أساس كل خطأ ترميه خدمة عن قصد. الحقل `message` للسجلات وللنموذج، و`fields` يسمّي الوسائط المسببة إن عُرفت.
    يحوّل الـ API كل نوع إلى رمز HTTP (api/errors.py).
    """
    code = "error"

    def __init__(self, message: str = "", fields: Iterable[str] | None = None) -> None:
        self.message = message or self.code
        self.fields = list(fields) if fields else None
        super().__init__(self.message)

    def to_dict(self) -> dict:
        """الخطأ على شكل كائن `error` في نتيجة الأداة (§7): الرمز والرسالة."""
        return {"code": self.code, "message": self.message}


class ForbiddenError(ServiceError):
    """دور السائل أو نطاقه لا يسمح بهذا (§5)."""
    code = "forbidden"


class NotFoundError(ServiceError):
    """لا يوجد سجل كهذا في عائلة السائل. ويُستعمل أيضاً لسجلات عائلة أخرى، حتى لا يُكشف وجودها."""
    code = "not_found"


class ValidationError(ServiceError):
    """الوسيط موجود لكنه خاطئ: قيمة غير معروفة، أو صيغة سيئة، أو خارج المجال."""
    code = "invalid_args"


class MissingFieldsError(ServiceError):
    """شيء يجب أن يقدمه المستخدم (أو يضبطه المسؤول) قبل أن تُنفَّذ العملية."""

    code = "missing_fields"

    def __init__(self, fields: Iterable[str], message: str = "") -> None:
        fields = list(fields)
        super().__init__(message or f"missing: {', '.join(fields)}", fields)

    def to_dict(self) -> dict:
        """كائن الخطأ مع قائمة ما ينقص، حتى يستطيع الوكيل أن يسأل عنه."""
        return {**super().to_dict(), "missing_fields": self.fields}


class ConflictError(ServiceError):
    """العنصر ليس في حالة تسمح بهذا (دعوة استُعملت، أو عملية نُفِّذت)."""

    code = "conflict"


class AuthenticationError(ServiceError):
    """بيانات دخول خاطئة، أو رمز دخول غائب أو غير صالح أو منتهٍ، أو صاحبه موقوف."""
    code = "unauthorized"


class LockedError(ServiceError):
    """محاولات دخول فاشلة كثيرة لاسم المستخدم هذا."""

    code = "locked"

    def __init__(self, message: str, retry_after: int) -> None:
        super().__init__(message)
        self.retry_after = retry_after  # بالثواني


class UnavailableError(ServiceError):
    """لا يستطيع الخادم فعل هذا الآن بسبب إعداداته هو (مفتاح أو سر ناقص)."""

    code = "not_available"
