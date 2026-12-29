"""الحسابات: التسجيل، والدعوات، والدخول مع قفل الحساب، والأعضاء وإعدادات العائلة (§5).

الرسائل هنا بالعربية لأن الـ API يعرضها للمستخدم كما هي.

الخطوات التي قد يتسابق عليها طلبان تُكتب أمر UPDATE واحداً مشروطاً، أو تُفحص بعد التغيير داخل المعاملة
(transaction) نفسها: تُستعمل الدعوة مرة واحدة، ولا تفقد العائلة آخر مسؤول نشط فيها أبداً.
"""
import math
import re
import secrets
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agent.context import ToolContext
from app.auth.passwords import burn_verification_time, hash_password, validate_password, verify_password
from app.db.models import ROLES, Budget, Expense, Family, Invite, Member, PendingAction, SavingsGoal, utcnow
from app.services.currency import CENT, convert, parse_amount, parse_rate, validate_currency
from app.services.errors import (
    AuthenticationError, ConflictError, ForbiddenError, LockedError, NotFoundError, ValidationError,
)
from app.services.expenses import get_family

USERNAME = re.compile(r"[a-zA-Z0-9_.]{3,30}")
MAX_NAME = 50
MAX_FAMILY_NAME = 100
INVITE_CODE_LENGTH = 8
INVITE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # بلا 0 وO و1 وI وL لأنها تتشابه
BAD_LOGIN = "اسم المستخدم أو كلمة المرور غير صحيحة."
FAMILY_FIELDS = frozenset({"name", "monthly_income", "base_currency", "usd_rate"})


# ---------- التحقق من المدخلات ----------

def normalise_username(username: str) -> str:
    """اسم المستخدم بأحرف صغيرة. ترمي ValidationError ما لم يكن من 3 إلى 30 محرفاً: أحرف إنكليزية وأرقام و_ و '.'."""
    if not USERNAME.fullmatch(username):
        raise ValidationError("اسم المستخدم من 3 إلى 30 حرفاً: أحرف إنكليزية وأرقام و_ و. فقط.", ["username"])
    return username.lower()


def _clean_name(name: str, limit: int, field: str, label: str) -> str:
    name = name.strip()
    if not 1 <= len(name) <= limit:
        raise ValidationError(f"{label} من 1 إلى {limit} حرفاً.", [field])
    return name


def _require_manager(ctx: ToolContext, action: str) -> None:
    if not ctx.is_manager:
        raise ForbiddenError(f"only a manager can {action}")


def _require_free_username(session: Session, username: str) -> None:
    if session.scalar(select(Member.id).where(Member.username == username)) is not None:
        raise ConflictError("اسم المستخدم مأخوذ.", ["username"])


def _flush_new_member(session: Session, member: Member) -> None:
    """الفهرس الفريد (unique index) هو الحكم إذا سجّل طلبان اسم المستخدم نفسه في اللحظة نفسها."""
    session.add(member)
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        raise ConflictError("اسم المستخدم مأخوذ.", ["username"]) from None


# ---------- أشكال العرض ----------

def member_to_dict(member: Member) -> dict:
    """العضو كما يعرضه الـ API. لا تظهر فيه تجزئة كلمة السر ولا عدّادات الدخول أبداً."""
    return {"id": member.id, "name": member.name, "username": member.username, "role": member.role,
            "is_active": member.is_active, "created_at": member.created_at.isoformat()}


def family_to_dict(family: Family) -> dict:
    """إعدادات العائلة كما يعرضها الـ API: الاسم والدخل والعملة الأساسية وسعر الدولار."""
    return {"id": family.id, "name": family.name, "monthly_income": family.monthly_income,
            "base_currency": family.base_currency, "usd_rate": family.usd_rate}


def invite_to_dict(invite: Invite) -> dict:
    """الدعوة برمزها ودورها ومنشئها وموعد انتهائها."""
    return {"id": invite.id, "code": invite.code, "role": invite.role, "created_by": invite.created_by,
            "expires_at": invite.expires_at.isoformat()}


def profile(session: Session, ctx: ToolContext) -> dict:
    """حساب السائل وإعدادات عائلته (GET /me)."""
    member = session.get(Member, ctx.member_id)
    return {"member": member_to_dict(member), "family": family_to_dict(get_family(session, ctx))}


# ---------- التسجيل والدخول ----------

def register_family(
    session: Session,
    *,
    family_name: str,
    monthly_income: object,
    base_currency: str = "SYP_NEW",
    usd_rate: object = None,
    name: str,
    username: str,
    password: str,
) -> Member:
    """عائلة جديدة مع حسابها الأول، وهو مسؤول (§5)."""
    family = Family(
        name=_clean_name(family_name, MAX_FAMILY_NAME, "family_name", "اسم العائلة"),
        monthly_income=parse_amount(monthly_income, "monthly_income", allow_zero=True),
        base_currency=validate_currency(base_currency),
        usd_rate=None if usd_rate is None else parse_rate(usd_rate),
    )
    display_name = _clean_name(name, MAX_NAME, "name", "الاسم")
    username = normalise_username(username)
    validate_password(password)
    _require_free_username(session, username)

    session.add(family)
    session.flush()
    member = Member(family_id=family.id, name=display_name, username=username,
                    password_hash=hash_password(password), role="manager")
    _flush_new_member(session, member)
    session.commit()
    return member


def _require_open(invite: Invite) -> None:
    if invite.used_by is not None:
        raise ConflictError("كود الدعوة مستعمل.", ["code"])
    if invite.revoked_at is not None:
        raise ConflictError("كود الدعوة ملغى.", ["code"])
    if invite.expires_at <= utcnow():
        raise ConflictError("كود الدعوة منتهي.", ["code"])


def join_with_code(session: Session, *, code: str, name: str, username: str, password: str) -> Member:
    """العائلة والدور يأتيان من الدعوة، لا من الطلب أبداً."""
    invite = session.scalar(select(Invite).where(Invite.code == code.strip().upper()))
    if invite is None:
        raise NotFoundError("كود الدعوة غير صحيح.", ["code"])
    _require_open(invite)
    display_name = _clean_name(name, MAX_NAME, "name", "الاسم")
    username = normalise_username(username)
    validate_password(password)
    _require_free_username(session, username)

    member = Member(family_id=invite.family_id, name=display_name, username=username,
                    password_hash=hash_password(password), role=invite.role)
    _flush_new_member(session, member)
    claimed = session.execute(
        update(Invite).where(Invite.id == invite.id, Invite.used_by.is_(None), Invite.revoked_at.is_(None))
        .values(used_by=member.id, used_at=utcnow())
    ).rowcount
    if not claimed:
        session.rollback()
        raise ConflictError("كود الدعوة مستعمل.", ["code"])
    session.commit()
    return member


def _record_failed_login(session: Session, member: Member, max_failures: int, lock_minutes: int) -> None:
    member.failed_logins = Member.failed_logins + 1  # داخل SQL، حتى تُحسب كل محاولات التخمين المتوازية
    session.flush()
    session.refresh(member)
    if member.failed_logins >= max_failures:
        member.locked_until = utcnow() + timedelta(minutes=lock_minutes)
    session.commit()


def login(session: Session, username: str, password: str, *, max_failures: int = 5, lock_minutes: int = 5) -> Member:
    """الرسالة نفسها لاسم مستخدم غير موجود، ولكلمة سر خاطئة، ولحساب موقوف (§5)، فلا يعرف المخمّن أيها أخطأ."""
    member = session.scalar(select(Member).where(Member.username == username.strip().lower()))
    if member is None or not member.is_active:
        burn_verification_time(password)
        raise AuthenticationError(BAD_LOGIN)

    now = utcnow()
    if member.locked_until is not None:
        if member.locked_until > now:
            seconds = (member.locked_until - now).total_seconds()
            raise LockedError(f"الدخول مقفل مؤقتاً بعد عدة محاولات فاشلة. حاول بعد {math.ceil(seconds / 60)} دقيقة.",
                              math.ceil(seconds))
        member.failed_logins, member.locked_until = 0, None  # انتهى القفل: عدّ جديد
        session.commit()

    if not verify_password(password, member.password_hash):
        _record_failed_login(session, member, max_failures, lock_minutes)
        raise AuthenticationError(BAD_LOGIN)
    member.failed_logins, member.locked_until = 0, None
    session.commit()
    return member


# ---------- الدعوات ----------

def _new_code(session: Session) -> str:
    while True:
        code = "".join(secrets.choice(INVITE_ALPHABET) for _ in range(INVITE_CODE_LENGTH))
        if session.scalar(select(Invite.id).where(Invite.code == code)) is None:
            return code


def create_invite(session: Session, ctx: ToolContext, role: str = "member", days: int = 7) -> dict:
    """للمسؤولين فقط: رمز دعوة جديد لدور محدد، صالح `days` يوماً. ترمي ForbiddenError للعضو، وValidationError لدور غير
    معروف.
    """
    _require_manager(ctx, "create invites")
    if role not in ROLES:
        raise ValidationError(f"الدور واحد من: {', '.join(ROLES)}.", ["role"])
    invite = Invite(family_id=ctx.family_id, code=_new_code(session), role=role, created_by=ctx.member_id,
                    expires_at=utcnow() + timedelta(days=days))
    session.add(invite)
    session.commit()
    return invite_to_dict(invite)


def list_invites(session: Session, ctx: ToolContext) -> dict:
    """الدعوات المفتوحة فقط: لم تُستعمل ولم تُلغَ ولم تنتهِ."""
    _require_manager(ctx, "see invites")
    rows = session.scalars(select(Invite).where(
        Invite.family_id == ctx.family_id, Invite.used_by.is_(None), Invite.revoked_at.is_(None),
        Invite.expires_at > utcnow(),
    ).order_by(Invite.id.desc())).all()
    return {"invites": [invite_to_dict(i) for i in rows]}


def revoke_invite(session: Session, ctx: ToolContext, invite_id: int) -> dict:
    """للمسؤولين فقط: إلغاء دعوة مفتوحة في العائلة. ترمي NotFoundError لدعوة غير معروفة، وConflictError إذا استُعملت
    أو أُلغيت أو انتهت، ومن ذلك أن تُستعمل أثناء تنفيذ هذا الطلب.
    """
    _require_manager(ctx, "revoke invites")
    invite = session.get(Invite, invite_id)
    if invite is None or invite.family_id != ctx.family_id:
        raise NotFoundError(f"invite #{invite_id} not found")
    _require_open(invite)
    revoked = session.execute(
        update(Invite).where(Invite.id == invite_id, Invite.used_by.is_(None), Invite.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    ).rowcount
    if not revoked:
        session.rollback()
        raise ConflictError("كود الدعوة مستعمل.", ["code"])
    session.commit()
    return {"id": invite_id, "revoked": True}


# ---------- الأعضاء ----------

def list_members(session: Session, ctx: ToolContext) -> dict:
    """للمسؤولين فقط (§5): كل أعضاء العائلة، النشط والموقوف، بترتيب انضمامهم."""
    _require_manager(ctx, "see the members")
    rows = session.scalars(select(Member).where(Member.family_id == ctx.family_id).order_by(Member.id)).all()
    return {"members": [member_to_dict(m) for m in rows]}


def _active_member_of_family(session: Session, ctx: ToolContext, member_id: int) -> Member:
    member = session.get(Member, member_id)
    if member is None or member.family_id != ctx.family_id:
        raise NotFoundError(f"member #{member_id} not found")
    if not member.is_active:
        raise ConflictError("هذا الحساب موقوف.")
    return member


def _keep_one_manager(session: Session, family_id: int) -> None:
    """تعمل بعد التغيير وداخل المعاملة نفسها، فلا يستطيع مسؤولان أن يزيل كل منهما الآخر في اللحظة نفسها."""
    session.flush()
    managers = session.scalar(select(func.count()).select_from(Member).where(
        Member.family_id == family_id, Member.role == "manager", Member.is_active.is_(True)))
    if not managers:
        session.rollback()
        raise ConflictError("لا يمكن إزالة آخر مسؤول نشط في العائلة.")


def _revoke_open_invites(session: Session, member_id: int) -> None:
    now = utcnow()
    session.execute(update(Invite).where(
        Invite.created_by == member_id, Invite.used_by.is_(None), Invite.revoked_at.is_(None),
        Invite.expires_at > now).values(revoked_at=now))


def deactivate_member(session: Session, ctx: ToolContext, member_id: int) -> dict:
    """لا يُحذف أي سطر: تبقى المصاريف في كل المجاميع باسم العضو (§5)."""
    _require_manager(ctx, "stop members")
    member = _active_member_of_family(session, ctx, member_id)
    was_manager = member.role == "manager"
    member.is_active = False
    if was_manager:
        _keep_one_manager(session, ctx.family_id)
    session.execute(update(PendingAction).where(
        PendingAction.member_id == member_id, PendingAction.status == "pending").values(status="cancelled"))
    if was_manager:
        _revoke_open_invites(session, member_id)
    session.commit()
    return member_to_dict(member)


def change_role(session: Session, ctx: ToolContext, member_id: int, role: str) -> dict:
    """للمسؤولين فقط: إعطاء عضو نشط في العائلة دوراً آخر. إنزال مسؤول إلى عضو يلغي أيضاً الدعوات المفتوحة التي أنشأها،
    ويفشل بـ ConflictError إذا كانت العائلة ستبقى بلا مسؤول نشط.
    """
    _require_manager(ctx, "change roles")
    if role not in ROLES:
        raise ValidationError(f"الدور واحد من: {', '.join(ROLES)}.", ["role"])
    member = _active_member_of_family(session, ctx, member_id)
    demoted = member.role == "manager" and role != "manager"
    member.role = role
    if demoted:
        _keep_one_manager(session, ctx.family_id)
        _revoke_open_invites(session, member_id)
    session.commit()
    return member_to_dict(member)


# ---------- العائلة ----------

def _convert_family_amounts(session: Session, family: Family, currency: str, usd_rate: Any) -> None:
    """حدود الميزانية ومبالغ أهداف الادخار مخزَّنة بالعملة الأساسية، فتتحول معها. ولا يُقرَّب مبلغ الهدف إلى الصفر
    أبداً، لأن الجدول يرفضه.
    """
    for row in session.scalars(select(Budget).where(Budget.family_id == family.id)):
        row.monthly_limit, _rate = convert(row.monthly_limit, family.base_currency, currency, usd_rate)
    for goal in session.scalars(select(SavingsGoal).where(SavingsGoal.family_id == family.id)):
        goal.target_amount = max(convert(goal.target_amount, family.base_currency, currency, usd_rate)[0], CENT)


def update_family(session: Session, ctx: ToolContext, changes: dict[str, Any]) -> dict:
    """العملة الأساسية: تتغير فقط ما دامت العائلة بلا مصاريف، لأن `amount_base` محسوب بها. يتحول معها الدخل وحدود
    الميزانية ومبالغ الأهداف، والتحويل الذي يمر بالدولار يحتاج إلى سعر. والدخل المرسل في الطلب نفسه يُعدّ بالعملة
    الجديدة.

    سعر الدولار: يتغير بحرية، لأن كل مصروف يحتفظ بسعره `rate_to_base`.
    """
    _require_manager(ctx, "change the family settings")
    if not changes:
        raise ValidationError("no changes given")
    unknown = sorted(set(changes) - FAMILY_FIELDS)
    if unknown:
        raise ValidationError(f"these fields cannot be changed: {', '.join(unknown)}", unknown)
    family = get_family(session, ctx)

    values: dict[str, Any] = {}
    if "name" in changes:
        values["name"] = _clean_name(changes["name"] or "", MAX_FAMILY_NAME, "name", "اسم العائلة")
    if "monthly_income" in changes:
        values["monthly_income"] = parse_amount(changes["monthly_income"], "monthly_income", allow_zero=True)
    if "usd_rate" in changes:
        values["usd_rate"] = parse_rate(changes["usd_rate"])
    if "base_currency" in changes:
        currency = validate_currency(changes["base_currency"])
        if currency != family.base_currency:
            if session.scalar(select(Expense.id).where(Expense.family_id == family.id).limit(1)) is not None:
                raise ConflictError("لا يمكن تغيير عملة الأساس لأن للعائلة مصاريف مسجّلة.", ["base_currency"])
            usd_rate = values.get("usd_rate", family.usd_rate)
            income, _rate = convert(family.monthly_income, family.base_currency, currency, usd_rate)
            values.setdefault("monthly_income", income)
            _convert_family_amounts(session, family, currency, usd_rate)
            values["base_currency"] = currency

    for field, value in values.items():
        setattr(family, field, value)
    session.commit()
    return family_to_dict(family)
