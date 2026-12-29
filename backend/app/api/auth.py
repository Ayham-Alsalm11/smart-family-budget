"""التسجيل، وتسجيل الدخول، والعضو الحالي (§5 و§8)."""
from decimal import Decimal

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel

from app.auth.dependencies import AppSettings, Context, DbSession, jwt_configured
from app.auth.tokens import create_token
from app.db.models import Member
from app.services import accounts
from app.settings import Settings

router = APIRouter(prefix="/auth", tags=["auth"], dependencies=[Depends(jwt_configured)])
me_router = APIRouter(tags=["auth"])


# أجسام الطلبات (request bodies). هذه تعليقات لا docstrings: لو كانت docstring لنشرها FastAPI في مخطط OpenAPI.
class Account(BaseModel):
    name: str
    username: str
    password: str


class RegisterFamily(Account):
    family_name: str
    monthly_income: Decimal
    base_currency: str = "SYP_NEW"
    usd_rate: Decimal | None = None


class Join(Account):
    code: str


class Login(BaseModel):
    username: str
    password: str


# رد كل تسجيل أو دخول ناجح: رمز دخول (token) جديد وحساب العضو.
def _session_reply(settings: Settings, member: Member) -> dict:
    return {"access_token": create_token(settings, member.id), "token_type": "bearer",
            "member": accounts.member_to_dict(member)}


# عائلة جديدة مع حسابها الأول، وهو مسؤول (§5). الجواب 201 مع رمز الدخول.
@router.post("/register-family", status_code=status.HTTP_201_CREATED)
def register_family(body: RegisterFamily, session: DbSession, settings: AppSettings):
    return _session_reply(settings, accounts.register_family(session, **body.model_dump()))


# حساب جديد برمز دعوة، والعائلة والدور يأتيان من الدعوة. الجواب 201 مع رمز الدخول.
@router.post("/join", status_code=status.HTTP_201_CREATED)
def join(body: Join, session: DbSession, settings: AppSettings):
    return _session_reply(settings, accounts.join_with_code(session, **body.model_dump()))


# 401 لاسم مستخدم خاطئ أو كلمة سر خاطئة (رسالة واحدة للحالتين)، و429 مع Retry-After ما دام الحساب مقفلاً.
@router.post("/login")
def login(body: Login, session: DbSession, settings: AppSettings):
    member = accounts.login(session, body.username, body.password, max_failures=settings.login_max_failures,
                            lock_minutes=settings.login_lock_minutes)
    return _session_reply(settings, member)


# حساب السائل وإعدادات عائلته، على المسار /me كما في §8 (لا تحت /auth).
@me_router.get("/me")
def me(session: DbSession, ctx: Context):
    return accounts.profile(session, ctx)
