"""عميل التضمينات (embeddings) من Ollama (§1، وA3 في §3.2): النموذج BGE-M3 بـ 1024 بُعداً.

المهلة 120 ثانية مع محاولتين إضافيتين، لأن أول طلب بعد تشغيل بارد يأخذ نحو 30 ثانية (A3). ترسل `warmup()` ذلك الطلب
الأول عند الإقلاع.

كل طلب، ومنه طلب التحمية، يحمل `keep_alive` (من OLLAMA_KEEP_ALIVE، وقيمته الافتراضية 60m). يزيل Ollama النموذج من
الذاكرة افتراضياً بعد 5 دقائق بلا استعمال، فانتظر المصروف التالي 13.9 ثانية في تجربة الطالب (الخطوة 8b). وليست
القيمة «إلى الأبد» لأن ذاكرة الحاسوب 7.7 GB.
"""
import logging
import time

from typing import Any

import httpx

log = logging.getLogger(__name__)


class EmbeddingError(Exception):
    """لم يستطع Ollama أن يعطي تضميناً بعد كل المحاولات، أو أعطى تضميناً فارغاً."""
    pass


class OllamaEmbedder:
    """يضمّن النص عبر /api/embed في Ollama. المحاولات الإضافية `retries` تنتظر `retry_delay` × رقم المحاولة، وتستبدل
    الاختبارات `transport`.
    """
    def __init__(
        self,
        base_url: str,
        model: str,
        timeout: float = 120.0,
        retries: int = 2,
        retry_delay: float = 1.0,
        transport: httpx.BaseTransport | None = None,
        keep_alive: str = "60m",
    ) -> None:
        self.model = model
        self.keep_alive = keep_alive
        self.retries = retries
        self.retry_delay = retry_delay
        self._client = httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout, transport=transport)

    @classmethod
    def from_settings(cls, settings: Any, **options: Any) -> "OllamaEmbedder":
        """مضمّن من OLLAMA_BASE_URL وEMBEDDING_MODEL وOLLAMA_KEEP_ALIVE."""
        return cls(settings.ollama_base_url, settings.embedding_model, keep_alive=settings.ollama_keep_alive, **options)

    def embed(self, text: str) -> list[float]:
        """تضمين `text` (1024 رقماً عشرياً مع BGE-M3). ترمي EmbeddingError بعد آخر محاولة فاشلة."""
        last_error: Exception | None = None
        for attempt in range(1 + self.retries):
            try:
                response = self._client.post("/api/embed", json={"model": self.model, "input": text, "keep_alive": self.keep_alive})
                response.raise_for_status()
                vectors = response.json().get("embeddings") or []
                if not vectors or not vectors[0]:
                    raise EmbeddingError("Ollama returned no embedding")
                return vectors[0]
            except (httpx.HTTPError, ValueError, EmbeddingError) as exc:
                last_error = exc
                log.warning("embedding attempt %d failed: %s", attempt + 1, exc)
                if attempt < self.retries:
                    time.sleep(self.retry_delay * (attempt + 1))
        raise EmbeddingError(f"embedding failed after {1 + self.retries} attempts: {last_error}") from last_error

    def warmup(self) -> dict:
        """طلب تضمين واحد حتى يُحمَّل النموذج في الذاكرة. لا ترمي خطأ أبداً."""
        started = time.perf_counter()
        try:
            dimensions = len(self.embed("warm-up"))
        except EmbeddingError as exc:
            return {"ok": False, "seconds": round(time.perf_counter() - started, 1), "error": str(exc)}
        return {"ok": True, "seconds": round(time.perf_counter() - started, 1), "dimensions": dimensions}

    def status(self) -> dict:
        """هل Ollama متاح الآن، وهل نُزِّل النموذج؟ يُفحص في كل استدعاء (A4)."""
        try:
            response = self._client.get("/api/tags", timeout=3.0)
            response.raise_for_status()
            names = {m.get("name") for m in response.json().get("models", [])}
        except (httpx.HTTPError, ValueError) as exc:
            return {"ok": False, "error": str(exc)}
        available = self.model in names or f"{self.model}:latest" in names
        return {"ok": available, "model": self.model, "model_available": available}
