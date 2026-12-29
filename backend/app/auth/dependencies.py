"""اعتماديات (dependencies) FastAPI (§5 و§6.2): جلسة قاعدة البيانات، والعضو الحالي، وToolContext.

لماذا هنا؟ هذا هو الموضع الوحيد الذي تتحدد فيه هوية السائل، قبل أن يبدأ الوكيل. يأتي السياق من رمز الدخول ومن قاعدة
البيانات فقط (D7): لا يستطيع جسم الطلب ولا عنوانه، ولا النموذج، أن يحدد العائلة أو العضو أو الدور. ومن هنا يمر
ToolContext إلى طبقة الخدمات، وهي التي تطبق الصلاحيات عليه.
"""
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.agent.context import ToolContext
from app.auth.tokens import INVALID_TOKEN, read_token, require_secret
from app.db.models import Member
from app.services.errors import AuthenticationError
from app.settings import Settings

_bearer = HTTPBearer(auto_error=False)


def get_app_settings(request: Request) -> Settings:
    """الإعدادات التي أُنشئ بها التطبيق (تمرر الاختبارات إعداداتها إلى `create_app`)."""
    return request.app.state.settings


def get_session(request: Request) -> Iterator[Session]:
    """جلسة قاعدة بيانات لطلب واحد، تُغلق عند نهايته."""
    with request.app.state.session_factory() as session:
        yield session


AppSettings = Annotated[Settings, Depends(get_app_settings)]
DbSession = Annotated[Session, Depends(get_session)]


def jwt_configured(settings: AppSettings) -> None:
    """ترفض مسارات الدخول العمل بلا JWT_SECRET صالح، قبل أن تغيّر أي شيء."""
    require_secret(settings)


def current_member(
    settings: AppSettings,
    session: DbSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Member:
    """العضو صاحب رمز الدخول (Bearer). ترمي AuthenticationError إذا لم يوجد رمز، أو كان غير صالح أو منتهياً، أو لم يعد
    عضوه موجوداً أو أوقف حسابه.
    """
    if credentials is None:
        raise AuthenticationError("سجّل الدخول أولاً.")
    # يُقرأ العضو من قاعدة البيانات في كل طلب، فيسري إيقاف الحساب أو تغيير الدور فوراً، لا عند انتهاء الرمز.
    member = session.get(Member, read_token(settings, credentials.credentials))
    if member is None or not member.is_active:
        raise AuthenticationError(INVALID_TOKEN)
    return member


CurrentMember = Annotated[Member, Depends(current_member)]


def tool_context(settings: AppSettings, member: CurrentMember) -> ToolContext:
    """سياق ToolContext للعضو الحالي: العائلة والرقم والدور واليوم (AGENT_TODAY إن ضُبط) ونموذج المحادثة."""
    return ToolContext(family_id=member.family_id, member_id=member.id, role=member.role, today=settings.today(),
                       model=settings.model_id(settings.agent_model))


Context = Annotated[ToolContext, Depends(tool_context)]
