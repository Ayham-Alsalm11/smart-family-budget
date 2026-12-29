"""ChromaDB بوضع الخادم (HttpClient)، ومجموعتان `expenses` و`corrections` بمسافة جيب التمام (cosine).

تحتفظ البيانات الوصفية بأنواعها الحقيقية (family_id وmember_id عددان صحيحان). وكل استعلام مقيَّد بـ
`scope_filter(ctx)`: العائلة، ومعها العضو نفسه إذا كان السائل عضواً عادياً (§5، P8).
"""
from typing import Any

import chromadb

from app.agent.context import ToolContext

COLLECTIONS = ("expenses", "corrections")
COSINE = {"hnsw:space": "cosine"}


class VectorStoreError(Exception):
    """المجموعة موجودة بدالة مسافة غير cosine، فلا يمكن الوثوق بمسافاتها."""
    pass


def scope_filter(ctx: ToolContext) -> dict[str, Any]:
    """مرشح `where` في Chroma لنطاق السائل: العائلة للمسؤول، وعناصر العضو نفسه للعضو."""
    if ctx.is_manager:
        return {"family_id": ctx.family_id}
    return {"$and": [{"family_id": ctx.family_id}, {"member_id": ctx.member_id}]}


def collection_space(collection: Any) -> str:
    """دالة المسافة لمجموعة، من بياناتها الوصفية القديمة أو من إعداداتها."""
    space = (collection.metadata or {}).get("hnsw:space")
    if space:
        return space
    configuration = getattr(collection, "configuration", None) or {}
    hnsw = configuration.get("hnsw") or {}
    return hnsw.get("space") or "l2"


class ChromaVectorStore:
    """خادم ChromaDB على `host`:`port`، ويحل `client` محله في الاختبارات."""
    def __init__(self, host: str, port: int, client: Any | None = None) -> None:
        self._client = client if client is not None else chromadb.HttpClient(host=host, port=port)

    def heartbeat(self) -> int:
        """نبضة Chroma (بالنانوثانية). ترمي خطأ إذا كان الخادم متوقفاً (يستعملها /health والـ CLI)."""
        return self._client.heartbeat()

    def collection(self, name: str) -> Any:
        """إحدى المجموعتين، وتُنشأ بمسافة cosine إن لم تكن موجودة. أي اسم آخر يرمي ValueError."""
        if name not in COLLECTIONS:
            raise ValueError(f"unknown collection {name!r}")
        return self._client.get_or_create_collection(name=name, metadata=COSINE)

    def ensure_collections(self) -> dict[str, str]:
        """تنشئ المجموعتين عند الحاجة وتتأكد أنهما تستعملان مسافة cosine."""
        spaces = {name: collection_space(self.collection(name)) for name in COLLECTIONS}
        wrong = {name: space for name, space in spaces.items() if space != "cosine"}
        if wrong:
            raise VectorStoreError(f"collections without cosine distance: {wrong}")
        return spaces

    def reset_collections(self) -> int:
        """تحذف المجموعتين بكل ما فيهما، وتعيد عدد المتجهات المحذوفة."""
        existing = {c.name for c in self._client.list_collections()}
        removed = 0
        for name in COLLECTIONS:
            if name in existing:
                removed += self.collection(name).count()
                self._client.delete_collection(name)
        return removed

    def upsert(self, collection: str, item_id: str, embedding: list[float], document: str,
               metadata: dict[str, Any]) -> None:
        """تخزّن عنصراً أو تستبدله، مع متجهه ونصه وبياناته الوصفية."""
        self.collection(collection).upsert(
            ids=[item_id], embeddings=[embedding], documents=[document], metadatas=[metadata])

    def delete(self, collection: str, item_id: str) -> None:
        """تحذف عنصراً واحداً من المجموعة."""
        self.collection(collection).delete(ids=[item_id])

    def query(self, collection: str, ctx: ToolContext, embedding: list[float], n_results: int = 5,
              where: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        """أقرب `n_results` عنصراً ضمن نطاق السائل (وضمن `where` إن أُعطي)، الأقرب أولاً، ولكل منها رقمه ونصه وبياناته
        الوصفية ومسافة cosine.
        """
        scope = scope_filter(ctx)
        if where:
            conditions = scope["$and"] if "$and" in scope else [scope]
            scope = {"$and": [*conditions, where]}
        result = self.collection(collection).query(query_embeddings=[embedding], n_results=n_results, where=scope)
        return [
            {"id": item_id, "document": document, "metadata": metadata, "distance": distance}
            for item_id, document, metadata, distance in zip(
                result["ids"][0], result["documents"][0], result["metadatas"][0], result["distances"][0])
        ]
