"""يسجّل طلبات مشروع التخرج 1 إلى Groq بتغليف requests.post داخل العملية نفسها (§9.4)، من أجل gp1_answer.py
وgp1_truncation.py.

يرمي مشروع التخرج 1 الاستجابة بعد قراءة نصها، ولا يجوز تغيير baseline/ لهذا الغرض (D12)، فلا يمكن أخذ الاستهلاك
وfinish_reason والزمن والحالة إلا هنا. ويبقى منطقه ومحاولاته وحدوده كما هي. يضيف الغلاف شيئاً واحداً: ينتظر عندما
توشك رموز الدقيقة على النفاد. فليس في مشروع التخرج 1 محدِّد معدل، و429 سببه سرعة التجربة لا يقول شيئاً عن النظام
(§9.4: الطلبات متباعدة). أما استدعاءات Ollama فتمر كما هي.
"""
import time
from typing import Any

import requests

GROQ_HOST = "api.groq.com"
DAILY_RETRY_AFTER = 60.0  # كما في عميل الوكيل: retry-after أطول من هذه هي الحصة اليومية لا حد الدقيقة (§9.5)
TOKENS_NEEDED = 2000  # طلب من مشروع التخرج 1 مع max_tokens، بهذا الحجم تقريباً على الأكثر


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


class RequestLog:
    """يغلّف requests.post: يسجّل كل استدعاء إلى Groq (الحالة والتوقيت والاستهلاك وfinish reason) في `calls`، ويحفظ
    آخر ترويسات حد المعدل في `limits`، ويضبط `daily_quota` عند 429 قيمة retry-after فيه أطول من نافذة دقيقة. تستطيع
    الاختبارات أن تمرر `post` و`sleep` و`clock`.
    """
    def __init__(self, post: Any = None, sleep: Any = time.sleep, clock: Any = time.monotonic) -> None:
        self._post = post or requests.post
        self._sleep = sleep
        self._clock = clock
        self.calls: list[dict[str, Any]] = []
        self.daily_quota = False
        self.limits: dict[str, str] = {}
        self._free_tokens: float | None = None
        self._free_at = 0.0
        self._limit = 8000.0

    def install(self) -> None:
        """تستبدل requests.post في هذه العملية، فيمر كود مشروع التخرج 1 نفسه عبر `post` بلا تغيير فيه."""
        requests.post = self.post

    def _pace(self) -> float:
        """الثواني التي انتُظرت لتتوفر رموز الطلب التالي، من آخر ترويسات x-ratelimit."""
        if self._free_tokens is None:
            return 0.0
        free = self._free_tokens + (self._clock() - self._free_at) * self._limit / 60
        if free >= TOKENS_NEEDED:
            return 0.0
        wait = (TOKENS_NEEDED - free) * 60 / self._limit
        self._sleep(wait)
        return wait

    def post(self, url: str, **options: Any) -> Any:
        """البديل المغلِّف لـ requests.post. ينتظر استدعاء Groq رموز الدقيقة أولاً ثم يُسجَّل، ويمر أي عنوان آخر
        (Ollama) مباشرة. تعيد الاستجابة كما هي وتعيد رمي استثناءاتها.
        """
        if GROQ_HOST not in url:
            return self._post(url, **options)
        waited = self._pace()
        started = self._clock()
        try:
            response = self._post(url, **options)
        except Exception as exc:
            self.calls.append({"http_status": None, "error": type(exc).__name__, "waited_s": round(waited, 2),
                               "latency_ms": int((self._clock() - started) * 1000)})
            raise
        self.calls.append(self._record(response, waited, int((self._clock() - started) * 1000)))
        return response

    def _record(self, response: Any, waited: float, latency_ms: int) -> dict[str, Any]:
        """سجل استدعاء واحد من الاستجابة: الحالة والانتظار والزمن، وعند 200 أيضاً finish reason وطول النص وأعداد
        الرموز. وتحدّث رصيد الرموز الذي تستعمله `_pace` وعلامة الحصة اليومية.
        """
        headers = response.headers
        self.limits = {k: v for k, v in headers.items() if k.lower().startswith("x-ratelimit")}
        remaining, limit = _number(headers.get("x-ratelimit-remaining-tokens")), _number(headers.get("x-ratelimit-limit-tokens"))
        if remaining is not None:
            self._free_tokens, self._free_at = remaining, self._clock()
        if limit:
            self._limit = limit
        call: dict[str, Any] = {"http_status": response.status_code, "waited_s": round(waited, 2), "latency_ms": latency_ms}
        if response.status_code != 200:
            call["retry_after"] = _number(headers.get("retry-after"))
            call["error"] = response.text[:300]  # الجسم فقط: قد تحمل الترويسات ملفات تعريف ارتباط (cookies)
            if response.status_code == 429 and (call["retry_after"] or 0) > DAILY_RETRY_AFTER:
                self.daily_quota = True
            return call
        try:
            body = response.json()
            choice = body["choices"][0]
            usage = body.get("usage") or {}
        except (ValueError, KeyError, IndexError, TypeError):
            call["error"] = "unreadable body"
            return call
        call.update(
            finish_reason=choice.get("finish_reason"),
            content_length=len(choice["message"].get("content") or ""),
            prompt_tokens=usage.get("prompt_tokens") or 0,
            completion_tokens=usage.get("completion_tokens") or 0,
            reasoning_tokens=(usage.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0,
            cached_tokens=(usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0,
        )
        return call


def failure(calls: list[dict[str, Any]]) -> str | None:
    """لماذا فشل آخر طلب في رسالة ما، إن فشل. يُخفي مشروع التخرج 1 ذلك: عند خطأ API تجيب `_handle_query` بالملخص الخام
    وفيه أرقام صحيحة، بينما يجب أن يُحسب الطلب الفاشل خطأ (§9.3).
    """
    if not calls:
        return None
    last = calls[-1]
    if last.get("http_status") != 200:
        return f"api: {last.get('http_status')} {last.get('error', '')}".strip()
    if "error" in last:
        return f"api: {last['error']}"
    if not last.get("content_length"):
        return f"empty reply (finish_reason={last.get('finish_reason')})"
    return None
