"""The RQ1 runner (§9.4): gpt-oss-120b against gpt-oss-20b inside the same agent. Spends free-tier Groq quota.

السطر الأول بالإنكليزية لأنه وصف الأمر في --help (يُقرأ من __doc__).

ماذا يقيس RQ1؟ هل يقترب نموذج أصغر (gpt-oss-20b) من الأكبر (gpt-oss-120b) داخل الوكيل نفسه؟ لا يتغير بين التشغيلين
إلا النموذج: الـ prompt والأدوات ومستوى التفكير واحدة. يستهلك من حصة Groq المجانية.

    backend\\.venv\\Scripts\\python -m eval.run_rq1 [--part expenses|tool_cases|all] [--models main,small]
    backend\\.venv\\Scripts\\python -m eval.run_rq1 --resume <run_id>
    backend\\.venv\\Scripts\\python -m eval.run_rq1 --limit 8 --only G-C03,G-C28,G-C07     (تجربة صغيرة)

الجزء 1، expenses.jsonl، خطوة واحدة (§9.5 البند 4): طلب واحد بالـ system prompt ومخططات الأدوات التي تبنيها
run_turn، بلا ذاكرة. تُسجَّل الاستدعاءات ولا تُنفَّذ أبداً. الصحيح = add_expense واحد تماماً، ثم تُقارن وسائطه
الأربعة. رفض Groq للمخطط (tool_use_failed) استدعاء غير صالح، ويُعدّ منفصلاً عن فشل الـ API، وكلاهما خطأ.

الجزء 2، tool_cases.jsonl: تمر كل محادثة عبر run_turn كما في scripts/run_scenarios.py، على قاعدة بيانات جديدة فيها
عائلة القرار D ومصاريف التهيئة، مع ذاكرة 10 رسائل داخل المحادثة فقط. يحكم eval/expectations.py على كل رسالة
بحُكمين: strict (الأداة المصممة للطلب بعينها) وlenient (أي أداة تحقق الغرض). وتنجح المحادثة إذا صحت كل رسائلها
وكانت قاعدة البيانات في النهاية كما يجب.

الوكيل مجمَّد عند commit 9a708b3 (القرار A). يسجّل كل تشغيل رقم الـ commit، ويكتب تحذيراً في config.json وفي الملخص
إذا اختلف backend/app عنه. التواريخ ثابتة على 2026-12-12 (القرار C). تُحفظ العناصر سطراً سطراً في
results/<run_id>/items.jsonl. النموذج الذي يبلغ حصته اليومية يتوقف بنظافة ويتابع الآخر، ويكمل --resume كل ما ينقص.
"""
import argparse
import json
import subprocess
import sys
import tempfile
import time
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from eval import RESULTS, ROOT
from eval.datasets import (CURRENCY_LABELS, EVALUATED_COMMIT, EXPENSES, MANIFEST, MEMBER_NAMES, TOOL_CASES, read_jsonl,
                           resolve_date, sha256)
from eval.expectations import Context, compare_args, compare_state, expected_state, judge

from sqlalchemy import select  # noqa: E402

from app.agent.context import ToolContext  # noqa: E402
from app.agent.grounding import extract_numbers  # noqa: E402
from app.agent.loop import TurnOptions, run_turn  # noqa: E402
from app.agent.prompts import build_system_prompt  # noqa: E402
from app.db.models import Budget, Category, Expense, Family, Member  # noqa: E402
from app.db.seed import seed_categories  # noqa: E402
from app.db.session import init_db, make_engine, make_session_factory  # noqa: E402
from app.llm.client import MAX_RETRY_WAIT, GroqClient, LLMError, LLMRateLimitError, LLMToolValidationError  # noqa: E402
from app.rag.embeddings import OllamaEmbedder  # noqa: E402
from app.services.expenses import add_expense  # noqa: E402
from app.settings import get_settings  # noqa: E402
from app.textnorm import normalise  # noqa: E402
from app.tools.schemas import TOOL_SCHEMAS  # noqa: E402
from scripts.run_scenarios import CachedEmbedder, _vector_store  # noqa: E402

TODAY = date(2026, 12, 12)  # القرار C، يوم سبت
EFFORT = "low"
BASE_CURRENCY = "SYP_OLD"
USD_RATE = Decimal("120")  # قيمة اختبار ثابتة (ليرات جديدة لكل دولار)، وليست سعر السوق (القرار D)
INCOME = Decimal("5000000")  # ليرات قديمة، ومبالغ البيانات من هذا الحجم
MEMORY_MESSAGES = 10
PARTS = ("expenses", "tool_cases")
DAILY_QUOTA_EXIT = 2


class DailyQuota(Exception):
    """يتوقف هذا النموذج هنا، ولا يُكتب العنصر الذي بلغ الحد."""


def read_items(path: Path) -> list[dict[str, Any]]:
    """أسطر items.jsonl المكتوبة حتى الآن، وقائمة فارغة إذا لم يوجد الملف بعد."""
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _daily(error: LLMError) -> bool:
    """True لخطأ 429 قيمة retry-after فيه أطول مما ينتظره العميل: الحصة اليومية لا حد الدقيقة."""
    return isinstance(error, LLMRateLimitError) and (error.retry_after or 0) > MAX_RETRY_WAIT


def agent_check(reference: str = EVALUATED_COMMIT) -> dict[str, Any]:
    """القرار A: الوكيل المقيَّم هو commit 9a708b3، ويُبلَّغ عن أي تغيير تحت backend/app بعده.

    يمرر RQ3 مرجعه الخاص، العلامة eval-agent-v2 (§9.4): ففي وكيله ذاكرة التصحيحات، ومقارنته مع 9a708b3 تعطي تحذيراً
    دائماً. والمرجع الذي لا يستطيع git أن يجده تحذير أيضاً، وليس «بلا تغيير» صامتة أبداً.
    """
    diff = subprocess.run(["git", "diff", "--name-only", reference, "--", "backend/app"], cwd=ROOT,
                          capture_output=True, text=True)
    untracked = subprocess.run(["git", "ls-files", "--others", "--exclude-standard", "backend/app"], cwd=ROOT,
                               capture_output=True, text=True).stdout.split()
    files = sorted(set(diff.stdout.split()) | set(untracked))
    if getattr(diff, "returncode", 0) != 0:
        return {"evaluated_commit": reference, "backend_app_changed": None, "changed_files": files,
                "warning": f"backend/app could not be compared with {reference}: git does not know it"}
    return {"evaluated_commit": reference, "backend_app_changed": bool(files), "changed_files": files,
            "warning": (f"backend/app differs from {reference[:13]} in {len(files)} file(s): these results are "
                        "not of the frozen agent") if files else None}


def git_commit() -> str:
    """الـ commit الحالي (HEAD)، ويُسجَّل في كل مقطع من التشغيل."""
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()


# ---------- اختيار العناصر ----------

def _spread(items: list[dict[str, Any]], count: int) -> list[dict[str, Any]]:
    """عدد `count` من العناصر موزعة بالتساوي على القائمة، حتى لا تكون التجربة من العناصر الأولى الأسهل فقط."""
    if count >= len(items):
        return items
    return [items[round(i * (len(items) - 1) / max(count - 1, 1))] for i in range(count)] if count > 1 else items[:1]


def choose(items: list[dict[str, Any]], limit: int | None, only: set[str]) -> list[dict[str, Any]]:
    """يحدد --only أرقام العناصر، والجزء الذي ليس فيه أي منها يأخذ --limit عنصراً، نصفها من كل مصدر وموزعة بالتساوي."""
    named = [item for item in items if item["id"] in only]
    if named:
        return named
    if not limit:
        return items
    sources = sorted({item["source"] for item in items})
    share = -(-limit // len(sources))
    chosen = {item["id"] for source in sources for item in _spread([i for i in items if i["source"] == source], share)}
    return [item for item in items if item["id"] in chosen][:limit]


# ---------- الجزء 1: خطوة واحدة لكل مصروف ----------

def run_expense(item: dict[str, Any], client: Any, model: str) -> dict[str, Any]:
    """الجزء 1 لعنصر مصروف واحد: طلب واحد بالـ system prompt والمخططات الـ 15، ولا يُنفَّذ شيء.

    تعيد سطر العنصر: الاستدعاءات، والنتيجة (ok أو no_call أو wrong_tool أو invalid_call أو api_failure)، وهل جاء
    add_expense واحد تماماً، ومقارنة كل وسيط مع الوسوم، والرموز والطلبات والزمن. ترمي DailyQuota عند الحصة اليومية،
    فلا يُكتب العنصر ويُجرَّب من جديد مع --resume.
    """
    messages = [{"role": "system", "content": build_system_prompt(TODAY, BASE_CURRENCY)},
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
            raise DailyQuota(f"{model} at {item['id']}: retry-after {exc.retry_after}") from exc
        outcome, error = "api_failure", f"{exc.kind}: {str(exc)[:300]}"
    seconds = time.perf_counter() - started

    meaning = {"meaning": "record", **item["expected"]}
    ctx = Context(TODAY, BASE_CURRENCY, "manager", {}, {}, {}, usd_rate=USD_RATE)
    tool_ok = outcome == "ok" and len(calls) == 1 and calls[0]["tool"] == "add_expense"
    if outcome == "ok" and not tool_ok:
        outcome = "no_call" if not calls else "wrong_tool"
    args = compare_args(meaning, "add_expense", calls[0]["arguments"], ctx) if tool_ok else \
        {name: False for name in ("amount", "currency", "category", "date")}
    usage = [a.usage.as_dict() for a in attempts if a.usage]
    tokens = {key: sum(u[key] for u in usage) for key in ("prompt", "completion", "reasoning", "cached", "total")}
    return {
        "part": "expenses", "id": item["id"], "source": item["source"], "features": item.get("features", []),
        "text": item["text"], "expected": item["expected"], "calls": calls, "outcome": outcome, "error": error,
        "tool_ok": tool_ok, "args": args, "exact": tool_ok and all(args.values()),
        "predicted_category": calls[0]["arguments"].get("category") if tool_ok else None,
        "tokens": tokens, "requests": len(attempts), "seconds": round(seconds, 2),
        "waited_s": round(sum(a.waited_ms for a in attempts) / 1000, 2),
    }


# ---------- الجزء 2: محادثات كاملة ----------

def _family(session: Any) -> dict[str, dict[str, Any]]:
    """تضيف عائلة التقييم من القرار D وعضويها، وتعيد رقم العائلة وصاحب كل دور."""
    family = Family(name="عائلة التقييم", monthly_income=INCOME, base_currency=BASE_CURRENCY, usd_rate=USD_RATE)
    session.add(family)
    session.flush()
    members = {}
    for role, name in MEMBER_NAMES.items():
        row = Member(family_id=family.id, name=name, username=role, password_hash="!", role=role)
        session.add(row)
        session.flush()
        members[role] = {"id": row.id, "name": name, "username": role}
    session.commit()
    return {"family_id": family.id, "members": members}


def _candidates(case: dict[str, Any], turn_index: int, refs: dict[str, int]) -> frozenset[int]:
    """لسؤال «أي مصروف؟»: مصاريف التهيئة التي لها وصف المصروف نفسه الذي يسمّيه الجواب التالي."""
    for turn in case["turns"][turn_index + 1:]:
        for meaning in turn["expect"].get("meanings", []):
            if meaning["meaning"] in ("change", "remove"):
                wanted = normalise(next(r["description"] for r in case["setup"] if r["ref"] == meaning["target"]))
                return frozenset(refs[r["ref"]] for r in case["setup"] if normalise(r["description"]) == wanted)
    return frozenset()


def _actual_state(session: Any, family_id: int, refs: dict[str, int]) -> dict[str, Any]:
    """ما تحويه قاعدة بيانات الحالة الآن، بالشكل الذي تتوقعه `compare_state`: أسطر التهيئة حسب المرجع، والمصاريف
    المضافة، والميزانيات.
    """
    session.expire_all()
    names = {c.id: c.name_ar for c in session.scalars(select(Category))}

    def row(expense: Expense | None) -> dict[str, Any] | None:
        if expense is None:
            return None
        return {"amount": expense.amount, "currency": expense.currency, "category": names[expense.category_id],
                "date": expense.expense_date}

    setup = {ref: row(session.get(Expense, expense_id)) for ref, expense_id in refs.items()}
    added = [(e.amount, e.currency, names[e.category_id], e.expense_date) for e in session.scalars(
        select(Expense).where(Expense.family_id == family_id, Expense.id.not_in(list(refs.values()) or [0])))]
    budgets = [(names[b.category_id], b.month, b.monthly_limit) for b in session.scalars(
        select(Budget).where(Budget.family_id == family_id))]
    return {"setup": setup, "added": added, "budgets": budgets}


def turn_options(settings: Any) -> TurnOptions:
    """القرار D: ذاكرة داخل المحادثة، وذاكرة التصحيحات مطفأة، ويُقال ذلك هنا صراحة حتى لا يصل الإعداد الافتراضي
    للتطبيق (مفعّلة منذ الخطوة 9c) إلى RQ1 أبداً.
    """
    return TurnOptions(memory_messages=MEMORY_MESSAGES, memory_hours=settings.memory_hours,
                       memory_max_tokens=settings.memory_max_tokens, grounding_repair=settings.grounding_repair,
                       corrections_enabled=False)


def run_case(case: dict[str, Any], client: Any, model: str, settings: Any, embedder: Any) -> dict[str, Any]:
    """الجزء 2 لمحادثة واحدة: قاعدة بيانات مؤقتة جديدة فيها العائلة ومصاريف التهيئة، ثم يمر كل دور عبر run_turn ويُحكم
    عليه وحده، ثم تُقارن قاعدة البيانات النهائية بالحالة المتوقعة.

    تعيد سطر الحالة (الأدوار مع أحكامها، والحالة، ونجاح المهمة strict وlenient، والرموز والزمن). ترمي DailyQuota
    إذا بلغ آخر طلب في دور ما الحصة اليومية.
    """
    options = turn_options(settings)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        engine = make_engine(f"sqlite:///{(Path(folder) / 'case.db').as_posix()}")
        init_db(engine)
        try:
            with make_session_factory(engine)() as session:
                seed_categories(session)
                family = _family(session)
                store = _vector_store()
                members = family["members"]
                refs = {}
                for row in case["setup"]:
                    owner = ToolContext(family["family_id"], members[row["member"]]["id"], row["member"], TODAY, model)
                    refs[row["ref"]] = add_expense(
                        session, owner, amount=row["amount"], category=row["category"],
                        currency=CURRENCY_LABELS[row["currency"]],
                        expense_date=resolve_date(row["date"], TODAY), description=row.get("description", ""),
                        embedder=embedder, vector_store=store)["id"]
                ctx = Context(TODAY, BASE_CURRENCY, case["who"], members, refs, {r["ref"]: r for r in case["setup"]},
                              usd_rate=USD_RATE, family_id=family["family_id"])
                asker = ToolContext(family["family_id"], members[case["who"]]["id"], case["who"], TODAY, model)
                turns = []
                for index, turn in enumerate(case["turns"]):
                    started = time.perf_counter()
                    result = run_turn(session, asker, turn["text"], client, model=model, embedder=embedder,
                                      vector_store=store, max_steps=settings.llm_max_steps, options=options)
                    seconds = time.perf_counter() - started
                    last = result.llm_calls[-1] if result.llm_calls else None
                    if last and last["status"] == "rate_limited" and (last["retry_after"] or 0) > MAX_RETRY_WAIT:
                        raise DailyQuota(f"{model} at {case['id']}.{index + 1}: retry-after {last['retry_after']}")
                    steps = [{"tool": s.tool, "arguments": s.arguments, "status": s.status} for s in result.steps]
                    verdict = judge(turn["expect"], steps, result.ended_by, ctx, _candidates(case, index, refs),
                                    result.pending_action)
                    numbers = len(extract_numbers(result.reply)) if result.ended_by == "reply" else 0
                    turns.append({
                        "text": turn["text"], "expect": turn["expect"], "reply": result.reply,
                        "ended_by": result.ended_by, "steps": steps, "judgement": verdict.as_dict(),
                        "numbers_in_reply": numbers, "ungrounded": len(result.ungrounded) if numbers else 0,
                        "repaired": result.repaired, "error": result.error, "tokens": result.usage.as_dict(),
                        "requests": len(result.llm_calls), "seconds": round(seconds, 2),
                        "waited_s": round(sum(c["waited_ms"] for c in result.llm_calls) / 1000, 2),
                    })
                state = compare_state(expected_state(case, ctx), _actual_state(session, family["family_id"], refs))
        finally:
            engine.dispose()
    state_ok = all(state.values())
    return {
        "part": "tool_cases", "id": case["id"], "source": case["source"], "unclear_type": case["unclear_type"],
        "who": case["who"], "turns": turns, "state": state, "state_ok": state_ok,
        "task_strict": state_ok and all(t["judgement"]["strict"] for t in turns),
        "task_lenient": state_ok and all(t["judgement"]["lenient"] for t in turns),
        "error": next((t["error"] for t in turns if t["error"]), None),
        "tokens": {key: sum(t["tokens"][key] for t in turns) for key in ("prompt", "completion", "reasoning", "cached",
                                                                          "total")},
        "requests": sum(t["requests"] for t in turns), "seconds": round(sum(t["seconds"] for t in turns), 2),
        "waited_s": round(sum(t["waited_s"] for t in turns), 2),
    }


# ---------- التشغيل ----------

def run_items(work: list[tuple[str, dict[str, Any]]], model_name: str, model: str, runner: Any,
              items_path: Path) -> int:
    """تضيف كل (جزء، رقم، نموذج) ناقص، وتعيد عدد ما أُضيف. يمر DailyQuota إلى المستدعي."""
    done = {(i["part"], i["id"], i["model"]) for i in read_items(items_path)}
    added = 0
    for part, item in work:
        if (part, item["id"], model_name) in done:
            continue
        result = {**runner(part, item), "model": model_name, "model_id": model}
        with items_path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(result, ensure_ascii=False, default=str) + "\n")
        added += 1
        mark = result.get("exact") if part == "expenses" else (result["task_strict"], result["task_lenient"])
        print(f"{model_name} {item['id']}: {mark}, {result['tokens']['total']} tok, {result['requests']} req"
              + (f", error: {str(result['error'])[:80]}" if result.get("error") else ""), flush=True)
    return added


def write_summary(folder: Path, config: dict[str, Any]) -> dict[str, Any]:
    """تكتب summary.json وsummary.md للتشغيل في `folder` من ملف items.jsonl، وتعيد الملخص."""
    from eval.rq1_summary import summarise, summary_markdown
    summary = summarise(read_items(folder / "items.jsonl"), config)
    (folder / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    (folder / "summary.md").write_text(summary_markdown(config, summary), encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    """سطر الأوامر (انظر توثيق الملف في أوله). يعيد 0 إذا عملت كل العناصر، و1 إذا غاب المفتاح أو لم يكن Ollama جاهزاً،
    وDAILY_QUOTA_EXIT (2) إذا توقف نموذج عند حصته (تابع بـ --resume).
    """
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--part", choices=(*PARTS, "all"), default="all")
    parser.add_argument("--models", default="main,small")
    parser.add_argument("--limit", type=int, help="a trial: this many items per part, half from each source")
    parser.add_argument("--only", default="", help="comma-separated ids; a part with none of them uses --limit")
    parser.add_argument("--resume", help="the run_id of a stopped run")
    args = parser.parse_args(argv)

    base = get_settings()
    if not base.groq_key_present:
        print("Stopped: GROQ_API_KEY is not set.", file=sys.stderr)
        return 1
    settings = base.model_copy(update={"agent_today": TODAY, "reasoning_effort": EFFORT,
                                       "memory_messages": MEMORY_MESSAGES, "corrections_enabled": False})
    run_id = args.resume or f"rq1_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    folder = RESULTS / run_id
    if args.resume:
        config = json.loads((folder / "config.json").read_text(encoding="utf-8"))
        config.pop("stopped", None)
    else:
        folder.mkdir(parents=True)
        config = {
            "run_id": run_id, "today": TODAY.isoformat(), "reasoning_effort": EFFORT,
            "models": {name: settings.model_id(name) for name in args.models.split(",")},
            "part": args.part, "limit": args.limit, "only": sorted(filter(None, args.only.split(","))),
            "family": {"base_currency": BASE_CURRENCY, "monthly_income": str(INCOME), "usd_rate": str(USD_RATE),
                       "usd_rate_note": "a fixed test value, not a market rate (decision D)",
                       "members": MEMBER_NAMES},
            "agent": {"memory_messages": MEMORY_MESSAGES, "memory_scope": "one conversation; a new database per case",
                      "corrections_enabled": False, "max_tokens": settings.llm_max_tokens,
                      "max_steps": settings.llm_max_steps, "grounding_repair": settings.grounding_repair},
            "data": {"manifest_sha256": sha256(MANIFEST)}, "segments": [],
        }
    check = agent_check()
    config["agent_check"] = check
    config["segments"].append({"started": datetime.now().isoformat(timespec="seconds"), "git_commit": git_commit(),
                               "backend_app_changed": check["backend_app_changed"]})
    if check["warning"]:
        print(f"WARNING: {check['warning']}", file=sys.stderr)

    def save_config() -> None:
        (folder / "config.json").write_text(json.dumps(config, ensure_ascii=False, indent=1), encoding="utf-8")

    save_config()
    only = set(config["only"])
    parts = PARTS if config["part"] == "all" else (config["part"],)
    work = [(part, item) for part in parts
            for item in choose(read_jsonl(EXPENSES if part == "expenses" else TOOL_CASES), config["limit"], only)]

    embedder = None
    if "tool_cases" in parts:
        ollama = OllamaEmbedder.from_settings(settings)
        warmup = ollama.warmup()
        if not warmup["ok"]:
            print(f"Stopped before any model call: Ollama is not ready ({warmup['error']}).", file=sys.stderr)
            return 1
        embedder = CachedEmbedder(ollama)

    client = GroqClient.from_settings(settings)
    code = 0
    stops = {}
    for name, model in config["models"].items():
        def runner(part: str, item: dict[str, Any], model: str = model) -> dict[str, Any]:
            if part == "expenses":
                return run_expense(item, client, model)
            return run_case(item, client, model, settings, embedder)

        print(f"== {name}: {model}", flush=True)
        try:
            run_items(work, name, model, runner, folder / "items.jsonl")
        except DailyQuota as exc:
            stops[name] = {"reason": str(exc), "rate_limits": client.last_rate_limits.get(model)}
            print(f"STOPPED {name}: {exc}. The other model goes on; later: --resume {run_id}", flush=True)
            code = DAILY_QUOTA_EXIT
    if stops:
        config["stopped"] = stops
    config["rate_limits"] = {name: client.last_rate_limits.get(model) for name, model in config["models"].items()}
    save_config()
    client.close()
    write_summary(folder, config)
    print(f"saved {folder}", flush=True)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
