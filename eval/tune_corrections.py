"""Tunes CORRECTIONS_MAX_DISTANCE on the RQ3 dev split (§6.7, §9.4, step 9c decision F2). No LLM; Ollama only.

السطر الأول بالإنكليزية لأنه وصف الأمر في --help (يُقرأ من __doc__). يضبط هذا الملف حد المسافة لذاكرة التصحيحات على
قسم dev من RQ3، بلا نموذج لغوي وبـ Ollama فقط.

    backend\\.venv\\Scripts\\python -m eval.tune_corrections [--sequences data\\eval\\correction_sequences.jsonl]

تُضمَّن رسائل dev في data/eval/correction_sequences.jsonl (4 لكل عادة، ورسائل dev المحايدة) بـ BGE-M3، وتؤخذ مسافة
cosine لكل زوج (1 − تشابه cosine، كما تحسبها مجموعة Chroma). الزوج من العادة نفسها يجب أن يُسترجع (موجب)، والزوج من
عادتين، أو من عادة ورسالة محايدة، يجب ألا يُسترجع (سالب). ويُترك زوج رسالتين محايدتين: الرسالة المحايدة ليست
تصحيحاً مخزَّناً لعادة أبداً. ما زالت تُعرض المسافة ذات أعلى F1 لـ «العادة نفسها» (القرار F، الضبط الأول)، لكن
الأزواج ليست الطريقة التي يسترجع بها التشغيل.

القيمة المختارة (القرار F2 للطالب، 25 كانون الأول 2026) تأتي من إعادة تمثيل الاسترجاع الحقيقي للتشغيل: خطوات dev
بترتيب التشغيل (مرتبة حسب الرقم ثم مخلوطة بالبذرة 42، كما تفعل `run_rq3.step_order` لقسم test)؛ وكل خطوة عادة تترك
تصحيحاً، كما يحدث والذاكرة مطفأة؛ وتسترجع كل خطوة أقرب 3 تصحيحات سابقة ثم تُبقي ما هو عند الحد أو تحته، كما تفعل
services/corrections.py. لكل حد في REPLAY_THRESHOLDS، ومن دون حد، يُحسب (1) نسبة خطوات العادات التي سبقها تصحيح من
عادتها وبقي أحدها ضمن أقرب 3، و(2) متوسط عدد التصحيحات التي تصل إلى خطوة محايدة. يُختار أصغر حد له أعلى (1)، لأن
المثال الخاطئ في الـ prompt قد يضر. ولا يُقرأ قسم الاختبار أبداً.

الخرج: results/tune_corrections_<timestamp>/ وفيه summary.json وsummary.md.
"""
import argparse
import json
import math
import random
import sys
from datetime import datetime
from itertools import combinations
from pathlib import Path
from statistics import mean, median
from typing import Any

from eval import RESULTS
from eval.build_rq3 import NEUTRAL, SEQUENCES
from eval.datasets import read_jsonl, sha256

from app.rag.embeddings import OllamaEmbedder  # noqa: E402
from app.settings import get_settings  # noqa: E402

ROUND_VALUES = (0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5)
REPLAY_THRESHOLDS = tuple(round(0.40 + 0.02 * n, 2) for n in range(12))  # من 0.40 إلى 0.62، القيم التي حددها الطالب
REPLAY_SEED = 42  # الترتيب الافتراضي للتشغيل (run_rq3 --seeds 42)
REPLAY_K = 3  # القيمة نفسها في services.corrections.CORRECTIONS_K
# ترتيبات أخرى، تُعرض لبيان التشتت فقط: في قسم dev 12 خطوة عادة صالحة، فالترتيب الواحد كثير الضجيج.
SPREAD_SEEDS = range(1, 201)


def cosine_distance(a: list[float], b: list[float]) -> float:
    """1 − تشابه cosine بين متجهين، وهي المسافة التي تستعملها مجموعة `corrections` في Chroma."""
    dot = sum(x * y for x, y in zip(a, b))
    return 1 - dot / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))


def pairs(items: list[dict[str, Any]], vectors: dict[str, list[float]]) -> list[dict[str, Any]]:
    """كل زوج من رسائل dev إلا زوجَ المحايدتين، مع هل هما من العادة نفسها والمسافة بينهما."""
    rows = []
    for a, b in combinations(items, 2):
        if a["kind"] == NEUTRAL and b["kind"] == NEUTRAL:
            continue
        rows.append({"a": a["id"], "b": b["id"], "kinds": sorted([a["kind"], b["kind"]]),
                     "same": a["kind"] == b["kind"], "distance": cosine_distance(vectors[a["id"]], vectors[b["id"]])})
    return rows


def scores(rows: list[dict[str, Any]], threshold: float) -> dict[str, Any]:
    """الدقة (precision) والاستدعاء (recall) وF1 لـ «العادة نفسها» إذا عُدّ كل زوج عند `threshold` أو تحته مسترجعاً."""
    tp = sum(1 for r in rows if r["same"] and r["distance"] <= threshold)
    fp = sum(1 for r in rows if not r["same"] and r["distance"] <= threshold)
    fn = sum(1 for r in rows if r["same"] and r["distance"] > threshold)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"threshold": threshold, "tp": tp, "fp": fp, "fn": fn, "precision": round(precision, 3),
            "recall": round(recall, 3), "f1": round(f1, 4)}


def best_threshold(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """أعلى F1 على كل مسافات الأزواج، وعند التعادل أصغر مسافة."""
    candidates = sorted({r["distance"] for r in rows})
    best = max((scores(rows, t) for t in candidates), key=lambda s: (s["f1"], -s["threshold"]))
    # يُقرَّب إلى أعلى، حتى يبقى الزوج الذي حدد القيمة مسترجعاً تحت القيمة المقرَّبة.
    return {**best, "threshold": math.ceil(best["threshold"] * 10_000) / 10_000, "exact": best["threshold"]}


def _spread(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"pairs": 0}
    return {"pairs": len(values), "min": round(min(values), 4), "median": round(median(values), 4),
            "max": round(max(values), 4)}


def replay_order(dev: list[dict[str, Any]], seed: int) -> list[dict[str, Any]]:
    """قاعدة run_rq3.step_order نفسها، على قسم dev."""
    steps = sorted(dev, key=lambda item: item["id"])
    random.Random(seed).shuffle(steps)
    return steps


def replay(order: list[dict[str, Any]], vectors: dict[str, list[float]], threshold: float | None,
           k: int = REPLAY_K) -> dict[str, Any]:
    """تسلسل واحد تُصحَّح فيه كل خطوة عادة. القيمة None لـ `threshold` تُبقي أقرب k مهما كانت مسافتها."""
    stored: list[dict[str, Any]] = []
    eligible = reached = 0
    neutral: list[int] = []
    other_habit: list[int] = []  # أمثلة من عادة أخرى وصلت إلى خطوة عادة
    for item in order:
        nearest = sorted(stored, key=lambda s: cosine_distance(vectors[item["id"]], vectors[s["id"]]))[:k]
        kept = [s["kind"] for s in nearest
                if threshold is None or cosine_distance(vectors[item["id"]], vectors[s["id"]]) <= threshold]
        if item["kind"] == NEUTRAL:
            neutral.append(len(kept))
            continue
        if any(s["kind"] == item["kind"] for s in stored):
            eligible += 1
            reached += item["kind"] in kept
        other_habit.append(sum(1 for kind in kept if kind != item["kind"]))
        stored.append(item)
    return {"threshold": threshold, "eligible": eligible, "reached": reached,
            "reach_rate": round(reached / eligible, 4) if eligible else 0.0,
            "neutral_mean": round(mean(neutral), 3) if neutral else 0.0,
            "neutral_with_any": sum(1 for n in neutral if n), "neutral_steps": len(neutral),
            "other_habit_mean": round(mean(other_habit), 3) if other_habit else 0.0}


def choose(table: list[dict[str, Any]]) -> dict[str, Any]:
    """أصغر حد له أعلى نسبة وصول، ولا يُختار السطر الذي بلا حد أبداً."""
    rows = [row for row in table if row["threshold"] is not None]
    return max(rows, key=lambda row: (row["reach_rate"], -row["threshold"]))


def tune(items: list[dict[str, Any]], embedder: Any) -> dict[str, Any]:
    """تضمّن رسائل dev وتعيد النتيجة كلها: توزيع المسافات، وضبط الأزواج (القرار F)، وجدول إعادة التمثيل لكل حد ومن دون
    حد، وتشتته على ترتيبات أخرى، والحد المختار (القرار F2). ولا يُضمَّن قسم الاختبار أبداً.
    """
    dev = [item for item in items if item["split"] == "dev"]
    vectors = {item["id"]: embedder.embed(item["text"]) for item in dev}
    rows = pairs(dev, vectors)
    best = best_threshold(rows)
    order = replay_order(dev, REPLAY_SEED)
    grid = list(REPLAY_THRESHOLDS) + [None]
    table = [replay(order, vectors, t) for t in grid]
    spread = []
    for t in grid:
        runs = [replay(replay_order(dev, seed), vectors, t) for seed in SPREAD_SEEDS]
        spread.append({"threshold": t, "reach_rate_mean": round(mean(r["reach_rate"] for r in runs), 4),
                       "neutral_mean": round(mean(r["neutral_mean"] for r in runs), 3)})
    return {
        "dev_messages": {kind: sum(1 for i in dev if i["kind"] == kind) for kind in sorted({i["kind"] for i in dev})},
        "same_habit": _spread([r["distance"] for r in rows if r["same"]]),
        "two_habits": _spread([r["distance"] for r in rows if not r["same"] and NEUTRAL not in r["kinds"]]),
        "habit_and_neutral": _spread([r["distance"] for r in rows if NEUTRAL in r["kinds"]]),
        "best": best,
        "at_round_values": [scores(rows, t) for t in ROUND_VALUES],
        "replay": {"seed": REPLAY_SEED, "k": REPLAY_K, "order": [item["id"] for item in order], "table": table,
                   "spread_over_orders": {"seeds": f"{SPREAD_SEEDS.start}-{SPREAD_SEEDS.stop - 1}", "table": spread}},
        "chosen": choose(table),
    }


def summary_markdown(result: dict[str, Any], config: dict[str, Any]) -> str:
    """ملف summary.md: توزيع المسافات، وضبط الأزواج، وجدول إعادة التمثيل مع الحد المختار."""
    best = result["best"]
    lines = [f"# Threshold tuning {config['run_id']}", "",
             f"Dev split of `{config['sequences']}` (sha256 `{config['sequences_sha256'][:12]}`), `{config['embedding_model']}`,"
             f" cosine distance. Messages: {result['dev_messages']}.", "",
             "| Pairs | Count | Min | Median | Max |", "|---|---|---|---|---|"]
    for label, key in (("Same habit (positive)", "same_habit"), ("Two habits", "two_habits"),
                       ("Habit and neutral", "habit_and_neutral")):
        s = result[key]
        lines.append(f"| {label} | {s['pairs']} | {s.get('min', '–')} | {s.get('median', '–')} | {s.get('max', '–')} |")
    lines += ["", f"**Best threshold: {best['threshold']}** (F1 {best['f1']}, precision {best['precision']}, recall "
              f"{best['recall']}; TP {best['tp']}, FP {best['fp']}, FN {best['fn']})", "",
              "| Threshold | Precision | Recall | F1 |", "|---|---|---|---|"]
    lines += [f"| {s['threshold']} | {s['precision']} | {s['recall']} | {s['f1']} |" for s in result["at_round_values"]]
    replayed, chosen = result["replay"], result["chosen"]
    spread = {row["threshold"]: row for row in replayed["spread_over_orders"]["table"]}
    lines += ["", f"## Replay of the run's retrieval (decision F2): order seed {replayed['seed']}, nearest "
              f"{replayed['k']}, every habit step corrected", "",
              f"**Chosen threshold: {chosen['threshold']}** (the smallest with the highest share: "
              f"{chosen['reached']} of {chosen['eligible']} habit steps reached a correction of their habit; a neutral "
              f"step receives {chosen['neutral_mean']} corrections on average)", "",
              "| Threshold | (1) habit steps reached | (2) corrections per neutral step | Neutral steps with any | "
              "Other-habit examples per habit step | (1) over orders " + replayed["spread_over_orders"]["seeds"] +
              " | (2) over orders |", "|---|---|---|---|---|---|---|"]
    for row in replayed["table"]:
        label = "none" if row["threshold"] is None else f"{row['threshold']:.2f}"
        other = spread[row["threshold"]]
        lines.append(f"| {label} | {row['reached']}/{row['eligible']} ({row['reach_rate']:.1%}) | {row['neutral_mean']} |"
                     f" {row['neutral_with_any']}/{row['neutral_steps']} | {row['other_habit_mean']} |"
                     f" {other['reach_rate_mean']:.1%} | {other['neutral_mean']} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None, embedder: Any = None) -> int:
    """سطر الأوامر (انظر توثيق الملف في أوله). يعيد 0، أو 1 إذا غاب ملف التسلسلات أو لم يكن Ollama جاهزاً."""
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--sequences", type=Path, default=SEQUENCES)
    parser.add_argument("--out", type=Path, default=RESULTS)
    args = parser.parse_args(argv)
    if not args.sequences.exists():
        print(f"Refused: {args.sequences} does not exist yet (python -m eval.build_rq3).", file=sys.stderr)
        return 1
    settings = get_settings()
    if embedder is None:
        embedder = OllamaEmbedder.from_settings(settings)
        warmup = embedder.warmup()
        if not warmup["ok"]:
            print(f"Stopped: Ollama is not ready ({warmup['error']}).", file=sys.stderr)
            return 1
    run_id = f"tune_corrections_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    config = {"run_id": run_id, "sequences": args.sequences.name, "sequences_sha256": sha256(args.sequences),
              "embedding_model": settings.embedding_model, "distance": "cosine (1 - cosine similarity)"}
    result = tune(read_jsonl(args.sequences), embedder)
    folder = args.out / run_id
    folder.mkdir(parents=True)
    (folder / "summary.json").write_text(json.dumps({"config": config, **result}, ensure_ascii=False, indent=1),
                                         encoding="utf-8")
    text = summary_markdown(result, config)
    (folder / "summary.md").write_text(text, encoding="utf-8")
    print(text)
    print(f"saved {folder}; set CORRECTIONS_MAX_DISTANCE={result['chosen']['threshold']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
