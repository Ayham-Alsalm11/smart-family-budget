"""سياق الطلب (ToolContext) الذي يُمرَّر إلى كل خدمة وكل أداة (§6.2)."""
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class ToolContext:
    """من الذي يسأل، وفي أي يوم. يبنيه الخادم من رمز الدخول (token)، ولا يختاره النموذج أبداً.

    لهذا لا يستطيع النموذج أن يقرأ بيانات عائلة أخرى أو عضو آخر مهما كُتب له في الرسالة: لا توجد أداة تقبل رقم
    العائلة أو الدور وسيطاً.
    """

    family_id: int
    member_id: int
    role: str
    today: date
    model: str | None = None
    message_id: int | None = None

    @property
    def is_manager(self) -> bool:
        """True لمسؤول العائلة، ونطاقه العائلة كلها (§5)."""
        return self.role == "manager"
