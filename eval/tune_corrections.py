"""Tunes CORRECTIONS_MAX_DISTANCE on the RQ3 dev split (§6.7, §9.4, step 9c decision F). No LLM; Ollama only.

    backend\\.venv\\Scripts\\python -m eval.tune_corrections [--sequences data\\eval\\correction_sequences.jsonl]

The dev messages of data/eval/correction_sequences.jsonl (4 per habit, and the dev neutral messages) are embedded with
BGE-M3, and the cosine distance (1 − cosine similarity, as the Chroma collection computes it) of every pair is taken.
A pair of two messages of the same habit should be retrieved (positive); a pair of two habits, or of a habit and a
neutral message, should not (negative). Two neutral messages are left out: a neutral message is never a stored
correction of a habit. The threshold is the pair distance with the highest F1 for "same habit"; on a tie the smaller,
because a wrong example in the prompt can do harm. A pair is retrieved when its distance is at or under the threshold,
as in services/corrections.py. The test split is never read.

Output: results/tune_corrections_<timestamp>/summary.json and summary.md.
"""
import argparse
import json
import math
import sys
from datetime import datetime
from itertools import combinations
from pathlib import Path
from statistics import median
from typing import Any

from eval import RESULTS
from eval.build_rq3 import NEUTRAL, SEQUENCES
from eval.datasets import read_jsonl, sha256

from app.rag.embeddings import OllamaEmbedder  # noqa: E402
from app.settings import get_settings  # noqa: E402

ROUND_VALUES = (0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5)


def cosine_distance(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    return 1 - dot / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))


def pairs(items: list[dict[str, Any]], vectors: dict[str, list[float]]) -> list[dict[str, Any]]:
    rows = []
    for a, b in combinations(items, 2):
        if a["kind"] == NEUTRAL and b["kind"] == NEUTRAL:
            continue
        rows.append({"a": a["id"], "b": b["id"], "kinds": sorted([a["kind"], b["kind"]]),
                     "same": a["kind"] == b["kind"], "distance": cosine_distance(vectors[a["id"]], vectors[b["id"]])})
    return rows


def scores(rows: list[dict[str, Any]], threshold: float) -> dict[str, Any]:
    tp = sum(1 for r in rows if r["same"] and r["distance"] <= threshold)
    fp = sum(1 for r in rows if not r["same"] and r["distance"] <= threshold)
    fn = sum(1 for r in rows if r["same"] and r["distance"] > threshold)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"threshold": threshold, "tp": tp, "fp": fp, "fn": fn, "precision": round(precision, 3),
            "recall": round(recall, 3), "f1": round(f1, 4)}


def best_threshold(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """The highest F1 over every pair distance; on a tie, the smallest distance."""
    candidates = sorted({r["distance"] for r in rows})
    best = max((scores(rows, t) for t in candidates), key=lambda s: (s["f1"], -s["threshold"]))
    # Rounded up, so that the pair that set it stays retrieved under the rounded value.
    return {**best, "threshold": math.ceil(best["threshold"] * 10_000) / 10_000, "exact": best["threshold"]}


def _spread(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"pairs": 0}
    return {"pairs": len(values), "min": round(min(values), 4), "median": round(median(values), 4),
            "max": round(max(values), 4)}


def tune(items: list[dict[str, Any]], embedder: Any) -> dict[str, Any]:
    dev = [item for item in items if item["split"] == "dev"]
    vectors = {item["id"]: embedder.embed(item["text"]) for item in dev}
    rows = pairs(dev, vectors)
    best = best_threshold(rows)
    return {
        "dev_messages": {kind: sum(1 for i in dev if i["kind"] == kind) for kind in sorted({i["kind"] for i in dev})},
        "same_habit": _spread([r["distance"] for r in rows if r["same"]]),
        "two_habits": _spread([r["distance"] for r in rows if not r["same"] and NEUTRAL not in r["kinds"]]),
        "habit_and_neutral": _spread([r["distance"] for r in rows if NEUTRAL in r["kinds"]]),
        "best": best,
        "at_round_values": [scores(rows, t) for t in ROUND_VALUES],
    }


def summary_markdown(result: dict[str, Any], config: dict[str, Any]) -> str:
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
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None, embedder: Any = None) -> int:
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
    print(f"saved {folder}; set CORRECTIONS_MAX_DISTANCE={result['best']['threshold']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
