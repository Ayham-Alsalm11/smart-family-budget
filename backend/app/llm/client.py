"""عميل Groq (§6.3): استدعاء أدوات أصلي (native tool calling)، أو بديل احتياطي بنص JSON وبالمخططات نفسها.

لماذا عميل خاص بنا؟ في مشروع التخرج 1 فشلت جمل كثيرة من التقييم بسبب أخطاء الـ API ثم استُبعدت من الحساب. هنا يُعاد
الطلب عند الأخطاء المؤقتة، وكل فشل يبقى مسجلاً ومحسوباً. وكل طلبات الوكيل والتقييم إلى النموذج تمر من هنا.

- المحاولات: تُعاد عند انتهاء المهلة، وأخطاء الاتصال، و5xx، و429، بانتظار يتضاعف مع زيادة عشوائية صغيرة (backoff مع
  jitter). بعد 429 ننتظر قيمة `retry-after` إن وُجدت. وإذا زادت على دقيقة فهي الحصة اليومية، فيتوقف العميل فوراً.
- لا يعيد None أبداً (A1): بعد آخر محاولة يرمي خطأ `LLMError` من نوع محدد.
- حد المعدل: محدِّد لكل نموذج يبقي الطلبات تحت حد الرموز في الدقيقة، من نافذة متحركة لاستهلاكه ومن ترويسات
  `x-ratelimit-*`، فنتجنب 429 بدل أن نعالجه بعد وقوعه. يحجز كل طلب تقدير الـ prompt مع كامل `max_tokens`.
- الرد المقطوع عند `max_tokens` خطأ (`LLMTruncatedError`)، وليس جواباً قصيراً.
- الرد بلا نص وبلا استدعاء أداة يُبلَّغ عنه بالحالة `empty` مع ما احتوته الاستجابة: لا نحتفظ بالجسم الخام، فهذا هو
  الأثر الوحيد لسبب ما حدث (§6.2).
- عميل واحد يخدم كل طلبات الـ API: حالته المشتركة محمية بأقفال، والطلب المنتظر ينام خارجها حتى لا يوقف غيره.
- عدّ الفشل: كل محاولة، ناجحة أو فاشلة، يُبلَّغ عنها عبر `on_attempt`، وتكتبها حلقة الوكيل في `llm_calls`.
"""
import json
import random
import re
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx

GROQ_URL = "https://api.groq.com/openai/v1"
MAX_RETRY_WAIT = 60.0  # قيمة retry-after أطول من هذه تعني الحصة اليومية، لا حد الدقيقة
_PRIVATE_HEADERS = {"authorization", "cookie", "set-cookie"}
_KNOWN_MESSAGE_FIELDS = {"role", "content", "tool_calls", "reasoning"}
_UNSET: Any = object()


# ---------- الأخطاء ----------

class LLMError(Exception):
    """أساس كل فشل ترميه `GroqClient.chat`. الحقل `kind` هو الحالة المكتوبة في `llm_calls`، و`retryable` يقول هل تعيد
    chat المحاولة، و`http_status` يكون None إذا لم تصل استجابة.
    """
    kind = "error"
    retryable = False
    usage: "Usage | None" = None  # ما كلّفه الاستدعاء الفاشل مع ذلك، إن عُرف

    def __init__(self, message: str, http_status: int | None = None) -> None:
        super().__init__(message)
        self.http_status = http_status


class LLMTimeoutError(LLMError):
    """انتهت مهلة الطلب: تُعاد المحاولة."""
    kind = "timeout"
    retryable = True


class LLMServerError(LLMError):
    """خطأ 5xx أو خطأ اتصال: تُعاد المحاولة."""
    kind = "server_error"
    retryable = True


class LLMRateLimitError(LLMError):
    """خطأ 429: تُعاد المحاولة بعد `retry_after` ثانية (من الترويسة) أو بعد الانتظار المتضاعف. إذا زادت `retry_after`
    على دقيقة فهي الحصة اليومية، وتتوقف chat فوراً.
    """
    kind = "rate_limited"
    retryable = True

    def __init__(self, message: str, http_status: int | None = 429, retry_after: float | None = None) -> None:
        super().__init__(message, http_status)
        self.retry_after = retry_after


class LLMRequestError(LLMError):
    """خطأ 4xx غير 429 (طلب خاطئ، أو نموذج غير معروف، أو مفتاح غير صالح): لا تُعاد المحاولة، لأن الطلب نفسه سيفشل
    ثانية.
    """

    kind = "request_error"


class LLMToolValidationError(LLMRequestError):
    """خطأ Groq 400 `tool_use_failed`: استدعاء النموذج للأداة لا يطابق المخطط. تترك الحلقة للنموذج أن يصلحه."""

    kind = "tool_use_failed"


class LLMTruncatedError(LLMError):
    """finish_reason = length: بلغ الرد حد `max_tokens`، فلا يمكن اعتباره كاملاً. لا تُعاد المحاولة، لأن الطلب نفسه
    سيُقطع في الموضع نفسه.
    """

    kind = "truncated"


class LLMResponseError(LLMError):
    """استجابة HTTP 200 بجسم لا يمكن قراءته."""

    kind = "bad_response"


# ---------- النتائج ----------

@dataclass
class Usage:
    """رموز (tokens) استدعاء واحد كما يبلّغ عنها Groq، ويمكن جمعها بالعامل `+`."""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    reasoning_tokens: int = 0
    cached_tokens: int = 0  # جزء من prompt_tokens: قُرئ من ذاكرة Groq المؤقتة للـ prompt

    @property
    def total_tokens(self) -> int:
        """رموز الـ prompt مع رموز الرد (رموز التفكير (reasoning) جزء من رموز الرد)."""
        return self.prompt_tokens + self.completion_tokens

    def __add__(self, other: "Usage") -> "Usage":
        return Usage(self.prompt_tokens + other.prompt_tokens, self.completion_tokens + other.completion_tokens,
                     self.reasoning_tokens + other.reasoning_tokens, self.cached_tokens + other.cached_tokens)

    @classmethod
    def from_api(cls, usage: dict | None) -> "Usage":
        """تقرأ كائن `usage` من Groq، والحقول الناقصة تُحسب 0."""
        usage = usage or {}
        completion = usage.get("completion_tokens_details") or {}
        prompt = usage.get("prompt_tokens_details") or {}
        return cls(usage.get("prompt_tokens") or 0, usage.get("completion_tokens") or 0,
                   completion.get("reasoning_tokens") or 0, prompt.get("cached_tokens") or 0)

    def as_dict(self) -> dict:
        """الاستهلاك مع مجموعه، كما يُحفظ في نتائج الأدوات والتقارير."""
        return {"prompt": self.prompt_tokens, "completion": self.completion_tokens,
                "reasoning": self.reasoning_tokens, "cached": self.cached_tokens, "total": self.total_tokens}


@dataclass
class ToolCall:
    """استدعاء أداة واحد من النموذج. تكون `arguments` فارغة (None) إذا لم تكن كائن JSON، ويقول `error` عندها السبب،
    وتحفظ `raw_arguments` النص كما أُرسل.
    """
    id: str
    name: str
    arguments: dict | None  # None إذا لم تكن وسائط النموذج كائن JSON
    raw_arguments: str
    error: str | None = None


@dataclass
class Attempt:
    """محاولة HTTP واحدة كما يُبلَّغ عنها إلى `on_attempt`، وتكتبها حلقة الوكيل سطراً في `llm_calls`."""
    model: str
    attempt: int
    status: str  # ok أو empty أو timeout أو server_error أو rate_limited أو request_error أو bad_response أو truncated
    http_status: int | None
    latency_ms: int
    usage: Usage | None = None
    error: str | None = None
    waited_ms: int = 0  # الزمن الذي أخّر فيه المحدِّد هذا الطلب
    retry_after: float | None = None  # من خطأ 429


@dataclass
class LLMResponse:
    """رد ناجح: نصه أو استدعاءات أدواته، والاستهلاك والزمن، وعدد المحاولات التي احتاجها، ورسالة المساعد التي تُضاف إلى
    المحادثة قبل نتائج الأدوات.
    """
    model: str
    content: str | None
    tool_calls: list[ToolCall]
    usage: Usage
    latency_ms: int
    attempts: int
    assistant_message: dict  # تُضاف إلى المحادثة قبل نتائج الأدوات
    finish_reason: str | None = None
    empty_details: dict | None = None  # يُملأ إذا لم يكن في الرد نص ولا استدعاء أداة


# ---------- حد المعدل (rate limiting) ----------

_DURATION = re.compile(r"^(?:(\d+(?:\.\d+)?)h)?(?:(\d+(?:\.\d+)?)m(?!s))?(?:(\d+(?:\.\d+)?)s)?(?:(\d+(?:\.\d+)?)ms)?$")


def parse_duration(value: str | None) -> float | None:
    """قيم إعادة التعيين من Groq ('2.25s' و'1m26.4s' و'7.66ms') أو ثواني retry-after، محوَّلة إلى ثوانٍ."""
    if not value:
        return None
    try:
        return float(value)
    except ValueError:
        pass
    match = _DURATION.match(value.strip())
    if not match or not any(match.groups()):
        return None
    hours, minutes, seconds, millis = (float(g) if g else 0.0 for g in match.groups())
    return hours * 3600 + minutes * 60 + seconds + millis / 1000


class RateLimiter:
    """يبقي نموذجاً واحداً تحت حد الرموز في الدقيقة، بأقل انتظار ممكن.

    - بعد كل استجابة تعطي `x-ratelimit-remaining-tokens` الرصيد المتاح، ويعيد Groq ملأه باستمرار بنحو limit/60
      رمزاً في الثانية، فلا ينتظر الطلب إلا الجزء الناقص.
    - قبل وصول أول ترويسة تُستعمل نافذة متحركة من 60 ثانية لاستهلاك المحدِّد نفسه.
    - يُعايَر تقدير الـ prompt لكل نموذج: متوسط متحرك لنسبة الرموز الفعلية إلى المقدَّرة مع هامش أمان صغير، لأن
      التقدير الخام زاد على الحقيقة بنحو 1.7 مرة في الخطوة 5a.
    """

    def __init__(self, tokens_per_minute: int = 8000, window: float = 60.0,
                 clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep,
                 margin: float = 0.1, smoothing: float = 0.3) -> None:
        self.limit = tokens_per_minute
        self.window = window
        self.margin = margin
        self.smoothing = smoothing
        self.ratio = 1.0  # متوسط متحرك لنسبة الفعلي إلى التقدير الخام
        self.observations = 0
        self._clock = clock
        self._sleep = sleep
        self._lock = threading.Lock()
        self._events: deque[list] = deque()  # [الوقت، الرموز، ثواني الانتظار]، تُستعمل إلى أن تصل أول ترويسات
        self._budget: float | None = None  # الرموز المتاحة عند _budget_at، من الترويسات
        self._budget_at = 0.0
        self.waited_total = 0.0

    def calibrate(self, raw_estimate: int) -> int:
        """تقدير الـ prompt الخام مصححاً بالنسبة الملاحظة، مع هامش الأمان."""
        return int(raw_estimate * self.ratio * (1 + self.margin)) + 1

    def observe(self, raw_estimate: int, actual_tokens: int) -> None:
        """تحرّك النسبة نحو نسبة الرموز الفعلية إلى المقدَّرة في استجابة واحدة (ولا تنزل تحت 0.1)."""
        if raw_estimate <= 0 or actual_tokens <= 0:
            return
        ratio = actual_tokens / raw_estimate
        with self._lock:
            self.ratio = ratio if self.observations == 0 else (1 - self.smoothing) * self.ratio + self.smoothing * ratio
            self.ratio = max(self.ratio, 0.1)
            self.observations += 1

    def _used(self, now: float) -> int:
        while self._events and self._events[0][0] + self.window <= now:
            self._events.popleft()
        return sum(event[1] for event in self._events)

    def _available(self, now: float) -> float:
        return min(self.limit, self._budget + (now - self._budget_at) * self.limit / self.window)

    def _delay(self, now: float, estimate: int) -> float:
        """الثواني الباقية حتى تتسع الميزانية لـ `estimate` رمزاً، أو 0 بعد حجزها منها."""
        needed = min(estimate, self.limit)
        if self._budget is not None:
            available = self._available(now)
            if needed <= available:
                self._budget, self._budget_at = available - needed, now
                return 0.0
            return max((needed - available) * self.window / self.limit, 0.05)
        if self._used(now) + estimate <= self.limit or not self._events:
            return 0.0
        return max(self._events[0][0] + self.window - now, 0.05)

    def acquire(self, estimate: int) -> list:
        """تنتظر حتى تتسع الميزانية لـ `estimate` رمزاً ثم تحجزها. تعيد الحجز لتستعمله `settle`، وعنصره الثالث هو
        الزمن الذي انتظره هذا الطلب.
        """
        waited = 0.0
        while True:
            with self._lock:
                now = self._clock()
                delay = self._delay(now, estimate)
                if not delay:
                    event = [now, estimate, waited]
                    self._events.append(event)
                    return event
                self.waited_total += delay
            # النوم خارج القفل: يستطيع طلب أصغر أن يمر في هذه الأثناء.
            self._sleep(delay)
            waited += delay

    @staticmethod
    def settle(event: list, tokens: int) -> None:
        """تضع مكان الحجز الرموز المستهلكة فعلاً."""
        event[1] = tokens

    def update(self, headers: httpx.Headers | dict) -> None:
        """تقرأ الحد والرموز الباقية من ترويسات `x-ratelimit-*` في الاستجابة."""
        limit = headers.get("x-ratelimit-limit-tokens")
        remaining = headers.get("x-ratelimit-remaining-tokens")
        with self._lock:
            if limit and limit.isdigit():
                self.limit = int(limit)
            if remaining is not None and remaining.lstrip("-").isdigit():
                self._budget, self._budget_at = float(remaining), self._clock()


def estimate_prompt_tokens(messages: Any, tools: Any = None) -> int:
    """حجم تقريبي: نحو 3 محارف لكل رمز."""
    return len(json.dumps([messages, tools], ensure_ascii=False)) // 3


# ---------- بديل JSON (TOOL_MODE=json) ----------

JSON_MODE_INSTRUCTIONS = (
    "Tools are described below as JSON schemas. Answer with one JSON object only: either "
    '{"tool_calls": [{"name": "<tool>", "arguments": {...}}]} to call tools, or {"reply": "<text>"} '
    "to answer the user. Tool results come back in messages that start with TOOL RESULT."
)


def _to_json_mode(messages: list[dict], tools: list[dict]) -> list[dict]:
    schemas = json.dumps([t["function"] for t in tools], ensure_ascii=False, separators=(",", ":"))
    names: dict[str, str] = {}
    converted = []
    for message in messages:
        role = message["role"]
        if role == "system":
            converted.append({"role": "system",
                              "content": f"{message['content']}\n\n{JSON_MODE_INSTRUCTIONS}\nTools: {schemas}"})
        elif role == "assistant" and message.get("tool_calls"):
            calls = []
            for call in message["tool_calls"]:
                names[call["id"]] = call["function"]["name"]
                try:
                    arguments = json.loads(call["function"]["arguments"])
                except (TypeError, ValueError):
                    arguments = call["function"]["arguments"]
                calls.append({"name": call["function"]["name"], "arguments": arguments})
            converted.append({"role": "assistant", "content": json.dumps({"tool_calls": calls}, ensure_ascii=False)})
        elif role == "tool":
            name = names.get(message.get("tool_call_id"), "tool")
            converted.append({"role": "user", "content": f"TOOL RESULT {name}: {message['content']}"})
        else:
            converted.append(message)
    return converted


def _parse_arguments(raw: Any) -> tuple[dict | None, str, str | None]:
    if isinstance(raw, dict):
        return raw, json.dumps(raw, ensure_ascii=False), None
    try:
        value = json.loads(raw) if raw else {}
    except (TypeError, ValueError) as exc:
        return None, str(raw), f"arguments are not valid JSON: {exc}"
    if not isinstance(value, dict):
        return None, str(raw), "arguments must be a JSON object"
    return value, raw, None


def _native_message(message: dict) -> tuple[str | None, list[ToolCall], dict]:
    calls = []
    for raw in message.get("tool_calls") or []:
        arguments, text, error = _parse_arguments(raw["function"].get("arguments"))
        calls.append(ToolCall(raw["id"], raw["function"]["name"], arguments, text, error))
    assistant = {"role": "assistant", "content": message.get("content")}
    if message.get("tool_calls"):
        assistant["tool_calls"] = [
            {"id": c["id"], "type": "function",
             "function": {"name": c["function"]["name"], "arguments": c["function"].get("arguments") or "{}"}}
            for c in message["tool_calls"]
        ]
    return message.get("content"), calls, assistant


def _json_mode_message(message: dict) -> tuple[str | None, list[ToolCall], dict]:
    content = message.get("content") or ""
    try:
        data = json.loads(content)
    except ValueError:
        data = None
    if not isinstance(data, dict) or not data.get("tool_calls"):
        reply = data.get("reply") if isinstance(data, dict) and "reply" in data else content
        return reply, [], {"role": "assistant", "content": reply}
    calls, wire = [], []
    for index, raw in enumerate(data["tool_calls"], start=1):
        raw = raw if isinstance(raw, dict) else {}
        arguments, text, error = _parse_arguments(raw.get("arguments", {}))
        call_id = f"call_{index}"
        calls.append(ToolCall(call_id, str(raw.get("name", "")), arguments, text, error))
        wire.append({"id": call_id, "type": "function", "function": {"name": str(raw.get("name", "")), "arguments": text}})
    return None, calls, {"role": "assistant", "content": None, "tool_calls": wire}


# ---------- العميل ----------

def _error_code(response: httpx.Response) -> str | None:
    try:
        return (response.json().get("error") or {}).get("code")
    except ValueError:
        return None


def _empty_details(choice: dict) -> dict:
    """ما قد يفسّر رداً فارغاً. يُظهر `unexpected_fields` نصاً أُرسل في موضع لا ينظر فيه العميل."""
    message = choice["message"]
    return {"finish_reason": choice.get("finish_reason"), "content_length": len(message.get("content") or ""),
            "reasoning_length": len(message.get("reasoning") or ""),
            "unexpected_fields": sorted(set(message) - _KNOWN_MESSAGE_FIELDS)}


def _rate_limit_text(response: httpx.Response) -> str:
    """الخطأ وكل ترويسات الاستجابة، حتى يمكن قراءة سبب 429 لاحقاً."""
    headers = {k: v for k, v in response.headers.items() if k.lower() not in _PRIVATE_HEADERS}
    return f"{_error_text(response)} | headers: {json.dumps(headers, ensure_ascii=False)}"


def _error_text(response: httpx.Response) -> str:
    try:
        error = response.json().get("error") or {}
        return f"{error.get('code') or response.status_code}: {error.get('message', '')}"[:500]
    except ValueError:
        return response.text[:500]


class GroqClient:
    """عميل HTTP الوحيد لمحادثات Groq (متوافق مع واجهة OpenAI)، مع محدِّد معدل لكل نموذج.

    القيمة "native" في `tool_mode` ترسل المخططات في `tools`، والقيمة "json" تضعها في الـ system prompt وتقرأ جواباً
    بصيغة JSON. تستبدل الاختبارات `clock` و`sleep` و`jitter` و`transport`، فلا ينتظر أي اختبار ولا يصل إلى الشبكة.
    نمط أدوات غير معروف يرمي ValueError.
    """
    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = GROQ_URL,
        timeout: float = 30.0,
        max_retries: int = 3,
        max_retry_wait: float = MAX_RETRY_WAIT,
        reasoning_effort: str | None = "low",
        max_tokens: int = 800,
        tool_mode: str = "native",
        tokens_per_minute: int = 8000,
        transport: httpx.BaseTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        jitter: Callable[[], float] = random.random,
    ) -> None:
        if tool_mode not in ("native", "json"):
            raise ValueError(f"unknown tool mode {tool_mode!r}")
        self.max_retries = max_retries
        self.max_retry_wait = max_retry_wait
        self.reasoning_effort = reasoning_effort
        self.max_tokens = max_tokens
        self.tool_mode = tool_mode
        self.tokens_per_minute = tokens_per_minute
        self._clock = clock
        self._sleep = sleep
        self._jitter = jitter
        self._http = httpx.Client(base_url=base_url, timeout=timeout, transport=transport,
                                  headers={"Authorization": f"Bearer {api_key}"})
        self._limiters_lock = threading.Lock()
        self.limiters: dict[str, RateLimiter] = {}
        self.last_rate_limits: dict[str, dict[str, str]] = {}

    @classmethod
    def from_settings(cls, settings: Any, **overrides: Any) -> "GroqClient":
        """عميل بخيارات النموذج من الإعدادات (§6.3)، ويرمي LLMRequestError إذا لم يُضبط GROQ_API_KEY."""
        if not settings.groq_key_present:
            raise LLMRequestError("GROQ_API_KEY is not set")
        options = {"timeout": settings.llm_timeout, "reasoning_effort": settings.reasoning_effort,
                   "max_tokens": settings.llm_max_tokens, "tool_mode": settings.tool_mode, **overrides}
        return cls(settings.groq_api_key.get_secret_value(), **options)

    def limiter(self, model: str) -> RateLimiter:
        """محدِّد المعدل للنموذج `model`، ويُنشأ عند أول استعمال."""
        with self._limiters_lock:
            if model not in self.limiters:
                self.limiters[model] = RateLimiter(self.tokens_per_minute, clock=self._clock, sleep=self._sleep)
            return self.limiters[model]

    def _payload(self, model: str, messages: list[dict], tools: list[dict], temperature: float,
                 reasoning_effort: str | None) -> dict:
        payload: dict[str, Any] = {"model": model, "temperature": temperature, "max_tokens": self.max_tokens}
        if reasoning_effort:
            payload["reasoning_effort"] = reasoning_effort
        if self.tool_mode == "json":
            payload["messages"] = _to_json_mode(messages, tools) if tools else messages
            payload["response_format"] = {"type": "json_object"}
        else:
            payload["messages"] = messages
            if tools:
                payload["tools"] = tools
                payload["tool_choice"] = "auto"
        return payload

    def _backoff(self, attempt: int) -> float:
        return 2 ** (attempt - 1) + self._jitter()

    def chat(
        self,
        model: str,
        messages: list[dict],
        tools: list[dict] | None = None,
        *,
        on_attempt: Callable[[Attempt], None] | None = None,
        temperature: float = 0.0,
        reasoning_effort: str | None = _UNSET,
    ) -> LLMResponse:
        """طلب محادثة واحد، بعدد محاولات يصل إلى `max_retries` + 1.

        تنتظر كل محاولة المحدِّد أولاً ثم ترسل. ثم حسب الاستجابة:
        - 200 برد كامل: يُعاد الرد.
        - رد مقطوع عند `max_tokens`: يُرمى LLMTruncatedError.
        - انتهاء مهلة أو خطأ اتصال أو 5xx أو 429: محاولة جديدة بعد الانتظار المتضاعف (1 ثم 2 ثم 4 ثوانٍ مع زيادة
          عشوائية)، أو بعد retry-after في حالة 429.
        - أي 4xx آخر: يُرمى فوراً (وLLMToolValidationError عند tool_use_failed من Groq).

        كل محاولة، فاشلة أو ناجحة، يُبلَّغ عنها إلى `on_attempt`. القيمة الافتراضية لـ `reasoning_effort` هي قيمة
        العميل، ومرّر None لحذفها من الطلب. ترمي LLMError بعد آخر محاولة، ولا تعيد None أبداً.
        """
        effort = self.reasoning_effort if reasoning_effort is _UNSET else reasoning_effort
        payload = self._payload(model, messages, tools or [], temperature, effort)
        limiter = self.limiter(model)
        raw_prompt = estimate_prompt_tokens(payload["messages"], payload.get("tools"))
        estimate = limiter.calibrate(raw_prompt) + self.max_tokens

        for attempt in range(1, self.max_retries + 2):
            reservation = limiter.acquire(estimate)
            waited_ms = int(reservation[2] * 1000)
            started = self._clock()
            response: httpx.Response | None = None
            wait: float | None = None
            usage: Usage | None = None
            try:
                response = self._http.post("/chat/completions", json=payload)
            except httpx.TimeoutException as exc:
                error: LLMError = LLMTimeoutError(f"timeout: {exc}")
            except httpx.HTTPError as exc:
                error = LLMServerError(f"connection error: {exc}")
            else:
                limiter.update(response.headers)
                self.last_rate_limits[model] = {k: v for k, v in response.headers.items()
                                                if k.startswith("x-ratelimit") or k == "retry-after"}
                if response.status_code == 200:
                    try:
                        result = self._read(model, response, attempt, int((self._clock() - started) * 1000))
                    except (ValueError, KeyError, TypeError, IndexError) as exc:
                        error = LLMResponseError(f"unreadable response: {exc}", 200)
                    else:
                        usage = result.usage
                        limiter.settle(reservation, usage.total_tokens)
                        limiter.observe(raw_prompt, usage.prompt_tokens)
                        if result.finish_reason != "length":
                            if on_attempt:
                                details = result.empty_details
                                on_attempt(Attempt(model, attempt, "empty" if details else "ok", 200, result.latency_ms,
                                                   usage, json.dumps(details) if details else None, waited_ms=waited_ms))
                            return result
                        error = LLMTruncatedError(f"the reply was cut at max_tokens={self.max_tokens}", 200)
                        error.usage = usage
                elif response.status_code == 429:
                    wait = parse_duration(response.headers.get("retry-after"))
                    error = LLMRateLimitError(_rate_limit_text(response), 429, wait)
                elif response.status_code >= 500:
                    error = LLMServerError(_error_text(response), response.status_code)
                elif _error_code(response) == "tool_use_failed":
                    error = LLMToolValidationError(_error_text(response), response.status_code)
                else:
                    error = LLMRequestError(_error_text(response), response.status_code)

            latency_ms = int((self._clock() - started) * 1000)
            # عندما لا يُبلَّغ عن استهلاك: غياب الاستجابة أو 429 لا يكلّف شيئاً. أما طلب أجاب عنه الخادم فربما استهلك
            # رموزاً، فيبقى تقديره كله محجوزاً حتى نظل تحت حد الدقيقة.
            if usage is None:
                limiter.settle(reservation, 0 if response is None or response.status_code == 429 else estimate)
            if on_attempt:
                on_attempt(Attempt(model, attempt, error.kind, error.http_status, latency_ms, usage, str(error),
                                   waited_ms=waited_ms, retry_after=wait))
            # هنا يُتخذ قرار الإعادة: الخطأ الدائم أو آخر محاولة يُرمى، وكذلك retry-after الطويلة لأنها الحصة اليومية.
            if not error.retryable or attempt > self.max_retries:
                raise error
            if wait is not None and wait > self.max_retry_wait:
                raise error
            self._sleep(wait if wait is not None else self._backoff(attempt))
        raise AssertionError("unreachable")

    def _read(self, model: str, response: httpx.Response, attempts: int, latency_ms: int) -> LLMResponse:
        body = response.json()
        choice = body["choices"][0]
        reader = _json_mode_message if self.tool_mode == "json" else _native_message
        content, calls, assistant = reader(choice["message"])
        empty = None if calls or (content or "").strip() else _empty_details(choice)
        return LLMResponse(model, content, calls, Usage.from_api(body.get("usage")), latency_ms, attempts, assistant,
                           choice.get("finish_reason"), empty)

    def close(self) -> None:
        """تغلق مجمّع اتصالات HTTP."""
        self._http.close()
