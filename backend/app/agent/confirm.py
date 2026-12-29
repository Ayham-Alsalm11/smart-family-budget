"""التأكيد في المحادثة (§6.5): النموذج لا يستطيع أبداً أن ينفّذ تعديلاً أو حذفاً بنفسه.

لماذا؟ لأن النموذج قد يخطئ في اختيار المصروف أو في فهم الرسالة، والحذف لا رجعة فيه. لذلك يقتصر دوره على الاقتراح،
والقرار للمستخدم، والتنفيذ للخادم.

أين يدخل هذا الملف في رحلة الرسالة؟
- الأداة edit_expense أو delete_expense تحفظ العملية معلّقة (services/pending.py)، والخادم يكتب المعاينة هنا
  (preview_text).
- في الرسالة التالية، وقبل أي طلب إلى النموذج، تسأل حلقة الوكيل هذا الملف: هل الرسالة «اي» أو «لا» واضحة؟ إن كانت
  كذلك تُنفَّذ العملية أو تُلغى بلا أي استدعاء للنموذج.

القواعد ثابتة ومكانها هنا وحده. كل ما لا تتعرف عليه القواعد يُعامَل كرسالة عادية، وتبقى العملية معلّقة حتى تنتهي
مهلتها، فلا تغيّر رسالة مشكوك فيها أي بيانات.

زرّا التأكيد والإلغاء يمران بالدالتين نفسيهما answer_action وrecord_answer مثل «اي» و«لا» في المحادثة، فيُكتب جواب
الزر في المحادثة أيضاً. من دون ذلك يبقى سؤال النموذج آخر رسالة يراها، فيسأل من جديد (الخطوة 8b).
"""
import json
import time
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.context import ToolContext
from app.agent.prompts import CURRENCY_NAMES
from app.db.models import Message, PendingAction, ToolLog
from app.services.errors import ConflictError, ForbiddenError, NotFoundError, ServiceError
from app.services.pending import CONFIRMATION_MINUTES, cancel_action, execute_action
from app.textnorm import normalise
from app.tools.dispatch import dumps

MAX_WORDS = 4
# كل الكلمات بالشكل الذي تنتجه normalise: بلا همزات وبلا تشكيل.
YES_WORDS = {"اي", "ايه", "ايوه", "ايوا", "اه", "نعم", "اكيد", "تمام", "موافق", "موافقه", "اكد", "اكدها", "اكده",
             "ماشي", "اوكي", "اوك", "ok", "okay", "yes", "yep"}
NO_WORDS = {"لا", "لاء", "الغي", "الغيها", "الغيه", "الغاء", "بلاش", "خليه", "خليها", "كنسل", "no", "nope", "cancel"}
NEGATIONS = {"مو", "مش", "ما", "مانو", "مني", "ماني", "مابدي", "غير", "not"}  # يجب ألا تُقرأ «مو موافق» موافقةً أبداً

REPLY_CANCELLED = "تمام، ما غيّرت شي."
REPLY_EXPIRED = f"انتهت مهلة التأكيد ({CONFIRMATION_MINUTES} دقائق)، وما غيّرت شي. إذا لسا بدك، اطلبها من جديد."
REPLY_NOT_FOUND = "هالمصروف ما عاد موجود، فما في شي لنفّذه."
REPLY_ALREADY_DONE = "هالطلب منفَّذ من قبل، وما عاد في شي لنغيّره."
REPLY_FORBIDDEN = "ما عاد عندك صلاحية لهالتغيير، وما غيّرت شي."
REPLY_FAILED = "ما قدرت نفّذ هالتغيير، وما غيّرت شي."
# النص الذي تُكتب به ضغطة الزر في المحادثة: عنوان الزر نفسه.
BUTTON_CONFIRM = "تأكيد"
BUTTON_CANCEL = "إلغاء"


def classify(message: str) -> str | None:
    """تعيد 'yes' أو 'no'، أو None لأي شيء آخر: رسالة طويلة، أو مختلطة، أو فيها رقم، أو فيها نفي.

    الرقم يعني غالباً طلباً جديداً («اي بس خليها 5000»)، والرسالة الطويلة قد تحمل شرطاً. في الحالتين الأسلم أن
    يقرأها النموذج، لا أن تُنفَّذ العملية.
    """
    words = normalise(message).split()
    if not words or len(words) > MAX_WORDS or any(c.isdigit() for word in words for c in word):
        return None
    unique = set(words)
    # وجود النفي في أي مكان يكفي للرفض، فلا يمكن أن تنفّذ «مو موافق» أو «ما بدي» أي عملية.
    if unique & NEGATIONS:
        return None
    yes, no = bool(unique & YES_WORDS), bool(unique & NO_WORDS)
    # كلمات من النوعين معاً، أو لا شيء منهما: ليس جواباً واضحاً، فتذهب الرسالة إلى النموذج.
    if yes == no:
        return None
    return "yes" if yes else "no"


# ---------- نصوص يكتبها الخادم ----------

def _money(amount: Any, currency: str) -> str:
    """المبلغ كما يكتبه الخادم في نصوصه: فواصل للآلاف، وبلا ".00"، ومعه اسم العملة بالعربية."""
    return f"{f'{float(amount):,.2f}'.removesuffix('.00')} {CURRENCY_NAMES[currency]}"


def _line(expense: dict) -> str:
    """المصروف في سطر واحد للمعاينة أو الرد: المبلغ والفئة والوصف والتاريخ، يفصل بينها " · "."""
    parts = [_money(expense["amount"], expense["currency"]), expense["category"], expense["description"],
             expense["expense_date"]]
    return " · ".join(part for part in parts if part)


def preview_text(pending: dict) -> str:
    """سؤال التعديل أو الحذف، مكتوباً من السطر الموجود في قاعدة البيانات، ولا دور للنموذج فيه. بهذا يرى المستخدم ما
    سيتغيّر فعلاً، لا ما يظنه النموذج. الصيغة سؤال للمستخدم («بدك …؟») لأن القرار له (الخطوة 8b).
    """
    before = pending["expense"]
    ask = f"رد بـ «اي» للتأكيد أو «لا» للإلغاء، خلال {CONFIRMATION_MINUTES} دقائق."
    if pending["action"] == "delete_expense":
        return f"بدك تحذف هالمصروف؟\n{_line(before)}\n{ask}"
    changes = pending["changes"]
    after = {**before, **{key: value for key, value in changes.items() if key != "date"}}
    if "date" in changes:
        after["expense_date"] = changes["date"]
    return f"بدك تعدّل هالمصروف؟\nقبل: {_line(before)}\nبعد: {_line(after)}\n{ask}"


# ---------- الجواب عن عملية معلّقة ----------

@dataclass
class ConfirmationResult:
    """نتيجة «اي» أو «لا»، من المحادثة أو من زر: الرد الذي كتبه الخادم، وكيف انتهى الدور، والخطوة المسجلة له
    (confirm_action أو cancel_action مع حالتها ووسائطها ونتيجتها)، والزمن الذي أخذته.
    """
    reply: str
    ended_by: str  # confirmed أو cancelled أو confirm_error
    tool: str  # confirm_action أو cancel_action
    status: str  # كما في tool_log
    arguments: dict
    result: dict
    latency_ms: int


def waiting_for_an_answer(session: Session, ctx: ToolContext) -> bool:
    """هل طلبت آخر رسالة من المساعد إلى هذا العضو تأكيداً؟ أي رسالة أخرى بينهما تنهي ذلك، فلا تؤكّد «اي» جاءت في سياق
    آخر عمليةً قديمة.
    """
    last = session.scalar(
        select(Message.ended_by)
        .where(Message.family_id == ctx.family_id, Message.member_id == ctx.member_id, Message.role == "assistant")
        .order_by(Message.id.desc()).limit(1))
    return last == "confirmation"


def _failure(session: Session, action: PendingAction, exc: ServiceError) -> tuple[str, str]:
    """الرد وحالة tool_log لعملية تعذّر تنفيذها: المصروف لم يعد موجوداً، أو فقد العضو الصلاحية، أو انتهت المهلة أو سبق
    الجواب عنها (ConflictError)، أو خطأ آخر من الخدمات.
    """
    if isinstance(exc, NotFoundError):
        return REPLY_NOT_FOUND, "not_found"
    if isinstance(exc, ForbiddenError):
        return REPLY_FORBIDDEN, "forbidden"
    if isinstance(exc, ConflictError):
        session.refresh(action)
        return (REPLY_EXPIRED if action.status == "expired" else REPLY_ALREADY_DONE), "conflict"
    return REPLY_FAILED, "error"


def answer_action(session: Session, ctx: ToolContext, action_id: int, confirm: bool, embedder: Any = None,
                  vector_store: Any = None) -> ConfirmationResult:
    """تنفّذ عملية واحدة أو تلغيها، وتصوغ رد الخادم. يمر خطأ ServiceError إلى المستدعي كما هو، حتى تجيب الأزرار برمز
    HTTP المناسب ولا تكتب شيئاً في المحادثة.
    """
    started = time.perf_counter()
    if confirm:
        result = execute_action(session, ctx, action_id, embedder, vector_store)
        verb = "عدّلت" if result["action"] == "edit_expense" else "حذفت"
        reply, ended_by, tool = f"تم ✅ {verb}: {_line(result['expense'])}", "confirmed", "confirm_action"
    else:
        result = cancel_action(session, ctx, action_id)
        reply, ended_by, tool = REPLY_CANCELLED, "cancelled", "cancel_action"
    latency_ms = int((time.perf_counter() - started) * 1000)
    arguments = {"action_id": action_id, "tool": result["action"]}
    return ConfirmationResult(reply, ended_by, tool, "ok", arguments, json.loads(dumps(result)), latency_ms)


def answer_pending(session: Session, ctx: ToolContext, message: str, embedder: Any = None,
                   vector_store: Any = None) -> ConfirmationResult | None:
    """تنفّذ عملية العضو المعلّقة أو تلغيها إذا كانت message «اي» أو «لا» واضحة، وإلا تعيد None فتتابع الرسالة طريقها
    إلى النموذج. في المحادثة يُعدّ الرفض جواباً أيضاً، بصياغة موجهة للمستخدم (confirm_error).
    """
    answer = classify(message)
    if answer is None:
        return None
    # نأخذ عملية هذا العضو وحده، المعلّقة والأحدث: فلا يؤكّد عضو عملية عضو آخر، ولو كان مسؤول العائلة.
    action = session.scalar(
        select(PendingAction)
        .where(PendingAction.family_id == ctx.family_id, PendingAction.member_id == ctx.member_id,
               PendingAction.status == "pending")
        .order_by(PendingAction.id.desc()).limit(1))
    if action is None:
        return None

    started = time.perf_counter()
    try:
        return answer_action(session, ctx, action.id, answer == "yes", embedder, vector_store)
    except ServiceError as exc:
        reply, status = _failure(session, action, exc)
        latency_ms = int((time.perf_counter() - started) * 1000)
        return ConfirmationResult(reply, "confirm_error", "confirm_action" if answer == "yes" else "cancel_action",
                                  status, {"action_id": action.id, "tool": action.tool_name},
                                  json.loads(dumps(exc.to_dict())), latency_ms)


def record_answer(session: Session, ctx: ToolContext, user_text: str, done: ConfirmationResult) -> int:
    """تكتب جواب العضو، وسطر tool_log (الخطوة 0)، ورد الخادم، للمحادثة وللأزرار بالطريقة نفسها. وتعيد رقم رسالة العضو،
    وهو الرقم الذي يشير إليه سطر tool_log وmessage_id في الرد.
    """
    user = Message(family_id=ctx.family_id, member_id=ctx.member_id, role="user", content=user_text)
    session.add(user)
    session.flush()
    session.add(ToolLog(
        message_id=user.id, family_id=ctx.family_id, member_id=ctx.member_id, step=0, tool_name=done.tool,
        arguments=done.arguments, result=done.result, status=done.status, latency_ms=done.latency_ms,
    ))
    # الشكل نفسه الذي تكتبه الحلقة في tool_summary لخطوة بلا أرقام مصاريف (§6.8).
    session.add(Message(family_id=ctx.family_id, member_id=ctx.member_id, role="assistant", content=done.reply,
                        tool_summary=f"{done.tool} → {done.status}", ended_by=done.ended_by))
    session.commit()
    return user.id
