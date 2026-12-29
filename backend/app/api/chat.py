"""POST /chat and GET /messages (§8). The model is reached through the one client in app.state.

GET /messages gives each earlier reply the same steps, alerts and pending action that /chat gave it
(services/conversation.py), so the web page can show them after a reload."""
from typing import Annotated

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, StringConstraints

from app.agent.loop import TurnOptions, run_turn
from app.api.deps import SearchServices
from app.auth.dependencies import AppSettings, Context, DbSession
from app.services.conversation import recent_conversation
from app.services.errors import UnavailableError

router = APIRouter(tags=["chat"])

MAX_MESSAGE = 1000
MessageText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_MESSAGE)]


class Chat(BaseModel):
    message: MessageText


# One agent turn (§6.1): the reply, its tool steps, budget alerts, the message id, and the pending action when an edit
# or deletion awaits confirmation. 503 when the server has no Groq key.
@router.post("/chat")
def chat(body: Chat, request: Request, session: DbSession, ctx: Context, settings: AppSettings,
         rag: SearchServices):
    client = request.app.state.llm
    if client is None:
        raise UnavailableError("المحادثة متوقفة: مفتاح Groq غير موجود في إعدادات الخادم.")
    turn = run_turn(session, ctx, body.message, client, embedder=rag.embedder, vector_store=rag.vector_store,
                    max_steps=settings.llm_max_steps, options=TurnOptions.from_settings(settings))
    reply = {"reply": turn.reply, "steps": [step.as_dict() for step in turn.steps], "alerts": turn.alerts,
             "message_id": turn.message_id}
    if turn.pending_action:
        reply["pending_action"] = turn.pending_action
    return reply


@router.get("/messages")
def messages(session: DbSession, ctx: Context, limit: Annotated[int, Query(ge=1, le=200)] = 50):
    """The caller's own conversation: the last `limit` messages, oldest first."""
    return {"messages": recent_conversation(session, ctx, limit)}
