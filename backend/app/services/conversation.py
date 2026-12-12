"""The member's conversation as GET /messages returns it (§8, step 8b decision B).

Each assistant message carries what /chat returned with it: `steps`, `alerts` and `pending_action`. Nothing extra is
stored for this. They are rebuilt from `tool_log` and `pending_actions`, whose `message_id` is the member's message
just before the reply. A pending action shows its current state, so an old card shows its outcome, not its buttons.
"""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agent.context import ToolContext
from app.db.models import Message, PendingAction, ToolLog, utcnow

# The server's own checks in tool_log: /chat does not list them as steps either.
INTERNAL_ROWS = frozenset({"year_corrected", "grounding", "grounding_repair"})
PENDING_KEYS = ("confirmation_id", "action", "expense", "changes")


def _status(row: ToolLog) -> str:
    """The code /chat shows: tool_log folds a few codes together (missing_fields → invalid_args), the result does not."""
    result = row.result
    if isinstance(result, dict) and result.get("ok") is False and isinstance(result.get("error"), dict):
        return result["error"].get("code", row.status)
    return row.status


def _action_status(action: PendingAction | None) -> str:
    """A pending action past its time is shown as expired; the row itself changes only when someone answers it."""
    if action is None:
        return "expired"
    if action.status == "pending" and action.expires_at <= utcnow():
        return "expired"
    return action.status


def _turn_details(session: Session, ctx: ToolContext, user_ids: set[int]) -> dict[int, dict]:
    details: dict[int, dict] = {uid: {"steps": [], "alerts": []} for uid in user_ids}
    if not user_ids:
        return details
    logs = session.scalars(
        select(ToolLog).where(ToolLog.member_id == ctx.member_id, ToolLog.family_id == ctx.family_id,
                              ToolLog.message_id.in_(user_ids))
        .order_by(ToolLog.id)).all()
    previews: dict[int, dict] = {}
    for row in logs:
        if row.tool_name in INTERNAL_ROWS:
            continue
        turn = details[row.message_id]
        turn["steps"].append({"step": row.step, "tool": row.tool_name, "arguments": row.arguments,
                              "status": _status(row), "latency_ms": row.latency_ms or 0})
        result = row.result if isinstance(row.result, dict) else {}
        if row.tool_name == "add_expense" and row.status == "ok":
            turn["alerts"].extend((result.get("data") or {}).get("alerts") or [])
        if row.status == "confirmation_required":
            previews[row.message_id] = {key: result.get("error", {}).get(key) for key in PENDING_KEYS}

    ids = [preview["confirmation_id"] for preview in previews.values()]
    actions = {action.id: action for action in session.scalars(
        select(PendingAction).where(PendingAction.member_id == ctx.member_id, PendingAction.id.in_(ids)))}
    for message_id, preview in previews.items():
        details[message_id]["pending_action"] = {**preview,
                                                 "status": _action_status(actions.get(preview["confirmation_id"]))}
    return details


def recent_conversation(session: Session, ctx: ToolContext, limit: int) -> list[dict]:
    """The caller's own last `limit` messages, oldest first. Never another member's, steps included."""
    own = (Message.family_id == ctx.family_id, Message.member_id == ctx.member_id)
    rows = list(reversed(session.scalars(select(Message).where(*own).order_by(Message.id.desc()).limit(limit)).all()))

    # The member's message before each reply; the first reply of the window may answer a message outside it.
    asked_by: dict[int, int] = {}
    previous = None
    if rows and rows[0].role == "assistant":
        previous = session.scalar(select(func.max(Message.id)).where(*own, Message.role == "user",
                                                                       Message.id < rows[0].id))
    for row in rows:
        if row.role == "user":
            previous = row.id
        elif previous is not None:
            asked_by[row.id] = previous
    details = _turn_details(session, ctx, set(asked_by.values()))

    messages = []
    for row in rows:
        item = {"id": row.id, "role": row.role, "content": row.content, "tool_summary": row.tool_summary,
                "created_at": row.created_at.isoformat()}
        if row.role == "assistant":
            item.update(details.get(asked_by.get(row.id), {"steps": [], "alerts": []}))
        messages.append(item)
    return messages
