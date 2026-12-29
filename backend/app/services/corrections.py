"""ذاكرة التصحيحات (§6.7، RQ3): تسجيل التصحيح، واسترجاع التصحيحات السابقة المشابهة.

لماذا؟ لكل عائلة عاداتها في التصنيف: قد تعدّ القهوة في الكافيه «أكل وشرب» لا «ترفيه». لا نعيد تدريب النموذج، بل
نتذكر تصحيح العائلة ونضعه مثالاً في الـ prompt عندما تصل رسالة مشابهة.

متى يُسجَّل التصحيح؟ عندما يتغير حقل حاسم (الفئة أو المبلغ أو العملة أو التاريخ) في مصروف أضافه الوكيل، من المحادثة
بعد التأكيد أو من PATCH. كلا الطريقين يستدعي `services.expenses.update_expense`، وهي تستدعي `record_edit` هنا، فلا
يمكن أن ينساه أحدهما. ويسجّل برنامج RQ3 تصحيحاته المحاكاة عبر `record_correction` أيضاً، فيكون للأسطر والمتجهات شكل
واحد أياً كان مصدرها.

كيف يُخزَّن؟ سطر في جدول `corrections`، ومتجه لنص الرسالة في مجموعة Chroma المسماة `corrections` (مسافة cosine).

كيف يُسترجع؟ في بداية كل دور تأخذ الحلقة أقرب تصحيحات إلى الرسالة الجديدة، بشرطين:
- `CORRECTIONS_K` = 3 على الأكثر: كل مثال يكلّف نحو 50 رمزاً في كل طلب من الدور (§6.7).
- المسافة لا تزيد على `max_distance` (الإعداد CORRECTIONS_MAX_DISTANCE = 0.54). اختيرت القيمة على قسم التطوير (dev)
  وحده، بإعادة تمثيل الاسترجاع بلا نموذج لغوي (eval/tune_corrections.py): أصغر حد يبلغ أعلى عدد من خطوات العادات
  التي وصلها تصحيح من عادتها، وهو 8 من 12. ولم يُلمس قسم الاختبار.

الخصوصية: النطاق مثل كل استعلام آخر (§5). يرى المسؤول تصحيحات العائلة، والعضو تصحيحاته وحده، لأن نص الرسالة قد يكشف
مصروف عضو آخر.
"""
import logging
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.agent.context import ToolContext
from app.db.models import Correction

log = logging.getLogger(__name__)

COLLECTION = "corrections"
DECISIVE_FIELDS = ("category", "amount", "currency", "date")
CORRECTIONS_K = 3


def _plain(value: Any) -> Any:
    """قيم تناسب JSON لأعمدة JSON ولبيانات Chroma الوصفية (لا يقبلان Decimal ولا date)."""
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, date):
        return value.isoformat()
    return value


def call_values(category: str, amount: Any, currency: str, day: Any) -> dict[str, Any]:
    """الحقول الحاسمة الأربعة من استدعاء add_expense بقيم تناسب JSON: شكل `wrong_call` و`corrected_call`."""
    return {"category": category, "amount": _plain(amount), "currency": currency, "date": _plain(day)}


def changed_fields(wrong: dict[str, Any], corrected: dict[str, Any]) -> list[str]:
    """الحقول الحاسمة (الفئة والمبلغ والعملة والتاريخ) التي تختلف قيمها بين الاستدعاءين، بهذا الترتيب."""
    return [name for name in DECISIVE_FIELDS if wrong.get(name) != corrected.get(name)]


def record_correction(
    session: Session,
    *,
    family_id: int,
    member_id: int,
    message: str,
    wrong_call: dict[str, Any],
    corrected_call: dict[str, Any],
    embedder: Any = None,
    vector_store: Any = None,
) -> Correction:
    """تخزّن تصحيحاً واحداً وتنسخ رسالته إلى Chroma. فشل التضمين يُسجَّل في السجل ويبقى السطر: لا يمكن استرجاع هذا
    التصحيح عندها، لكن التعديل الذي سببه لا يُلغى.
    """
    row = Correction(family_id=family_id, member_id=member_id, message=message,
                     wrong_call={k: _plain(v) for k, v in wrong_call.items()},
                     corrected_call={k: _plain(v) for k, v in corrected_call.items()})
    session.add(row)
    session.commit()
    if embedder is not None and vector_store is not None:
        try:
            vector_store.upsert(COLLECTION, str(row.id), embedder.embed(message), message, {
                "correction_id": row.id, "family_id": family_id, "member_id": member_id,
                "category": str(row.corrected_call.get("category") or ""),
                "wrong_category": str(row.wrong_call.get("category") or ""),
            })
        except Exception as exc:
            log.warning("embedding of correction #%s failed: %s", row.id, exc)
    return row


def record_edit(session: Session, expense: Any, before: dict[str, Any], embedder: Any = None,
                vector_store: Any = None) -> Correction | None:
    """تستدعيها update_expense بعد أن تحفظ `expense`. تسجّل تصحيحاً فقط لمصروف أضافه الوكيل ومعه رسالته الأصلية، وفقط
    إذا تغير حقل حاسم: الوصف الجديد وحده لا يعلّم شيئاً عن طريقة قراءة الوكيل للرسالة.
    """
    if not expense.created_by_agent or not (expense.source_text or "").strip():
        return None
    after = call_values(expense.category.name_ar, expense.amount, expense.currency, expense.expense_date)
    if not changed_fields(before, after):
        return None
    # member_id هو كاتب الرسالة (صاحب المصروف)، لا من عدّلها: قاعدة الخصوصية تتعلق بصاحب الكلام الذي في الرسالة.
    return record_correction(session, family_id=expense.family_id, member_id=expense.member_id,
                             message=expense.source_text, wrong_call=before, corrected_call=after,
                             embedder=embedder, vector_store=vector_store)


@dataclass(frozen=True)
class Retrieved:
    """تصحيح مسترجع واحد، مع مسافة cosine بينه وبين الرسالة الجديدة."""
    correction: Correction
    distance: float

    @property
    def line(self) -> str:
        """التصحيح على شكل سطر واحد في الـ system prompt (`example_line`)."""
        return example_line(self.correction)


def example_line(correction: Correction) -> str:
    """سطر قصير لكل تصحيح، ليبقى الـ prompt رخيصاً (§9.5): «الرسالة» ← الحقول المصححة (لا القديمة). إذا خلا الاستدعاء
    الخاطئ من الحقل (في RQ3، سأل النموذج أو استدعى أداة أخرى) تظهر الفئة وحدها.
    """
    wrong, right = correction.wrong_call, correction.corrected_call
    fields = [name for name in DECISIVE_FIELDS if name in wrong and wrong[name] != right.get(name)] or ["category"]
    parts = [f"{name}: {right.get(name)}" + (f" (not {wrong[name]})" if wrong.get(name) is not None else "")
             for name in fields]
    return f"«{correction.message}» → {', '.join(parts)}"


def similar_corrections(session: Session, ctx: ToolContext, message: str, embedder: Any, vector_store: Any,
                        max_distance: float, k: int = CORRECTIONS_K) -> list[Retrieved]:
    """أقرب `k` تصحيحات تحت `max_distance`، الأقرب أولاً، ضمن نطاق السائل. لا ترمي خطأ أبداً: الذاكرة عون إضافي، ويجب
    ألا يفشل الدور لأن Ollama أو ChromaDB متوقف.
    """
    if embedder is None or vector_store is None:
        return []
    try:
        hits = vector_store.query(COLLECTION, ctx, embedder.embed(message), n_results=k)
    except Exception as exc:
        log.warning("retrieving corrections failed: %s", exc)
        return []
    found = []
    for hit in hits:
        if hit["distance"] is None or hit["distance"] > max_distance:
            continue
        row = session.get(Correction, int(hit["metadata"]["correction_id"]))
        # يُعاد فحص النطاق في SQL، حتى لا يعتمد أبداً على مرشح مخزن المتجهات وحده.
        if row is None or row.family_id != ctx.family_id or (not ctx.is_manager and row.member_id != ctx.member_id):
            continue
        found.append(Retrieved(row, float(hit["distance"])))
    return sorted(found, key=lambda r: r.distance)[:k]
