"""ذاكرة المحادثة (§6.8)، والربط بين سؤال التوضيح وجوابه (§6.6).

لماذا؟ النموذج لا يتذكر شيئاً بين طلب وآخر. في مشروع التخرج 1 كانت كل رسالة مستقلة، فإذا سأل النظام عن المبلغ ضاع
السياق عند وصول الجواب.

أين تدخل؟ في بداية كل دور: يرى النموذج رسائل العضو الأخيرة نفسها، بترتيب الزمن، بين الـ system prompt والرسالة
الجديدة. وتحمل رسائل المساعد ملخص أدواتها (tool_summary) بين قوسين، حتى يمكن ربط «امسح التاني» برقم مصروف. وهذه
الأرقام نفسها هي ما تقبله known_expense_ids في التعديل والحذف (§6.5).
"""
import re
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.context import ToolContext
from app.db.models import Message, utcnow
from app.llm.client import estimate_prompt_tokens

MAX_REPLY_CHARS = 300
LINK = " ← "
_SUMMARY_ID = re.compile(r"#(\d+)")
# الرقم المعلَّم وحده رقم مصروف: الرقم المجرد في «امسح مصروف 5000» مبلغ.
_NAMED_ID = re.compile(r"(?:#|رقم|\bid\b)\s*:?\s*(\d+)", re.IGNORECASE)


def recent_messages(session: Session, ctx: ToolContext, count: int, hours: int) -> list[Message]:
    """آخر count رسالة للعضو خلال آخر hours ساعة، من الأقدم إلى الأحدث. ولا رسائل لأي عضو آخر أبداً، ولو كان السائل
    مسؤول العائلة.
    """
    if count <= 0:
        return []
    rows = session.scalars(
        select(Message)
        .where(Message.family_id == ctx.family_id, Message.member_id == ctx.member_id,
               Message.created_at >= utcnow() - timedelta(hours=hours))
        .order_by(Message.id.desc()).limit(count)
    ).all()
    return list(reversed(rows))


def _to_chat(row: Message) -> dict:
    """رسالة محفوظة على شكل رسالة محادثة للنموذج. يُقصّ الرد الطويل عند MAX_REPLY_CHARS، ويضاف ملخص الأدوات بين قوسين
    حتى يرى النموذج أي المصاريف كان الرد عنها.
    """
    if row.role == "user":
        return {"role": "user", "content": row.content}
    content = row.content
    if len(content) > MAX_REPLY_CHARS:
        content = content[:MAX_REPLY_CHARS] + "…"
    if row.tool_summary:
        content = f"{content} ({row.tool_summary})"
    return {"role": "assistant", "content": content}


def memory_for_model(history: list[Message], max_tokens: int) -> list[dict]:
    """history على شكل رسائل محادثة، وتُحذف أقدمها إذا تجاوزت السقف التقريبي للرموز: كل طلب يدفع ثمن الذاكرة من حد
    الرموز في الدقيقة.
    """
    chat = [_to_chat(row) for row in history]
    while chat and estimate_prompt_tokens(chat) > max_tokens:
        chat.pop(0)
    return chat


def known_expense_ids(history: list[Message], memory: list[dict], message: str) -> set[int]:
    """أرقام المصاريف التي أظهرتها المحادثة حتى الآن: في ملخصات الرسائل المرسلة فعلاً، وفي كلام المستخدم نفسه. قد تكون
    memory أقصر من history، لأن سقف الرموز يُسقط أقدم الرسائل.
    """
    sent = history[-len(memory):] if memory else []
    ids = {int(found) for row in sent for found in _SUMMARY_ID.findall(row.tool_summary or "")}
    return ids | {int(found) for found in _NAMED_ID.findall(message)}


def linked_source_text(history: list[Message], message: str) -> str:
    """بعد سؤال التوضيح: "<الرسالة الأصلية> ← <الجواب>"، ويُحفظ لذاكرة التصحيحات (§6.7). الجواب وحده («لأبو أحمد») لا
    يكفي لاحقاً للتعرف على رسالة مشابهة.

    السؤال الثاني المتتالي يطيل السلسلة: «دفعت 50 ← لأبو أحمد ← كانت حق خضرا».
    """
    parts = [message]
    index = len(history) - 1
    while index >= 1 and history[index].ended_by == "clarification" and history[index - 1].role == "user":
        parts.insert(0, history[index - 1].content)
        index -= 2
    return LINK.join(parts)
