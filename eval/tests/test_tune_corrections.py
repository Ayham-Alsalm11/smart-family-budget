"""Tuning the correction distance threshold on the RQ3 dev split (§6.7, step 9c decision F), on a made-up file and a
fixed embedder: no Ollama, no real data."""
import json
import math

import pytest

from eval import tune_corrections
from eval.tune_corrections import best_threshold, cosine_distance, pairs, scores, tune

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
    assert "Best threshold" in (folder / "summary.md").read_text(encoding="utf-8")


def test_main_refuses_without_the_file(tmp_path):
    assert tune_corrections.main(["--sequences", str(tmp_path / "missing.jsonl")], embedder=object()) == 1
