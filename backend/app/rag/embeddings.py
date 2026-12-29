"""Ollama embeddings client (§1, A3 in §3.2): BGE-M3, 1024 dimensions.

The timeout is 120 s with 2 extra attempts, because the first request after a cold start
takes about 30 s (A3). `warmup()` sends that first request at start-up.

Every request, the warm-up included, carries `keep_alive` (OLLAMA_KEEP_ALIVE, default 60m). By default Ollama unloads
the model after 5 idle minutes, and the next expense then waited 13.9 s for it in the student's trial (step 8b). It is
not "forever", because the laptop has 7.7 GB of memory.
"""
import logging
import time

from typing import Any

import httpx

log = logging.getLogger(__name__)


class EmbeddingError(Exception):
    """Ollama could not give an embedding after every attempt, or gave an empty one."""
    pass


class OllamaEmbedder:
    """Embeds text with Ollama's /api/embed. `retries` extra attempts wait `retry_delay` × the attempt number;
    `transport` is replaced in the tests."""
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
        """An embedder for OLLAMA_BASE_URL, EMBEDDING_MODEL and OLLAMA_KEEP_ALIVE."""
        return cls(settings.ollama_base_url, settings.embedding_model, keep_alive=settings.ollama_keep_alive, **options)

    def embed(self, text: str) -> list[float]:
        """The embedding of `text` (1024 floats for BGE-M3). Raises EmbeddingError after the last failed attempt."""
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
        """One embedding request so that the model is loaded. Never raises."""
        started = time.perf_counter()
        try:
            dimensions = len(self.embed("warm-up"))
        except EmbeddingError as exc:
            return {"ok": False, "seconds": round(time.perf_counter() - started, 1), "error": str(exc)}
        return {"ok": True, "seconds": round(time.perf_counter() - started, 1), "dimensions": dimensions}

    def status(self) -> dict:
        """Is Ollama reachable now, and is the model pulled? Checked on every call (A4)."""
        try:
            response = self._client.get("/api/tags", timeout=3.0)
            response.raise_for_status()
            names = {m.get("name") for m in response.json().get("models", [])}
        except (httpx.HTTPError, ValueError) as exc:
            return {"ok": False, "error": str(exc)}
        available = self.model in names or f"{self.model}:latest" in names
        return {"ok": available, "model": self.model, "model_available": available}
