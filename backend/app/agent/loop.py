"""حلقة ReAct (§6.1 و§6.2): كود Python عادي مع استدعاء الأدوات الأصلي في النموذج (native function calling)، ويمكن
تتبعها خطوة بخطوة.

الفكرة: في مشروع التخرج 1 كان المسار ثابتاً، تحليل ثم رد. هنا يقرر النموذج في كل خطوة: إما أن يستدعي أداة ويقرأ
نتيجتها، وإما أن يرد على المستخدم. كُتبت الحلقة يدوياً بلا إطار عمل جاهز حتى يبقى كل قرار فيها واضحاً ومسجلاً
وقابلاً للاختبار.

رحلة الرسالة داخل الدور الواحد:
- جواب التأكيد: «اي» أو «لا» عن عملية معلّقة لا تصل إلى النموذج أصلاً (§6.5، وagent/confirm.py).
- السياق: ذاكرة المحادثة من agent/memory.py (§6.8)، والتصحيحات السابقة المشابهة في العائلة من
  services/corrections.py حين تكون هذه الذاكرة مفعّلة (§6.7).
- الحلقة: max_steps خطوات للنموذج على الأكثر (6). تُنفَّذ استدعاءات الخطوة الواحدة بالترتيب، والاستدعاء غير الصحيح
  لا يُنفَّذ بل يعود خطؤه إلى النموذج. وينتهي الدور عند ask_clarification أو confirmation_required.
- فحص الرد: الرد الفارغ يُعاد طلبه مرة واحدة. والسنة الخاطئة تُصحَّح بالكود قبل فحص الأرقام (§6.9).

كل شيء مسجَّل: كل محاولة مع النموذج في llm_calls، وكل استدعاء أداة في tool_log، ورسالة المستخدم والرد في messages.
من هذه الجداول تُعرض خطوات الوكيل في الواجهة ويُحسب التقييم.
"""
import json
import re
import time
from dataclasses import dataclass, field, replace
from typing import Any

from sqlalchemy.orm import Session

from app.agent.confirm import ConfirmationResult, answer_pending, preview_text, record_answer, waiting_for_an_answer
from app.agent.context import ToolContext
from app.agent.grounding import correct_years, ungrounded_numbers
from app.agent.memory import known_expense_ids, linked_source_text, memory_for_model, recent_messages
from app.agent.prompts import build_system_prompt
from app.db.models import Family, LlmCall, Message, ToolLog
from app.llm.client import Attempt, LLMError, LLMToolValidationError, LLMTruncatedError, Usage
from app.services.corrections import similar_corrections
from app.tools.dispatch import ToolDeps, dispatch
from app.tools.schemas import TOOL_SCHEMAS

REPLY_STEP_LIMIT = "عذراً، ما قدرت كمّل هالطلب. فيك تكتبه بشكل أبسط؟"
REPLY_LLM_ERROR = "عذراً، في مشكلة بالاتصال هلق. جرّب كمان شوي."
REPLY_EMPTY = "عذراً، ما فهمت عليك. فيك توضّح أكتر؟"
REPLY_TRUNCATED = "عذراً، الرد طلع طويل وانقطع. فيك تطلبه بشكل أقصر؟"
REPLY_TOOL_REJECTED = "عذراً، ما قدرت نفّذ طلبك بالشكل الصحيح. فيك تكتبه بطريقة أوضح؟"
MAX_TOOL_CORRECTIONS = 2  # رفض من جهة المزوّد (tool_use_failed) يحق للنموذج أن يصلحه في الدور الواحد
_REJECTED_TOOL = re.compile(r"for tool (\w+)")
_REJECTION_PREFIX = re.compile(r"^(?:tool_use_failed:\s*)?(?:tool call validation failed:\s*)+", re.IGNORECASE)
SUMMARY_MAX_IDS = 5
EMPTY_REPLY_REQUEST = "Your last message was empty. Reply to the user or call a tool."
REPAIR_REQUEST = ("Your reply has numbers that are not in the tool results: {numbers}. Rewrite it using only numbers "
                  "from the tool results, or call a tool to get them. If a number is not available, leave it out.")


@dataclass(frozen=True)
class TurnOptions:
    """كيف يستعمل الدور الواحد الذاكرة: ذاكرة المحادثة (كم رسالة، وكم عمرها، وكم رمزاً)، وإصلاح الأرقام الوحيد، وذاكرة
    التصحيحات مع حد المسافة. الكائن مجمَّد (frozen) حتى لا يغيّره دور أثناء عمله.
    """
    memory_messages: int = 10
    memory_hours: int = 24
    memory_max_tokens: int = 600
    grounding_repair: bool = True
    # مُطفأة ما لم تُطلب: يجب ألا يصل TurnOptions يُبنى في اختبار أو سكربت إلى ChromaDB من غير قصد. أما الـ API والـ
    # CLI فيأخذان الإعداد (مفعّل افتراضياً) عبر from_settings.
    corrections_enabled: bool = False
    corrections_max_distance: float = 0.54

    @classmethod
    def from_settings(cls, settings: Any) -> "TurnOptions":
        """خيارات التطبيق من الإعدادات (MEMORY_* وGROUNDING_REPAIR وCORRECTIONS_*)."""
        return cls(settings.memory_messages, settings.memory_hours, settings.memory_max_tokens,
                   settings.grounding_repair, settings.corrections_enabled, settings.corrections_max_distance)


def _rejection(error: LLMToolValidationError) -> tuple[str, str]:
    """تعيد (اسم الأداة أو 'unknown'، وسبباً قصيراً) من رسالة Groq عند tool_use_failed."""
    text = str(error)
    match = _REJECTED_TOOL.search(text)
    return (match.group(1) if match else "unknown"), _REJECTION_PREFIX.sub("", text).strip()[:300]


@dataclass
class StepRecord:
    """استدعاء أداة واحد في الدور: خطوة النموذج التي جاء منها، والأداة، ووسائطها، ورمز النتيجة (status)، وزمنها،
    والنتيجة كاملة. تعيد as_dict ما يرسله POST /chat في steps، بلا النتيجة.
    """
    step: int
    tool: str
    arguments: Any
    status: str
    latency_ms: int
    result: dict

    def as_dict(self) -> dict:
        """الخطوة كما يعرضها الـ API: الخطوة والأداة والوسائط والحالة والزمن."""
        return {"step": self.step, "tool": self.tool, "arguments": self.arguments, "status": self.status,
                "latency_ms": self.latency_ms}


@dataclass
class TurnResult:
    """كل ما أنتجه الدور: الرد وكيف انتهى الدور (ended_by)، وخطوات الأدوات، وعملية معلّقة أو تنبيهات ميزانية، والرموز
    (tokens) وكل استدعاء للنموذج، وما فعلته الفحوص (أرقام بلا سند، والإصلاح، والسنوات المصححة، والتصحيحات
    المستعملة). يقرأ هذا الكائنَ كل من الـ API والـ CLI وبرامج التقييم.
    """
    reply: str
    ended_by: str  # إحدى قيم MESSAGE_OUTCOMES في db/models.py
    steps: list[StepRecord] = field(default_factory=list)
    pending_action: dict | None = None
    alerts: list[dict] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)
    llm_calls: list[dict] = field(default_factory=list)
    llm_steps: int = 0
    ungrounded: list[str] = field(default_factory=list)  # في الرد النهائي
    empty_retried: bool = False  # طُلب من النموذج الرد ثانية بعد رد فارغ (§6.2)
    repaired: bool = False  # جرت محاولة إصلاح (§6.9)
    first_reply: str | None = None  # الرد قبل الإصلاح
    first_ungrounded: list[str] = field(default_factory=list)
    year_corrected: list[dict] = field(default_factory=list)  # تواريخ صُححت بالكود (§6.9)، كل منها {"from", "to"}
    # التصحيحات السابقة المسترجعة (§6.7)، كل منها {"id", "distance"}
    corrections_used: list[dict] = field(default_factory=list)
    message_id: int | None = None
    error: str | None = None


def _ungrounded(reply: str, tool_texts: list[str], message: str) -> list[str]:
    """أرقام الرد التي لا تدعمها نتائج الأدوات ولا رسالة المستخدم، على شكل نص (§6.9)."""
    return [str(number) for number in ungrounded_numbers(reply, tool_texts, message)]


def _expense_ids(step: StepRecord) -> list[int]:
    """أرقام المصاريف (ids) التي أظهرتها خطوة ناجحة للنموذج (أضافها أو سردها أو وجدها)، للذاكرة ولفحص الأرقام
    المعروفة.
    """
    if step.status != "ok":
        return []
    data = step.result.get("data") or {}
    if step.tool == "add_expense":
        return [data["expense"]["id"]]
    if step.tool == "list_expenses":
        return [row["id"] for row in data["expenses"]]
    if step.tool == "search_expenses":
        return [row["id"] for row in data["matches"]]
    return []


def _summary(steps: list[StepRecord]) -> str:
    """ملخص يصل إلى النموذج مع الرد في الأدوار التالية (§6.8): أرقام المصاريف فيه هي ما تشير إليه «امسح التاني»."""
    parts = []
    for s in steps:
        ids = _expense_ids(s)[:SUMMARY_MAX_IDS]
        parts.append(f"{s.tool} → {', '.join(f'#{i}' for i in ids) if ids else s.status}")
    return "; ".join(parts)


def _finish_without_model(session: Session, ctx: ToolContext, message: str, done: ConfirmationResult) -> TurnResult:
    """«اي» أو «لا» في المحادثة: تكتبها الدالة نفسها التي تكتب جواب زري التأكيد والإلغاء (§6.5)."""
    message_id = record_answer(session, ctx, message, done)
    step = StepRecord(0, done.tool, done.arguments, done.status, done.latency_ms, done.result)
    return TurnResult(reply=done.reply, ended_by=done.ended_by, steps=[step], message_id=message_id)


def run_turn(
    session: Session,
    ctx: ToolContext,
    message: str,
    client: Any,
    *,
    model: str | None = None,
    embedder: Any = None,
    vector_store: Any = None,
    max_steps: int = 6,
    corrections: list[str] | None = None,
    options: TurnOptions = TurnOptions(),
) -> TurnResult:
    """تشغّل دوراً واحداً من الوكيل للرسالة message التي كتبها عضو ctx، وتعيد TurnResult.

    خطوة بخطوة:
    1. إذا كان آخر رد من الوكيل لهذا العضو يطلب تأكيداً، وكانت الرسالة «اي» أو «لا» واضحة (confirm.classify)،
       يُنفَّذ التعديل أو الحذف المعلّق أو يُلغى بلا النموذج (§6.5) وينتهي الدور هنا. أي رسالة أخرى دور عادي.
    2. تُحفظ رسالة المستخدم، ثم تُضاف إلى الـ system prompt والرسائل ذاكرةُ المحادثة (§6.8)، ومعها حتى 3 تصحيحات
       سابقة مشابهة من العائلة (§6.7) إن كانت ذاكرة التصحيحات مفعّلة.
    3. حتى max_steps خطوات للنموذج: كل خطوة ترسل الرسائل ومخططات الأدوات الـ 15. الاستدعاء الذي يرفضه Groq يعود إلى
       النموذج ليصلحه (مرتين على الأكثر)، وخطأ الاتصال أو الرد المقطوع ينهي الدور باعتذار.
    4. تُنفَّذ استدعاءات الأدوات بالترتيب عبر dispatch، وتُسجَّل كل نتيجة وتُضاف للنموذج. confirmation_required
       (تعديل أو حذف) أو ask_clarification ينهي الدور بالمعاينة أو بالسؤال.
    5. الرد بلا استدعاء أدوات ينهي الدور: الفارغ يُطلب ثانية مرة واحدة، والسنوات الخاطئة تُصحَّح بالكود، وإن كانت
       فيه أرقام لا تدعمها نتائج الأدوات يأخذ النموذج طلب إصلاح واحداً (§6.9).
    6. يُحفظ الرد مع ملخص الأدوات (فيه أرقام المصاريف التي تحتاجها الذاكرة)، ويكون كل استدعاء للنموذج ولكل أداة
       مسجلاً في llm_calls وtool_log.

    لماذا 6 خطوات؟ الدور العادي يأخذ خطوتين (أداة ثم رد)، والتعديل الذي يحتاج إلى بحث ثلاثاً. الحد يترك مجالاً
    لإصلاح خطأ، ويمنع حلقة لا تنتهي تستهلك الحصة المجانية.

    يعطي corrections أسطر الأمثلة مباشرة (للاختبارات). من دونه، ومع options.corrections_enabled، تُسترجع التصحيحات
    لهذه الرسالة ضمن نطاق السائل (§6.7). لا ترمي الدالة خطأ عند فشل النموذج أبداً: يصير الفشل رداً ومعه error.
    """
    model = model or ctx.model
    family = session.get(Family, ctx.family_id)
    # تُقرأ قبل حفظ الرسالة الجديدة، حتى لا تحوي الذاكرة إلا الأدوار السابقة.
    history = recent_messages(session, ctx, options.memory_messages, options.memory_hours)
    # الخطوة 1: «اي» أو «لا» عن عملية معلّقة تُعالَج هنا، ولا يراها النموذج أبداً (§6.5). هكذا لا يستطيع النموذج أن
    # يدّعي أن المستخدم وافق.
    if waiting_for_an_answer(session, ctx):
        done = answer_pending(session, ctx, message, embedder, vector_store)
        if done is not None:
            return _finish_without_model(session, ctx, message, done)
    # الخطوة 2: تُحفظ الرسالة أولاً، حتى يشير إليها كل استدعاء للنموذج ولكل أداة في السجلات.
    user_row = Message(family_id=ctx.family_id, member_id=ctx.member_id, role="user", content=message)
    session.add(user_row)
    session.commit()
    ctx = replace(ctx, message_id=user_row.id, model=model)

    # ذاكرة المحادثة: رسائل العضو الأخيرة ضمن سقف الرموز. ومعها تعرف الأدوات أرقام المصاريف التي ظهرت في المحادثة، وهي
    # وحدها المقبولة في التعديل والحذف (§6.5).
    memory = memory_for_model(history, options.memory_max_tokens)
    deps = ToolDeps(session, source_text=linked_source_text(history, message), embedder=embedder,
                    vector_store=vector_store, known_expense_ids=known_expense_ids(history, memory, message))

    turn = TurnResult(reply="", ended_by="", message_id=user_row.id)
    # ذاكرة التصحيحات (§6.7) هي موضع الاسترجاع (retrieval) في كل دور: أقرب تصحيحات العائلة السابقة إلى هذه الرسالة، تحت
    # حد المسافة. تدخل الـ prompt قبل أول طلب إلى النموذج، فيختار الفئة وهو يراها. أما البحث في المصاريف بالمعنى فليس
    # هنا، بل أداة يستدعيها النموذج عند الحاجة (search_expenses).
    if corrections is None and options.corrections_enabled:
        retrieved = similar_corrections(session, ctx, message, embedder, vector_store,
                                        options.corrections_max_distance)
        corrections = [r.line for r in retrieved]
        turn.corrections_used = [{"id": r.correction.id, "distance": round(r.distance, 3)} for r in retrieved]
    messages: list[dict] = [
        {"role": "system", "content": build_system_prompt(ctx.today, family.base_currency, corrections)},
        *memory,
        {"role": "user", "content": message},
    ]
    tool_texts: list[str] = []
    tool_corrections = 0

    # الخطوة 3: حلقة ReAct. كل دورة طلب واحد إلى النموذج، فإما أن يستدعي أدوات وإما أن يرد. ونتائج أدوات الدورة السابقة
    # صارت في messages، فيبني عليها قراره التالي.
    for step in range(1, max_steps + 1):
        turn.llm_steps = step

        # يستدعيها العميل بعد كل محاولة HTTP، ناجحة أو فاشلة، فتُحفظ المحاولات المعادة أيضاً لا الأخيرة وحدها.
        def record(attempt: Attempt, step: int = step) -> None:
            usage = attempt.usage or Usage()
            session.add(LlmCall(
                message_id=ctx.message_id, model=attempt.model, step=step, attempt=attempt.attempt,
                status=attempt.status, http_status=attempt.http_status, latency_ms=attempt.latency_ms,
                prompt_tokens=usage.prompt_tokens, completion_tokens=usage.completion_tokens,
                reasoning_tokens=usage.reasoning_tokens, cached_tokens=usage.cached_tokens, error=attempt.error,
            ))
            turn.llm_calls.append({"step": step, "attempt": attempt.attempt, "status": attempt.status,
                                   "http_status": attempt.http_status, "latency_ms": attempt.latency_ms,
                                   "waited_ms": attempt.waited_ms, "tokens": usage.as_dict(),
                                   "retry_after": attempt.retry_after, "error": attempt.error})

        try:
            response = client.chat(model, messages, TOOL_SCHEMAS, on_attempt=record)
        except LLMToolValidationError as exc:
            # ليس فشل اتصال: خالف استدعاء النموذج المخطط. يعود الخطأ إلى النموذج ليصلحه (§6.2).
            tool, reason = _rejection(exc)
            result = {"ok": False, "error": {"code": "invalid_args", "message": reason}}
            session.add(ToolLog(
                message_id=ctx.message_id, family_id=ctx.family_id, member_id=ctx.member_id, step=step,
                tool_name=tool[:50], arguments={"rejected_by_provider": reason}, result=result,
                status="invalid_args", model=model,
            ))
            turn.steps.append(StepRecord(step, tool, {"rejected_by_provider": reason}, "invalid_args", 0, result))
            if tool_corrections >= MAX_TOOL_CORRECTIONS:
                turn.reply, turn.ended_by, turn.error = REPLY_TOOL_REJECTED, "tool_rejected", f"{exc.kind}: {reason}"
                break
            tool_corrections += 1
            messages.append({"role": "user", "content": f"Your last tool call was rejected: {reason}. "
                                                        "Fix the arguments or omit optional ones."})
            continue
        except LLMTruncatedError as exc:
            turn.usage += exc.usage or Usage()
            turn.reply, turn.ended_by, turn.error = REPLY_TRUNCATED, "llm_error", f"{exc.kind}: {exc}"
            break
        except LLMError as exc:
            turn.reply, turn.ended_by, turn.error = REPLY_LLM_ERROR, "llm_error", f"{exc.kind}: {exc}"
            break
        finally:
            session.commit()
        turn.usage += response.usage

        # الخطوة 5: لا استدعاء لأداة يعني أن النموذج رد على المستخدم.
        if not response.tool_calls:
            text = (response.content or "").strip()
            if not text and not turn.empty_retried and step < max_steps:
                turn.empty_retried = True
                # الرسالة الفارغة نفسها تبقى خارج المحادثة: ليس فيها ما يُجاب عنه.
                messages.append({"role": "user", "content": EMPTY_REPLY_REQUEST})
                continue
            # الترتيب مهم: السنة تُصحَّح بالكود أولاً، فلا يُصرف طلب إصلاح على خطأ نعرف جوابه.
            turn.reply, corrected = correct_years(text or REPLY_EMPTY, tool_texts, message)
            if corrected:
                turn.year_corrected.extend(corrected)
                session.add(ToolLog(
                    message_id=ctx.message_id, family_id=ctx.family_id, member_id=ctx.member_id, step=step,
                    tool_name="year_corrected", arguments={"dates": corrected}, result=None, status="ok", model=model,
                ))
            flagged = _ungrounded(turn.reply, tool_texts, message)
            # الإصلاح مرة واحدة (repaired)، وفقط إن بقيت خطوة ضمن الحد. ويُحفظ الرد الأول لنعود إليه إذا فشل الإصلاح.
            if flagged and options.grounding_repair and not turn.repaired and step < max_steps:
                turn.repaired, turn.first_reply, turn.first_ungrounded = True, turn.reply, flagged
                messages.append(response.assistant_message)
                messages.append({"role": "user", "content": REPAIR_REQUEST.format(numbers=", ".join(flagged))})
                continue
            turn.ended_by = "reply"
            break

        # الخطوة 4: استدعاءات النموذج للأدوات، تُنفَّذ بالترتيب، وتعود كل نتيجة إليه رسالةً من نوع tool.
        messages.append(response.assistant_message)
        for call in response.tool_calls:
            started = time.perf_counter()
            result = dispatch(call.name, call.arguments, ctx, deps, call.error)
            latency_ms = int((time.perf_counter() - started) * 1000)
            text = result.to_json()
            stored = json.loads(text)
            arguments = call.arguments if call.arguments is not None else {"raw": call.raw_arguments}
            session.add(ToolLog(
                message_id=ctx.message_id, family_id=ctx.family_id, member_id=ctx.member_id, step=step,
                tool_name=call.name[:50], arguments=arguments, result=stored, status=result.log_status,
                latency_ms=latency_ms, model=model,
            ))
            turn.steps.append(StepRecord(step, call.name, arguments, result.code, latency_ms, stored))
            # مصروف ظهر الآن في نتيجة أداة صار معروفاً، فيجوز للنموذج أن يعدّله أو يحذفه في الخطوة التالية.
            deps.known_expense_ids.update(_expense_ids(turn.steps[-1]))
            tool_texts.append(text)
            messages.append({"role": "tool", "tool_call_id": call.id, "content": text})

            if result.ok and call.name == "add_expense":
                turn.alerts.extend(stored["data"]["alerts"])
            # التعديل والحذف يتوقفان هنا: الرد معاينة يكتبها الخادم، والتنفيذ ينتظر جواب المستخدم في الرسالة التالية.
            if result.code == "confirmation_required":
                turn.pending_action = {k: stored["error"].get(k) for k in ("confirmation_id", "action", "expense",
                                                                           "changes")}
                turn.reply, turn.ended_by = preview_text(turn.pending_action), "confirmation"
                break
            if result.ok and call.name == "ask_clarification":
                turn.reply, turn.ended_by = result.data["question"], "clarification"
                break
        session.commit()
        if turn.ended_by:
            break
    # else الخاصة بـ for: انتهت الخطوات كلها بلا break، أي بلوغ الحد من غير رد.
    else:
        turn.reply, turn.ended_by = REPLY_STEP_LIMIT, "step_limit"

    if turn.repaired and (turn.ended_by in ("step_limit", "llm_error", "tool_rejected") or turn.reply == REPLY_EMPTY):
        # عمل الدور تم، ولم يفشل إلا الإصلاح: الرد الأول أفضل من اعتذار.
        turn.reply, turn.ended_by, turn.error = turn.first_reply, "reply", None
    # الخطوة 6: الفحص الأخير للأرقام (§6.9)، ويُسجَّل حتى يحصيه التقييم.
    if turn.ended_by == "reply":
        turn.ungrounded = _ungrounded(turn.reply, tool_texts, message)
        if turn.repaired:
            session.add(ToolLog(
                message_id=ctx.message_id, family_id=ctx.family_id, member_id=ctx.member_id, step=turn.llm_steps,
                tool_name="grounding_repair", result=None, status="ungrounded" if turn.ungrounded else "ok", model=model,
                arguments={"first_reply": turn.first_reply, "first_ungrounded": turn.first_ungrounded,
                           "ungrounded_after": turn.ungrounded},
            ))
        if turn.ungrounded:
            session.add(ToolLog(
                message_id=ctx.message_id, family_id=ctx.family_id, member_id=ctx.member_id, step=turn.llm_steps,
                tool_name="grounding", arguments={"numbers": turn.ungrounded}, result=None, status="ungrounded",
                model=model,
            ))
    # يحمل ملخص الأدوات أرقام المصاريف، حتى تستطيع «امسح التاني» لاحقاً أن تشير إلى واحد منها (§6.8).
    session.add(Message(family_id=ctx.family_id, member_id=ctx.member_id, role="assistant", content=turn.reply,
                        tool_summary=_summary(turn.steps) or None, ended_by=turn.ended_by))
    session.commit()
    return turn
