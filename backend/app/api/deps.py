"""أجزاء مشتركة بين المسارات (§8): أنواع الأرقام المعرِّفة (ids)، وخدمات البحث للطلب الحالي.

لا يُكتب نوع الإرجاع لدوال المسارات عن قصد: مع `-> dict` يرسل FastAPI المبالغ من نوع Decimal نصوصاً لا أرقاماً.
"""
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import Depends, Path, Request

MAX_ID = 2 ** 63 - 1  # حد INTEGER في SQLite. الرقم الأكبر يفشل في برنامج التشغيل (driver) بدل أن يعطي 404
ResourceId = Annotated[int, Path(ge=1, le=MAX_ID)]


@dataclass(frozen=True)
class Rag:
    """المُضمِّن (embedder) ومخزن المتجهات لطلب واحد، وكلاهما None إذا كانت إحدى الخدمتين متوقفة."""
    embedder: Any = None
    vector_store: Any = None


def get_rag(request: Request) -> Rag:
    """يُفحص في كل استدعاء (A4). إذا كان Ollama أو ChromaDB متوقفاً يُسجَّل المصروف مع ذلك، وتجيب `search_expenses` بـ
    not_available.
    """
    state = request.app.state
    if not state.embedder.status()["ok"]:
        return Rag()
    if state.vector_store is None:
        try:
            state.vector_store = state.vector_store_factory(state.settings)
        except Exception:
            return Rag()
    return Rag(state.embedder, state.vector_store)


SearchServices = Annotated[Rag, Depends(get_rag)]
