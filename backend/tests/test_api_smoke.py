"""فحص مفتاح Groq في بداية scripts/api_smoke.py (الخطوة 10b): بلا مفتاح يتوقف السكربت قبل أن يبدأ شيئاً. ولا يستدعي
الاختبار Groq.
"""
import pytest

from app.settings import Settings
from scripts import api_smoke


@pytest.mark.parametrize("key", [None, ""])
def test_stops_without_a_groq_key(key, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(api_smoke, "get_settings", lambda: Settings(_env_file=None, groq_api_key=key))
    monkeypatch.setattr(api_smoke, "BACKEND_DIR", tmp_path)
    monkeypatch.setattr(api_smoke, "scenario", lambda *_: pytest.fail("the scenario must not start"))
    assert api_smoke.main([]) == 2
    captured = capsys.readouterr()
    assert "GROQ_API_KEY is missing" in captured.err and captured.out == ""
    assert list(tmp_path.iterdir()) == [], "no measurements folder and no report"
