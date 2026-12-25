"""The ReAct loop (§6.1, §6.2): plain Python with native function calling, traceable step by step.

One turn = at most `max_steps` LLM steps. Tool calls of one step run in order; invalid ones are not
executed and their error goes back to the model; `ask_clarification` and `confirmation_required` end the
turn. An empty reply is retried once. A year the model got wrong is corrected in code before the numbers are checked
(§6.9). Every LLM attempt goes to `llm_calls`, every tool call to `tool_log`, and the user message and the reply to
`messages`. Earlier turns reach the model through `agent/memory.py` (§6.8), and similar past corrections of the
family through `services/corrections.py` when the memory is on (§6.7). A yes or no to a pending action never reaches
the model at all (§6.5, `agent/confirm.py`).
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
MAX_TOOL_CORRECTIONS = 2  # provider-side rejections (tool_use_failed) the model may fix in one turn
_REJECTED_TOOL = re.compile(r"for tool (\w+)")
_REJECTION_PREFIX = re.compile(r"^(?:tool_use_failed:\s*)?(?:tool call validation failed:\s*)+", re.IGNORECASE)
SUMMARY_MAX_IDS = 5
EMPTY_REPLY_REQUEST = "Your last message was empty. Reply to the user or call a tool."
REPAIR_REQUEST = ("Your reply has numbers that are not in the tool results: {numbers}. Rewrite it using only numbers "
                  "from the tool results, or call a tool to get them. If a number is not available, leave it out.")


@dataclass(frozen=True)
class TurnOptions:
    """How one turn uses memory: the conversation memory (how many messages, how old, how many tokens), the one
    grounding repair, and the correction memory with its distance threshold. Frozen, so that a turn cannot change
    them."""
    memory_messages: int = 10
    memory_hours: int = 24
    memory_max_tokens: int = 600
    grounding_repair: bool = True
    # Off unless asked for: a TurnOptions built in a test or script must not reach ChromaDB by surprise. The API and
    # the CLI take the setting (on by default) through from_settings.
    corrections_enabled: bool = False
    corrections_max_distance: float = 0.54

    @classmethod
    def from_settings(cls, settings: Any) -> "TurnOptions":
        """The options of the application, from the settings (MEMORY_*, GROUNDING_REPAIR, CORRECTIONS_*)."""
        return cls(settings.memory_messages, settings.memory_hours, settings.memory_max_tokens,
                   settings.grounding_repair, settings.corrections_enabled, settings.corrections_max_distance)


def _rejection(error: LLMToolValidationError) -> tuple[str, str]:
    """(tool name or 'unknown', short reason) from Groq's tool_use_failed message."""
    text = str(error)
    match = _REJECTED_TOOL.search(text)
    return (match.group(1) if match else "unknown"), _REJECTION_PREFIX.sub("", text).strip()[:300]


@dataclass
class StepRecord:
    """One tool call of a turn: the LLM step it came from, the tool, its arguments, the result's code (`status`), its
    time and the full result. `as_dict` is what POST /chat returns in `steps`, without the result."""
    step: int
    tool: str
    arguments: Any
    status: str
    latency_ms: int
    result: dict

    def as_dict(self) -> dict:
        """The step as the API shows it: step, tool, arguments, status and latency."""
        return {"step": self.step, "tool": self.tool, "arguments": self.arguments, "status": self.status,
                "latency_ms": self.latency_ms}


@dataclass
class TurnResult:
    """Everything a turn produced: the reply and how the turn ended (`ended_by`), the tool steps, a pending action or
    budget alerts, tokens and every model call, and what the checks did (ungrounded numbers, the repair, years
    corrected, corrections used). The API, the CLI and the evaluation runners all read this."""
    reply: str
    ended_by: str  # one of MESSAGE_OUTCOMES in db/models.py
    steps: list[StepRecord] = field(default_factory=list)
    pending_action: dict | None = None
    alerts: list[dict] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)
    llm_calls: list[dict] = field(default_factory=list)
    llm_steps: int = 0
    ungrounded: list[str] = field(default_factory=list)  # in the final reply
    empty_retried: bool = False  # the model was asked again after an empty reply (§6.2)
    repaired: bool = False  # a repair was attempted (§6.9)
    first_reply: str | None = None  # the reply before the repair
    first_ungrounded: list[str] = field(default_factory=list)
    year_corrected: list[dict] = field(default_factory=list)  # dates fixed in code (§6.9), each {"from", "to"}
    corrections_used: list[dict] = field(default_factory=list)  # retrieved past corrections (§6.7), {"id", "distance"}
    message_id: int | None = None
    error: str | None = None


def _ungrounded(reply: str, tool_texts: list[str], message: str) -> list[str]:
    """The numbers of the reply that neither the tool results nor the user's message support, as text (§6.9)."""
    return [str(number) for number in ungrounded_numbers(reply, tool_texts, message)]


def _expense_ids(step: StepRecord) -> list[int]:
    """The expense ids a successful step showed the model (added, listed or found), for the memory and the id check."""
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
    """Goes to the model with the reply (§6.8): the ids are what "امسح التاني" refers to."""
    parts = []
    for s in steps:
        ids = _expense_ids(s)[:SUMMARY_MAX_IDS]
        parts.append(f"{s.tool} → {', '.join(f'#{i}' for i in ids) if ids else s.status}")
    return "; ".join(parts)


def _finish_without_model(session: Session, ctx: ToolContext, message: str, done: ConfirmationResult) -> TurnResult:
    """A yes or no in chat: written by the same function as the confirm and cancel buttons (§6.5)."""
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
    """Runs one turn of the agent for `message`, written by the member of `ctx`, and returns its TurnResult.

    Step by step:
    1. If the agent's last reply to this member asked for a confirmation and the message is a clear yes or no
       (`confirm.classify`), the pending edit or deletion is run or cancelled without the model (§6.5), and the turn
       ends there; anything else is an ordinary turn.
    2. The user message is stored; the conversation memory (§6.8) and, when on, up to 3 similar past corrections of the
       family (§6.7) are added to the system prompt and the messages.
    3. Up to `max_steps` LLM steps: each sends the messages and the 15 tool schemas. A call Groq rejects goes back to
       the model to fix (twice at most); a connection or truncation error ends the turn with an apology.
    4. Tool calls run in order through `dispatch`; each result is logged and appended for the model. A
       `confirmation_required` (an edit or deletion) or `ask_clarification` ends the turn with the preview or question.
    5. A reply without tool calls ends the turn: an empty one is asked again once; wrong years are corrected in code; if
       it has numbers the tool results do not support, the model gets one repair request (§6.9).
    6. The reply is stored with a summary of the tools (the ids the memory needs), and every model call and tool call is
       in llm_calls and tool_log.

    `corrections` gives the example lines directly (tests); otherwise, with `options.corrections_enabled`, they are
    retrieved for this message within the caller's scope (§6.7). Never raises for a model failure: it becomes the reply
    and `error`.
    """
    model = model or ctx.model
    family = session.get(Family, ctx.family_id)
    # Read before the new message is stored, so that the memory holds only earlier turns.
    history = recent_messages(session, ctx, options.memory_messages, options.memory_hours)
    # Step 1: a yes or no to a pending action is handled here, and the model never sees it (§6.5).
    if waiting_for_an_answer(session, ctx):
        done = answer_pending(session, ctx, message, embedder, vector_store)
        if done is not None:
            return _finish_without_model(session, ctx, message, done)
    # Step 2: the message is stored first, so that every model call and tool call can point at it.
    user_row = Message(family_id=ctx.family_id, member_id=ctx.member_id, role="user", content=message)
    session.add(user_row)
    session.commit()
    ctx = replace(ctx, message_id=user_row.id, model=model)

    memory = memory_for_model(history, options.memory_max_tokens)
    deps = ToolDeps(session, source_text=linked_source_text(history, message), embedder=embedder,
                    vector_store=vector_store, known_expense_ids=known_expense_ids(history, memory, message))

    turn = TurnResult(reply="", ended_by="", message_id=user_row.id)
    # The correction memory (§6.7): the nearest past corrections of the family, under the threshold.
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

    # Step 3: the ReAct loop. Each pass is one request to the model; it either calls tools or replies.
    for step in range(1, max_steps + 1):
        turn.llm_steps = step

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
            # Not a connection failure: the model's call broke the schema. It goes back to the model (§6.2).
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

        # Step 5: no tool call means the model replied to the user.
        if not response.tool_calls:
            text = (response.content or "").strip()
            if not text and not turn.empty_retried and step < max_steps:
                turn.empty_retried = True
                # The empty message itself stays out of the conversation: there is nothing in it to answer.
                messages.append({"role": "user", "content": EMPTY_REPLY_REQUEST})
                continue
            turn.reply, corrected = correct_years(text or REPLY_EMPTY, tool_texts, message)
            if corrected:
                turn.year_corrected.extend(corrected)
                session.add(ToolLog(
                    message_id=ctx.message_id, family_id=ctx.family_id, member_id=ctx.member_id, step=step,
                    tool_name="year_corrected", arguments={"dates": corrected}, result=None, status="ok", model=model,
                ))
            flagged = _ungrounded(turn.reply, tool_texts, message)
            if flagged and options.grounding_repair and not turn.repaired and step < max_steps:
                turn.repaired, turn.first_reply, turn.first_ungrounded = True, turn.reply, flagged
                messages.append(response.assistant_message)
                messages.append({"role": "user", "content": REPAIR_REQUEST.format(numbers=", ".join(flagged))})
                continue
            turn.ended_by = "reply"
            break

        # Step 4: the model's tool calls, run in order; each result goes back to it as a `tool` message.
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
            deps.known_expense_ids.update(_expense_ids(turn.steps[-1]))
            tool_texts.append(text)
            messages.append({"role": "tool", "tool_call_id": call.id, "content": text})

            if result.ok and call.name == "add_expense":
                turn.alerts.extend(stored["data"]["alerts"])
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
    else:
        turn.reply, turn.ended_by = REPLY_STEP_LIMIT, "step_limit"

    if turn.repaired and (turn.ended_by in ("step_limit", "llm_error", "tool_rejected") or turn.reply == REPLY_EMPTY):
        # The turn's work is done and only the repair failed: the first reply is better than an apology.
        turn.reply, turn.ended_by, turn.error = turn.first_reply, "reply", None
    # Step 6: the final check of the numbers (§6.9), logged so that the evaluation can count them.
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
    # The tool summary carries the expense ids, so that a later "امسح التاني" can name one (§6.8).
    session.add(Message(family_id=ctx.family_id, member_id=ctx.member_id, role="assistant", content=turn.reply,
                        tool_summary=_summary(turn.steps) or None, ended_by=turn.ended_by))
    session.commit()
    return turn
