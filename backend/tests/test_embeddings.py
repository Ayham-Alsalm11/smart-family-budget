"""عميل Ollama (§1): كل طلب يُبقي bge-m3 محمّلاً مدة OLLAMA_KEEP_ALIVE (الخطوة 8b، القرار D)."""
import json

import httpx

from app.rag.embeddings import OllamaEmbedder
from app.settings import Settings


def recording_transport(sent: list[dict]) -> httpx.MockTransport:
    def handle(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"embeddings": [[0.1, 0.2]]})
    return httpx.MockTransport(handle)


def test_embedding_and_warmup_carry_keep_alive_from_the_setting():
    sent: list[dict] = []
    settings = Settings(_env_file=None, ollama_keep_alive="90m")
    embedder = OllamaEmbedder.from_settings(settings, transport=recording_transport(sent))
    assert embedder.embed("دفعت 5000 بنزين") == [0.1, 0.2]
    assert embedder.warmup()["ok"]
    assert [body["keep_alive"] for body in sent] == ["90m", "90m"]
    assert sent[0] == {"model": "bge-m3", "input": "دفعت 5000 بنزين", "keep_alive": "90m"}


def test_keep_alive_defaults_to_an_hour_and_reads_the_environment(monkeypatch):
    assert Settings(_env_file=None).ollama_keep_alive == "60m"
    monkeypatch.setenv("OLLAMA_KEEP_ALIVE", "2h")
    assert Settings(_env_file=None).ollama_keep_alive == "2h"
