"""Confirmation in chat (§6.5): the model can never run an edit or a deletion.

The server writes the preview, and a short yes or no from the user runs or cancels the action without any model
call. The rules are fixed and live only here. Anything they do not recognise is an ordinary turn, and the action
stays pending until it expires, so a doubtful message never changes data.

The confirm and cancel buttons go through the same `answer_action` and `record_answer` as a yes or no in chat, so a
button answer is written into the conversation too: otherwise the model would still see its own question as the last
message and ask again (step 8b).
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
# All in the form `normalise` produces: no hamza and no diacritics.
YES_WORDS = {"اي", "ايه", "ايوه", "ايوا", "اه", "نعم", "اكيد", "تمام", "موافق", "موافقه", "اكد", "اكدها", "اكده",
             "ماشي", "اوكي", "اوك", "ok", "okay", "yes", "yep"}
NO_WORDS = {"لا", "لاء", "الغي", "الغيها", "الغيه", "الغاء", "بلاش", "خليه", "خليها", "كنسل", "no", "nope", "cancel"}
NEGATIONS = {"مو", "مش", "ما", "مانو", "مني", "ماني", "مابدي", "غير", "not"}  # "مو موافق" must never read as a yes

REPLY_CANCELLED = "تمام، ما غيّرت شي."
REPLY_EXPIRED = f"انتهت مهلة التأكيد ({CONFIRMATION_MINUTES} دقائق)، وما غيّرت شي. إذا لسا بدك، اطلبها من جديد."
REPLY_NOT_FOUND = "هالمصروف ما عاد موجود، فما في شي لنفّذه."
REPLY_ALREADY_DONE = "هالطلب منفَّذ من قبل، وما عاد في شي لنغيّره."
REPLY_FORBIDDEN = "ما عاد عندك صلاحية لهالتغيير، وما غيّرت شي."
REPLY_FAILED = "ما قدرت نفّذ هالتغيير، وما غيّرت شي."
# What a button press is written as in the conversation: the button's own label.
BUTTON_CONFIRM = "تأكيد"
BUTTON_CANCEL = "إلغاء"


def classify(message: str) -> str | None:
    """'yes', 'no', or None for anything else: too long, mixed, with a number, or negated."""
    words = normalise(message).split()
    if not words or len(words) > MAX_WORDS or any(c.isdigit() for word in words for c in word):
        return None
    unique = set(words)
    # A negation anywhere wins, so that "مو موافق" or "ما بدي" can never run an action.
    if unique & NEGATIONS:
        return None
    yes, no = bool(unique & YES_WORDS), bool(unique & NO_WORDS)
    # Both kinds of word, or neither: not a clear answer, so the message goes to the model instead.
    if yes == no:
        return None
    return "yes" if yes else "no"


# ---------- text written by the server ----------

def _money(amount: Any, currency: str) -> str:
    """An amount as the server writes it in its own text: thousands separators, no ".00", and the currency's Arabic
    name."""
    return f"{f'{float(amount):,.2f}'.removesuffix('.00')} {CURRENCY_NAMES[currency]}"


def _line(expense: dict) -> str:
    """One expense on one line for a preview or a reply: amount, category, description and date, joined by " · "."""
    parts = [_money(expense["amount"], expense["currency"]), expense["category"], expense["description"],
             expense["expense_date"]]
    return " · ".join(part for part in parts if part)


def preview_text(pending: dict) -> str:
    """The question for an edit or a deletion, from the row in the database; the model has no part in it. It asks the
    user ("بدك …؟"), because the user decides (step 8b)."""
    before = pending["expense"]
    ask = f"رد بـ «اي» للتأكيد أو «لا» للإلغاء، خلال {CONFIRMATION_MINUTES} دقائق."
    if pending["action"] == "delete_expense":
        return f"بدك تحذف هالمصروف؟\n{_line(before)}\n{ask}"
    changes = pending["changes"]
    after = {**before, **{key: value for key, value in changes.items() if key != "date"}}
    if "date" in changes:
        after["expense_date"] = changes["date"]
    return f"بدك تعدّل هالمصروف؟\nقبل: {_line(before)}\nبعد: {_line(after)}\n{ask}"


# ---------- answering a pending action ----------

@dataclass
class ConfirmationResult:
    """The outcome of a yes or no, from chat or a button: the reply the server wrote, how the turn ended, the step
    recorded for it (confirm_action or cancel_action, with its status, arguments and result) and its time."""
    reply: str
    ended_by: str  # confirmed, cancelled, confirm_error
    tool: str  # confirm_action, cancel_action
    status: str  # as in tool_log
    arguments: dict
    result: dict
    latency_ms: int


def waiting_for_an_answer(session: Session, ctx: ToolContext) -> bool:
    """Did the member's last assistant message ask for a confirmation? Any message in between ends that."""
    last = session.scalar(
        select(Message.ended_by)
        .where(Message.family_id == ctx.family_id, Message.member_id == ctx.member_id, Message.role == "assistant")
        .order_by(Message.id.desc()).limit(1))
    return last == "confirmation"


def _failure(session: Session, action: PendingAction, exc: ServiceError) -> tuple[str, str]:
    """The reply and tool_log status for an action that could not run: the expense is gone, the member lost the
    right, the action expired or was already answered (ConflictError), or another service error."""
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
    """Run or cancel one action and word the server's reply. A ServiceError propagates, so that the buttons can
    answer it with its status code and write nothing."""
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
    """Run or cancel the member's pending action when `message` is a clear yes or no; otherwise None.
    In chat a refusal is still an answer, worded for the user (`confirm_error`)."""
    answer = classify(message)
    if answer is None:
        return None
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
    """Write the member's answer, the `tool_log` row (step 0) and the server's reply, for chat and buttons alike.
    Returns the id of the member's message, which the tool_log row and `message_id` in the reply point to."""
    user = Message(family_id=ctx.family_id, member_id=ctx.member_id, role="user", content=user_text)
    session.add(user)
    session.flush()
    session.add(ToolLog(
        message_id=user.id, family_id=ctx.family_id, member_id=ctx.member_id, step=0, tool_name=done.tool,
        arguments=done.arguments, result=done.result, status=done.status, latency_ms=done.latency_ms,
    ))
    # The same form as the loop's tool_summary for a step without expense ids (§6.8).
    session.add(Message(family_id=ctx.family_id, member_id=ctx.member_id, role="assistant", content=done.reply,
                        tool_summary=f"{done.tool} → {done.status}", ended_by=done.ended_by))
    session.commit()
    return user.id
