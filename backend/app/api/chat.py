"""المساران POST /chat وGET /messages (§8). يُوصَل إلى النموذج بالعميل الواحد الموجود في app.state.

POST /chat هو بداية رحلة الرسالة: يبني ToolContext من رمز الدخول ثم يستدعي run_turn. أما GET /messages فيعطي كل رد
سابق خطواته وتنبيهاته وعمليته المعلّقة كما أعطاها /chat (services/conversation.py)، حتى تعرضها صفحة الويب بعد إعادة
التحميل.
"""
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


# دور واحد من الوكيل (§6.1): الرد، وخطوات الأدوات، وتنبيهات الميزانية، ورقم الرسالة، والعملية المعلّقة إن كان هناك
# تعديل أو حذف ينتظر التأكيد. الجواب 503 إذا لم يكن في الخادم مفتاح Groq.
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


# محادثة السائل نفسه، من الأقدم إلى الأحدث. الـ docstring بالإنكليزية لأن FastAPI ينشرها في مخطط OpenAPI.
@router.get("/messages")
def messages(session: DbSession, ctx: Context, limit: Annotated[int, Query(ge=1, le=200)] = 50):
    """The caller's own conversation: the last `limit` messages, oldest first."""
    return {"messages": recent_conversation(session, ctx, limit)}
