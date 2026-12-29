"""زرّا التأكيد والإلغاء للتعديلات والحذوفات المعلّقة (§6.5 و§8).

يُكتب جواب الزر في المحادثة تماماً مثل «اي» أو «لا»، وبالدوال نفسها: رسالة العضو هي عنوان الزر، ثم رد الخادم. الطلب
المرفوض (404 أو 403 أو 409) لا يكتب شيئاً، حتى لا يصل إلى محادثة عضو شيء بسبب طلب ليس له.
"""
from fastapi import APIRouter

from app.agent.confirm import BUTTON_CANCEL, BUTTON_CONFIRM, answer_action, record_answer
from app.api.deps import ResourceId, SearchServices
from app.auth.dependencies import Context, DbSession

router = APIRouter(prefix="/actions", tags=["actions"])


# زر التأكيد: ينفّذ تعديل السائل أو حذفه المعلّق (مع خدمات البحث، لأن التعديل يحتاج إلى تضمين (embedding) جديد)، ويعيد
# النتيجة والرد ورقم رسالة الرد. ويجيب بـ 404 أو 403 أو 409 إن لم تكن العملية له أو لم تعد معلّقة.
@router.post("/{action_id}/confirm")
def confirm(action_id: ResourceId, session: DbSession, ctx: Context, rag: SearchServices):
    done = answer_action(session, ctx, action_id, True, rag.embedder, rag.vector_store)
    message_id = record_answer(session, ctx, BUTTON_CONFIRM, done)
    return {**done.result, "reply": done.reply, "message_id": message_id}


# زر الإلغاء: الطريقة نفسها للإلغاء، ولا شيء يُضمَّن هنا.
@router.post("/{action_id}/cancel")
def cancel(action_id: ResourceId, session: DbSession, ctx: Context):
    done = answer_action(session, ctx, action_id, False)
    message_id = record_answer(session, ctx, BUTTON_CANCEL, done)
    return {**done.result, "reply": done.reply, "message_id": message_id}
