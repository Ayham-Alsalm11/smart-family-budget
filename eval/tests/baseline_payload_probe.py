"""يطبع الطلبين اللذين يبنيهما مشروع التخرج 1، بلا إرسالهما (§3.1). يشغّله test_baseline_overrides.py.

يحتاج إلى بيئة venv الجذر لمشروع التخرج 1 وإلى baseline/ مجلدَ عمل، ولهذا هو سكربت وليس جزءاً من الاختبار: ليس في
backend/.venv مكتبات مشروع التخرج 1 ولا مجلد عمله.
"""
import json
import os
import sys

sys.path.insert(0, os.getcwd())

import requests  # noqa: E402

from src.chat.engine import ChatEngine  # noqa: E402
from src.llm.parser import ExpenseParser  # noqa: E402

sent = []


class FakeReply:
    def raise_for_status(self):
        pass

    def json(self):
        return {"choices": [{"message": {"content": "ok"}}]}


def fake_post(url, **options):
    sent.append(options["json"])
    return FakeReply()


requests.post = fake_post
ExpenseParser("not-a-key")._call_llm("system", "user")
# تفتح __init__ عادةً ChromaDB وتستدعي Ollama، و_call_llm لا تحتاج إلى أي منهما
engine = ChatEngine.__new__(ChatEngine)
engine.api_key = "not-a-key"
engine._call_llm("system", "user")
print(json.dumps({"parser": sent[0], "engine": sent[1]}))
