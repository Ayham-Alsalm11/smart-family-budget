"""Confirm and cancel buttons for pending edits and deletions (§6.5, §8).

A button answer is written into the conversation exactly like «اي» or «لا» in chat, by the same functions: the
member's message is the button's label, followed by the server's reply. A refused request (404, 403, 409) writes
nothing, so that nothing lands in a member's conversation because of a request that is not theirs.
"""
from fastapi import APIRouter

from app.agent.confirm import BUTTON_CANCEL, BUTTON_CONFIRM, answer_action, record_answer
from app.api.deps import ResourceId, SearchServices
from app.auth.dependencies import Context, DbSession

router = APIRouter(prefix="/actions", tags=["actions"])


# The confirm button: runs the caller's pending edit or deletion (with the search services, which an edit needs to
# re-embed) and returns its result, the reply and the id of the reply message. 404, 403 or 409 when it is not theirs or
# no longer pending.
@router.post("/{action_id}/confirm")
def confirm(action_id: ResourceId, session: DbSession, ctx: Context, rag: SearchServices):
    done = answer_action(session, ctx, action_id, True, rag.embedder, rag.vector_store)
    message_id = record_answer(session, ctx, BUTTON_CONFIRM, done)
    return {**done.result, "reply": done.reply, "message_id": message_id}


# The cancel button: the same for cancelling; nothing is embedded.
@router.post("/{action_id}/cancel")
def cancel(action_id: ResourceId, session: DbSession, ctx: Context):
    done = answer_action(session, ctx, action_id, False)
    message_id = record_answer(session, ctx, BUTTON_CANCEL, done)
    return {**done.result, "reply": done.reply, "message_id": message_id}
