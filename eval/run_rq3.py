"""The RQ3 runner (§9.4, step 9c decision E): the correction memory off against on, on hidden family habits. Spends
free-tier Groq quota.

السطران الأولان بالإنكليزية لأن الأول وصف الأمر في --help (يُقرأ من __doc__).

ماذا يقيس RQ3؟ هل يقلّل تذكّر تصحيحات العائلة أخطاء التصنيف في عاداتها، وبلا ضرر على الرسائل الأخرى؟ يقارن ذاكرة
التصحيحات مطفأة (off) ومفعّلة (on) على عادات مخفية للعائلة. يستهلك من حصة Groq المجانية.

    backend\\.venv\\Scripts\\python -m eval.run_rq3 [--seeds 42] [--model main] [--max-distance 0.54]
    backend\\.venv\\Scripts\\python -m eval.run_rq3 --resume <run_id>
    backend\\.venv\\Scripts\\python -m eval.run_rq3 --limit 6        (تجربة صغيرة: أول 6 خطوات من كل ترتيب)

العائلة هي عائلة RQ1 (القرار D في الخطوة 8c: أبو سامر يكتب كل الرسائل، والعملة الأساسية SYP_OLD، وسعر الدولار
الثابت للاختبار، والتاريخ ثابت على 2026-12-12). تُخلط عناصر الاختبار في data/eval/correction_sequences.jsonl بكل
بذرة، ويعمل الترتيب نفسه مع الذاكرة ومن دونها. يتناوب الشرطان خطوة خطوة، ولكل منهما عائلته، فلا يصل شيء من أحدهما
إلى الآخر.

الخطوة الواحدة = طلب واحد بالـ system prompt ومخططات الأدوات، كما في الجزء 1 من RQ1 (ومعه التصحيحات المسترجعة إذا
كانت الذاكرة مفعّلة)، ولا تُنفَّذ الاستدعاءات أبداً. تُقارن الفئة بفئة العائلة. فإذا اختلفت، أو لم يكن هناك
add_expense واحد، صحّحها المستخدم المحاكى: يُسجَّل التصحيح عبر `services.corrections.record_correction`، وهي الدالة
التي يستعملها التطبيق. الاستدعاء المصحَّح هو استدعاء النموذج بفئة العائلة، أو استدعاء مبني من وسوم العنصر إذا لم
يكن هناك add_expense. لا تُصحَّح إلا الفئة، وتُعدّ أخطاء المبلغ والتاريخ منفصلة. فشل الـ API خطأ ولا يصحّح شيئاً
(لا يوجد استدعاء ليُصحَّح).

الوكيل تحت الاختبار هو العلامة eval-agent-v2 (RQ3_AGENT)، وأي تغيير تحت backend/app بعدها يُكتب تحذيراً في
config.json كما في RQ1.

تُحفظ العناصر سطراً سطراً في results/rq3_<timestamp>/items.jsonl. يتوقف التشغيل بنظافة عند الحصة اليومية، ويعيد
--resume بناء التصحيحات من items.jsonl (بتضمين جديد وبلا أي استدعاء للنموذج) ثم يتابع.
"""
import argparse
import json
import random
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from eval import RESULTS
from eval.build_rq3 import NEUTRAL, SEQUENCES
from eval.datasets import CURRENCY_LABELS, MEMBER_NAMES, read_jsonl, resolve_date, sha256
from eval.expectations import Context, compare_args
from eval.run_rq1 import (BASE_CURRENCY, DAILY_QUOTA_EXIT, EFFORT, INCOME, TODAY, USD_RATE, DailyQuota, _daily,
                          agent_check, git_commit, read_items)

import chromadb  # noqa: E402

# وكيل RQ3 (الإصدار 2.6، بـ 15 أداة والحد المضبوط). أما RQ1 وRQ2 فيبقيان على eval-agent-v1 (9a708b3).
RQ3_AGENT = "eval-agent-v2"

from app.agent.context import ToolContext  # noqa: E402
from app.agent.prompts import build_system_prompt  # noqa: E402
from app.db.models import Family, Member  # noqa: E402
from app.db.seed import seed_categories  # noqa: E402
from app.db.session import init_db, make_engine, make_session_factory  # noqa: E402
from app.llm.client import GroqClient, LLMError, LLMToolValidationError  # noqa: E402
from app.rag.embeddings import OllamaEmbedder  # noqa: E402
from app.rag.vector_store import ChromaVectorStore  # noqa: E402
from app.services.corrections import record_correction, similar_corrections  # noqa: E402
from app.settings import get_settings  # noqa: E402
from app.tools.schemas import TOOL_SCHEMAS  # noqa: E402
from scripts.run_scenarios import CachedEmbedder  # noqa: E402

CONDITIONS = ("off", "on")
DEFAULT_SEED = 42


def step_order(items: list[dict[str, Any]], seed: int) -> list[dict[str, Any]]:
    """خطوات الاختبار بترتيب البذرة `seed`، وهو نفسه للشرطين."""
    steps = sorted((item for item in items if item["split"] == "test"), key=lambda item: item["id"])
    random.Random(seed).shuffle(steps)
    return steps


class State:
    """قاعدة بيانات واحدة ومخزن متجهات واحد لمقطع من التشغيل، وعائلة لكل (seed, condition)، فلا يرى أي تسلسل تصحيحات
    غيره بفضل نطاق العائلة (§5).
    """

    def __init__(self, session: Any, store: Any, embedder: Any, seeds: list[int]) -> None:
        self.session, self.store, self.embedder = session, store, embedder
        self.ctx: dict[tuple[int, str], ToolContext] = {}
        self.kind_of: dict[int, str] = {}  # رقم التصحيح ← عادة الرسالة التي جاء منها
        self.corrected: dict[tuple[int, str], set[str]] = {}  # العادات التي صُححت حتى الآن في كل تسلسل
        for seed in seeds:
            for condition in CONDITIONS:
                family = Family(name=f"RQ3 {seed} {condition}", monthly_income=INCOME, base_currency=BASE_CURRENCY,
                                usd_rate=USD_RATE)
                session.add(family)
                session.flush()
                manager = Member(family_id=family.id, name=MEMBER_NAMES["manager"],
                                 username=f"manager_{seed}_{condition}", password_hash="!", role="manager")
                session.add(manager)
                session.flush()
                self.ctx[(seed, condition)] = ToolContext(family.id, manager.id, "manager", TODAY)
                self.corrected[(seed, condition)] = set()
        session.commit()

    def record(self, seed: int, condition: str, kind: str, message: str, wrong: dict[str, Any],
               corrected: dict[str, Any]) -> int:
        """تسجّل تصحيحاً محاكى واحداً للتسلسل (seed, condition) عبر record_correction، وهي دالة التطبيق نفسها، وتتذكر
        عادته. تعيد رقم التصحيح الجديد.
        """
        ctx = self.ctx[(seed, condition)]
        row = record_correction(self.session, family_id=ctx.family_id, member_id=ctx.member_id, message=message,
                                wrong_call=wrong, corrected_call=corrected, embedder=self.embedder,
                                vector_store=self.store)
        self.kind_of[row.id] = kind
        self.corrected[(seed, condition)].add(kind)
        return row.id


def replay(state: State, done: list[dict[str, Any]]) -> None:
    """تعيد بناء تصحيحات تشغيل متوقف من عناصره، بترتيبها، وبلا أي استدعاء للنموذج."""
    for row in sorted(done, key=lambda r: (r["seed"], r["position"], CONDITIONS.index(r["condition"]))):
        if row.get("correction"):
            state.record(row["seed"], row["condition"], row["kind"], row["text"], row["correction"]["wrong_call"],
                         row["correction"]["corrected_call"])


def _labelled_call(item: dict[str, Any]) -> dict[str, Any]:
    """استدعاء مصحَّح مبني من وسوم العنصر، لخطوة لم يعطِ فيها النموذج add_expense واحداً."""
    expected = item["expected"]
    return {"category": expected["category"], "amount": expected["amount"],
            "currency": CURRENCY_LABELS[expected["currency"]] or BASE_CURRENCY,
            "date": resolve_date(expected["date"], TODAY).isoformat()}


def _model_call(arguments: dict[str, Any]) -> dict[str, Any]:
    """الحقول الحاسمة الأربعة كما أرسلها النموذج، مع القيم الافتراضية التي ستضعها الأداة."""
    return {"category": arguments.get("category"), "amount": arguments.get("amount"),
            "currency": arguments.get("currency") or BASE_CURRENCY, "date": arguments.get("date") or TODAY.isoformat()}


def run_step(item: dict[str, Any], seed: int, position: int, condition: str, first_of_kind: bool, state: State,
             client: Any, model: str, max_distance: float) -> dict[str, Any]:
    """خطوة واحدة: مع الذاكرة المفعّلة تدخل أقرب التصحيحات تحت `max_distance` إلى الـ system prompt، ثم طلب واحد
    بالمخططات الـ 15، ولا يُنفَّذ شيء. تُقارن الفئة بفئة العائلة، وتُصحَّح الخاطئة (إلا فشل الـ API) عبر
    State.record.

    تعيد سطر الخطوة: الاستدعاءات، والنتيجة، والحكم على الفئة، وهل اختيرت فئة القاعدة المشتركة، والوسائط الأخرى،
    والأمثلة المسترجعة مع عادتها ومسافتها، والتصحيح، والرموز والزمن. ترمي DailyQuota عند الحصة اليومية، قبل أن
    يُسجَّل أي شيء للخطوة.
    """
    ctx = state.ctx[(seed, condition)]
    retrieved = (similar_corrections(state.session, ctx, item["text"], state.embedder, state.store, max_distance)
                 if condition == "on" else [])
    messages = [{"role": "system", "content": build_system_prompt(TODAY, BASE_CURRENCY, [r.line for r in retrieved])},
                {"role": "user", "content": item["text"]}]
    attempts: list[Any] = []
    started = time.perf_counter()
    outcome, error, calls = "ok", None, []
    try:
        response = client.chat(model, messages, TOOL_SCHEMAS, on_attempt=attempts.append)
        calls = [{"tool": c.name, "arguments": c.arguments if c.arguments is not None else {"raw": c.raw_arguments}}
                 for c in response.tool_calls]
    except LLMToolValidationError as exc:
        outcome, error = "invalid_call", f"{exc.kind}: {str(exc)[:300]}"
    except LLMError as exc:
        if _daily(exc):
            raise DailyQuota(f"{model} at {seed}/{position}/{condition}: retry-after {exc.retry_after}") from exc
        outcome, error = "api_failure", f"{exc.kind}: {str(exc)[:300]}"
    seconds = time.perf_counter() - started

    tool_ok = outcome == "ok" and len(calls) == 1 and calls[0]["tool"] == "add_expense"
    if outcome == "ok" and not tool_ok:
        outcome = "no_call" if not calls else "wrong_tool"
    wanted = item["expected"]["category"]
    predicted = calls[0]["arguments"].get("category") if tool_ok else None
    category_ok = predicted == wanted
    eval_ctx = Context(TODAY, BASE_CURRENCY, "manager", {}, {}, {}, usd_rate=USD_RATE)
    args = compare_args({"meaning": "record", **item["expected"]}, "add_expense", calls[0]["arguments"], eval_ctx) \
        if tool_ok else {name: False for name in ("amount", "currency", "category", "date")}

    phase = None if item["kind"] == NEUTRAL else (
        "after" if item["kind"] in state.corrected[(seed, condition)] else "before")
    correction = None
    if not category_ok and outcome != "api_failure":
        if tool_ok:
            wrong = _model_call(calls[0]["arguments"])
            corrected = {**wrong, "category": wanted}
        else:
            wrong, corrected = {"tool": calls[0]["tool"] if calls else outcome}, _labelled_call(item)
        correction_id = state.record(seed, condition, item["kind"], item["text"], wrong, corrected)
        correction = {"id": correction_id, "wrong_call": wrong, "corrected_call": corrected}

    usage = [a.usage.as_dict() for a in attempts if a.usage]
    return {
        "seed": seed, "position": position, "condition": condition, "id": item["id"], "kind": item["kind"],
        "source": item["source"], "text": item["text"], "expected": item["expected"],
        "common_category": item["common_category"], "first_of_kind": first_of_kind, "phase": phase,
        "retrieved": [{"kind": state.kind_of.get(r.correction.id), "distance": round(r.distance, 4)} for r in retrieved],
        "calls": calls, "outcome": outcome, "error": error, "tool_ok": tool_ok, "predicted_category": predicted,
        "category_ok": category_ok, "common_chosen": predicted == item["common_category"] and not category_ok,
        "args": args, "correction": correction,
        "tokens": {key: sum(u[key] for u in usage) for key in ("prompt", "completion", "reasoning", "cached", "total")},
        "requests": len(attempts), "seconds": round(seconds, 2),
        "waited_s": round(sum(a.waited_ms for a in attempts) / 1000, 2),
    }


def run_sequences(items: list[dict[str, Any]], config: dict[str, Any], state: State, client: Any,
                  items_path: Path) -> int:
    """تضيف كل (seed, position, condition) ناقص، والشرطان متناوبان، وتعيد عدد ما أُضيف. يمر DailyQuota إلى المستدعي،
    ولا تُكتب الخطوة التي بلغته.
    """
    done = {(r["seed"], r["position"], r["condition"]) for r in read_items(items_path)}
    added = 0
    for seed in config["seeds"]:
        seen: set[str] = set()
        for position, item in enumerate(step_order(items, seed)[:config.get("limit") or None]):
            first = item["kind"] not in seen
            seen.add(item["kind"])
            for condition in CONDITIONS:
                if (seed, position, condition) in done:
                    continue
                row = run_step(item, seed, position, condition, first, state, client, config["model_id"],
                               config["max_distance"])
                with items_path.open("a", encoding="utf-8") as file:
                    file.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
                added += 1
                print(f"{seed}/{position} {condition} {item['id']} ({item['kind']}): {row['predicted_category']} "
                      f"{'ok' if row['category_ok'] else 'WRONG'}, {len(row['retrieved'])} ex, "
                      f"{row['tokens']['total']} tok", flush=True)
    return added


def write_summary(folder: Path, config: dict[str, Any]) -> dict[str, Any]:
    """تكتب summary.json وsummary.md للتشغيل في `folder` من ملف items.jsonl، وتعيد الملخص."""
    from eval.rq3_summary import summarise, summary_markdown
    summary = summarise(read_items(folder / "items.jsonl"), config)
    (folder / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    (folder / "summary.md").write_text(summary_markdown(config, summary), encoding="utf-8")
    return summary


def open_state(folder: Path, seeds: list[int], embedder: Any) -> tuple[State, Any]:
    """ملف SQLite جديد وChromaDB دائم جديد داخل `folder` (مجلد مؤقت)."""
    engine = make_engine(f"sqlite:///{(folder / 'rq3.db').as_posix()}")
    init_db(engine)
    session = make_session_factory(engine)()
    seed_categories(session)
    store = ChromaVectorStore("", 0, client=chromadb.PersistentClient(path=str(folder / "chroma")))
    store.ensure_collections()
    return State(session, store, embedder, seeds), engine


def main(argv: list[str] | None = None) -> int:
    """سطر الأوامر (انظر توثيق الملف في أوله). يعيد 0 إذا عملت كل الخطوات، و1 عند الرفض (بلا مفتاح، أو بلا ملف
    التسلسلات، أو تغيّر الملف منذ بدء التشغيل، أو Ollama غير جاهز)، وDAILY_QUOTA_EXIT (2) عند الحصة اليومية.
    """
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seeds", default=str(DEFAULT_SEED), help="comma-separated; one order per seed")
    parser.add_argument("--model", choices=("main", "small"), default="main")
    parser.add_argument("--max-distance", type=float, help="default: CORRECTIONS_MAX_DISTANCE")
    parser.add_argument("--limit", type=int, help="a trial: only the first N steps of each order")
    parser.add_argument("--sequences", type=Path, default=SEQUENCES)
    parser.add_argument("--resume", help="the run_id of a stopped run")
    args = parser.parse_args(argv)

    base = get_settings()
    if not base.groq_key_present:
        print("Stopped: GROQ_API_KEY is not set.", file=sys.stderr)
        return 1
    settings = base.model_copy(update={"agent_today": TODAY, "reasoning_effort": EFFORT})
    run_id = args.resume or f"rq3_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    folder = RESULTS / run_id
    if args.resume:
        config = json.loads((folder / "config.json").read_text(encoding="utf-8"))
        config.pop("stopped", None)
    else:
        if not args.sequences.exists():
            print(f"Refused: {args.sequences} does not exist yet (python -m eval.build_rq3).", file=sys.stderr)
            return 1
        folder.mkdir(parents=True)
        config = {
            "run_id": run_id, "today": TODAY.isoformat(), "reasoning_effort": EFFORT, "model": args.model,
            "model_id": settings.model_id(args.model), "seeds": [int(s) for s in args.seeds.split(",")],
            "limit": args.limit, "max_distance": args.max_distance if args.max_distance is not None
            else settings.corrections_max_distance, "k": 3,
            "sequences_path": str(args.sequences.resolve()), "sequences_sha256": sha256(args.sequences),
            "family": {"base_currency": BASE_CURRENCY, "monthly_income": str(INCOME), "usd_rate": str(USD_RATE),
                       "usd_rate_note": "a fixed test value, not a market rate (decision D of step 8c)",
                       "writer": MEMBER_NAMES["manager"]},
            "tools": len(TOOL_SCHEMAS), "segments": [],
        }
    sequences = Path(config["sequences_path"])
    if sha256(sequences) != config["sequences_sha256"]:
        print(f"Refused: {sequences} changed since the run began.", file=sys.stderr)
        return 1
    config["segments"].append({"started": datetime.now().isoformat(timespec="seconds"), "git_commit": git_commit(),
                               "agent_check": agent_check(RQ3_AGENT)})

    def save_config() -> None:
        (folder / "config.json").write_text(json.dumps(config, ensure_ascii=False, indent=1), encoding="utf-8")

    save_config()
    ollama = OllamaEmbedder.from_settings(settings)
    warmup = ollama.warmup()
    if not warmup["ok"]:
        print(f"Stopped before any model call: Ollama is not ready ({warmup['error']}).", file=sys.stderr)
        return 1
    client = GroqClient.from_settings(settings)
    code = 0
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
        state, engine = open_state(Path(temporary), config["seeds"], CachedEmbedder(ollama))
        try:
            replay(state, read_items(folder / "items.jsonl"))
            run_sequences(read_jsonl(sequences), config, state, client, folder / "items.jsonl")
        except DailyQuota as exc:
            config["stopped"] = {"reason": str(exc), "rate_limits": client.last_rate_limits.get(config["model_id"])}
            print(f"STOPPED: {exc}. Later: --resume {run_id}", flush=True)
            code = DAILY_QUOTA_EXIT
        finally:
            state.session.close()
            engine.dispose()
    config["rate_limits"] = client.last_rate_limits.get(config["model_id"])
    save_config()
    client.close()
    write_summary(folder, config)
    print(f"saved {folder}", flush=True)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
