"""Tunes CORRECTIONS_MAX_DISTANCE on the RQ3 dev split (§6.7, §9.4, step 9c decision F2). No LLM; Ollama only.

    backend\\.venv\\Scripts\\python -m eval.tune_corrections [--sequences data\\eval\\correction_sequences.jsonl]

The dev messages of data/eval/correction_sequences.jsonl (4 per habit, and the dev neutral messages) are embedded with
BGE-M3, and the cosine distance (1 − cosine similarity, as the Chroma collection computes it) of every pair is taken.
A pair of two messages of the same habit should be retrieved (positive); a pair of two habits, or of a habit and a
neutral message, should not (negative). Two neutral messages are left out: a neutral message is never a stored
correction of a habit. The pair distance with the highest F1 for "same habit" (decision F, the first tuning) is still
reported, but pairs are not how the run retrieves.

The value chosen (decision F2 of the student, 25 December 2026) comes from a replay of the run's real retrieval: the
dev steps in the run's order (sorted by id, shuffled with seed 42, as `run_rq3.step_order` does for test); every habit
step leaves a correction, as with the memory off; each step retrieves the nearest 3 earlier corrections, then keeps
those at or under the threshold, as services/corrections.py does. For every threshold of REPLAY_THRESHOLDS, and with
none, it counts (1) the share of habit steps with an earlier correction of the same habit whose nearest 3 kept one of
them, and (2) the mean number of corrections a neutral step receives. The smallest threshold with the highest (1) is
chosen, because a wrong example in the prompt can do harm. The test split is never read.

Output: results/tune_corrections_<timestamp>/summary.json and summary.md.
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
REPLAY_THRESHOLDS = tuple(round(0.40 + 0.02 * n, 2) for n in range(12))  # 0.40 … 0.62, the student's grid
REPLAY_SEED = 42  # the run's default order (run_rq3 --seeds 42)
REPLAY_K = 3  # services.corrections.CORRECTIONS_K
# Other orders, reported for their spread only: the dev split has 12 eligible habit steps, so one order is noisy.
SPREAD_SEEDS = range(1, 201)


def cosine_distance(a: list[float], b: list[float]) -> float:
    """1 − cosine similarity of two vectors, the distance the Chroma `corrections` collection uses."""
    dot = sum(x * y for x, y in zip(a, b))
    return 1 - dot / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))


def pairs(items: list[dict[str, Any]], vectors: dict[str, list[float]]) -> list[dict[str, Any]]:
    """Every pair of dev messages except two neutral ones, with whether they are of the same habit and their
    distance."""
    rows = []
    for a, b in combinations(items, 2):
        if a["kind"] == NEUTRAL and b["kind"] == NEUTRAL:
            continue
        rows.append({"a": a["id"], "b": b["id"], "kinds": sorted([a["kind"], b["kind"]]),
                     "same": a["kind"] == b["kind"], "distance": cosine_distance(vectors[a["id"]], vectors[b["id"]])})
    return rows


def scores(rows: list[dict[str, Any]], threshold: float) -> dict[str, Any]:
    """Precision, recall and F1 of "same habit" when every pair at or under `threshold` counts as retrieved."""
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


def replay_order(dev: list[dict[str, Any]], seed: int) -> list[dict[str, Any]]:
    """The rule of run_rq3.step_order, on the dev split."""
    steps = sorted(dev, key=lambda item: item["id"])
    random.Random(seed).shuffle(steps)
    return steps


def replay(order: list[dict[str, Any]], vectors: dict[str, list[float]], threshold: float | None,
           k: int = REPLAY_K) -> dict[str, Any]:
    """One sequence with every habit step corrected; `threshold` None keeps the nearest k whatever their distance."""
    stored: list[dict[str, Any]] = []
    eligible = reached = 0
    neutral: list[int] = []
    other_habit: list[int] = []  # examples of another habit received by a habit step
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
    """The smallest threshold with the highest reach rate; the row without a threshold is never chosen."""
    rows = [row for row in table if row["threshold"] is not None]
    return max(rows, key=lambda row: (row["reach_rate"], -row["threshold"]))


def tune(items: list[dict[str, Any]], embedder: Any) -> dict[str, Any]:
    """Embeds the dev messages and returns the whole result: the distance spreads, the pair tuning (decision F), the
    replay table for each threshold and with none, its spread over other orders, and the chosen threshold
    (decision F2). The test split is never embedded."""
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
    """summary.md: the distance spreads, the pair tuning, and the replay table with the chosen threshold."""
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
    """The command line (see the module docstring). Returns 0, or 1 if the sequences file is missing or Ollama is not
    ready."""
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
