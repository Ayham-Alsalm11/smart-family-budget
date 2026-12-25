"""Tuning the correction distance threshold on the RQ3 dev split (§6.7, step 9c decisions F and F2), on a made-up file
and a fixed embedder: no Ollama, no real data."""
import json
import math

import pytest

from eval import tune_corrections
from eval.tune_corrections import (REPLAY_THRESHOLDS, best_threshold, choose, cosine_distance, pairs, replay,
                                   replay_order, scores, tune)

KINDS = ("cafe", "school_ride", "guests", "tobacco")


class AngleEmbedder:
    """Each text has a fixed angle in a plane; the distance of two texts is 1 - cos(their angle difference)."""

    def __init__(self, angles):
        self.angles = angles

    def embed(self, text):
        a = math.radians(self.angles[text])
        return [math.cos(a), math.sin(a)]


def items():
    """Messages of one habit lie within 20 degrees; habits are 90 degrees apart; neutral ones at 45 degrees off."""
    rows, angles = [], {}
    for k, kind in enumerate(KINDS):
        for n in range(4):
            text = f"{kind} {n}"
            rows.append({"id": text, "kind": kind, "split": "dev", "text": text})
            angles[text] = 90 * k + 5 * n
    for n in range(2):
        text = f"neutral {n}"
        rows.append({"id": text, "kind": "neutral", "split": "dev", "text": text})
        angles[text] = 45 + 90 * n
    rows.append({"id": "test only", "kind": "cafe", "split": "test", "text": "test only"})
    return rows, AngleEmbedder(angles)


def test_cosine_distance():
    assert cosine_distance([1, 0], [1, 0]) == pytest.approx(0)
    assert cosine_distance([1, 0], [0, 1]) == pytest.approx(1)


def test_pairs_leave_out_two_neutral_messages_and_the_test_split():
    rows, embedder = items()
    result = tune(rows, embedder)
    assert result["dev_messages"] == {"cafe": 4, "guests": 4, "neutral": 2, "school_ride": 4, "tobacco": 4}
    assert result["same_habit"]["pairs"] == 4 * 6
    assert result["two_habits"]["pairs"] == 6 * 16
    assert result["habit_and_neutral"]["pairs"] == 16 * 2


def test_the_best_threshold_separates_the_habits():
    rows, embedder = items()
    best = tune(rows, embedder)["best"]
    # The widest same-habit pair is 15 degrees apart; the nearest negative is a habit and a neutral message, 30 apart.
    assert best["f1"] == 1.0 and (best["fp"], best["fn"]) == (0, 0)
    assert best["exact"] == pytest.approx(1 - math.cos(math.radians(15)))
    assert best["threshold"] >= best["exact"] and best["threshold"] - best["exact"] < 1e-4


def test_a_tie_takes_the_smaller_threshold():
    rows = [{"same": True, "distance": 0.1}, {"same": False, "distance": 0.5}, {"same": False, "distance": 0.6}]
    best = best_threshold(rows)
    assert best["exact"] == 0.1 and best["f1"] == 1.0
    assert scores(rows, 0.55) == {"threshold": 0.55, "tp": 1, "fp": 1, "fn": 0, "precision": 0.5, "recall": 1.0,
                                  "f1": 0.6667}


def test_pairs_mark_same_and_different_habits():
    vectors = {"a": [1, 0], "b": [1, 0.1], "c": [0, 1]}
    rows = pairs([{"id": "a", "kind": "cafe"}, {"id": "b", "kind": "cafe"}, {"id": "c", "kind": "guests"}], vectors)
    assert [(r["a"], r["b"], r["same"]) for r in rows] == [("a", "b", True), ("a", "c", False), ("b", "c", False)]


def test_main_writes_the_summary(tmp_path):
    rows, embedder = items()
    path = tmp_path / "correction_sequences.jsonl"
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    assert tune_corrections.main(["--sequences", str(path), "--out", str(tmp_path)], embedder=embedder) == 0
    [folder] = [p for p in tmp_path.iterdir() if p.is_dir()]
    summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
    assert summary["best"]["f1"] == 1.0 and summary["config"]["distance"].startswith("cosine")
    text = (folder / "summary.md").read_text(encoding="utf-8")
    assert "Best threshold" in text and "Chosen threshold" in text and "| none |" in text


def test_main_refuses_without_the_file(tmp_path):
    assert tune_corrections.main(["--sequences", str(tmp_path / "missing.jsonl")], embedder=object()) == 1


# ---------- decision F2: a replay of the run's retrieval ----------

def test_the_replay_grid_and_order():
    assert REPLAY_THRESHOLDS[0] == 0.4 and REPLAY_THRESHOLDS[-1] == 0.62 and len(REPLAY_THRESHOLDS) == 12
    rows, _ = items()
    dev = [r for r in rows if r["split"] == "dev"]
    assert replay_order(dev, 42) == replay_order(list(reversed(dev)), 42), "the order depends on the seed only"


def test_the_replay_counts_only_earlier_corrections_and_keeps_the_nearest_three():
    vectors = {"c1": [1, 0], "c2": [1, 0.05], "g1": [0.9, 0.44], "n1": [1, 0.02], "c3": [1, 0.03]}
    order = [{"id": i, "kind": k} for i, k in
             (("c1", "cafe"), ("n1", "neutral"), ("g1", "guests"), ("c2", "cafe"), ("c3", "cafe"))]
    row = replay(order, vectors, None)
    # c1 has nothing before it; c2 and c3 each have an earlier cafe correction among their nearest 3.
    assert (row["eligible"], row["reached"]) == (2, 2)
    assert row["neutral_mean"] == 1 and row["neutral_with_any"] == 1, "n1 saw only c1; a neutral step stores nothing"
    tight = replay(order, vectors, 0.002)  # c1–c2 is 0.00125 apart
    assert (tight["reached"], tight["neutral_mean"]) == (2, 1)
    none_kept = replay(order, vectors, 0.0)
    assert (none_kept["reached"], none_kept["neutral_mean"]) == (0, 0)


def test_the_choice_is_the_smallest_threshold_with_the_highest_share():
    table = [{"threshold": 0.4, "reach_rate": 0.5}, {"threshold": 0.44, "reach_rate": 0.75},
             {"threshold": 0.48, "reach_rate": 0.75}, {"threshold": None, "reach_rate": 0.8}]
    assert choose(table)["threshold"] == 0.44, "never the row without a threshold"


def test_tune_reports_the_replay():
    rows, embedder = items()
    result = tune(rows, embedder)
    table = result["replay"]["table"]
    assert [row["threshold"] for row in table] == list(REPLAY_THRESHOLDS) + [None]
    assert all(row["eligible"] == 12 for row in table), "4 steps of each habit: 3 have an earlier one"
    assert result["chosen"]["threshold"] == 0.4 and result["chosen"]["reach_rate"] == 1.0
    assert "test only" not in result["replay"]["order"]
