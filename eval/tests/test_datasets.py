"""The frozen evaluation datasets (§9.1, step 8c): labels from the known vocabulary, no overlap with what the agent's
prompt or its developers used, files that still match manifest.json, and labels version 2 (one category rule).
The RQ3 files (step 9c), frozen later, are checked here too: their counts and that the builder still writes them."""
from datetime import date

import pytest

from eval import DATA_DIR
from eval.datasets import (
    ACCEPTED_OVERLAPS, EVALUATED_COMMIT, EXPENSES, LABEL_CHANGES, LABELS_VERSION, MANIFEST, NUMERIC, TOOL_CASES,
    _locate, case_problems, expense_problems, gp1_expenses, original_labels, overlaps, question_problems, read_jsonl,
    relabel, resolve_date, resolve_month, sha256,
)
from eval.questions import TYPES, load_questions

TODAY = date(2026, 12, 12)  # decision C: a Saturday


def test_every_file_matches_the_manifest():
    import json
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    assert manifest["evaluated_commit"] == EVALUATED_COMMIT and manifest["frozen_on"] == "2026-12-12"
    assert manifest["labels_version"] == LABELS_VERSION == 2
    for name, entry in manifest["files"].items():
        assert sha256(DATA_DIR / name) == entry["sha256"], f"{name} changed after freezing"
        if "items" in entry:
            assert len(read_jsonl(DATA_DIR / name)) == entry["items"]


def test_sizes():
    expenses, cases = read_jsonl(EXPENSES), read_jsonl(TOOL_CASES)
    assert len(expenses) == 260 and len(cases) == 40 and sum(len(c["turns"]) for c in cases) == 55
    assert [e["source"] for e in expenses].count("written") == 160
    assert sorted(q["type"] for q in load_questions(NUMERIC)) == sorted(TYPES * 2)


def test_gp1_sentences_are_taken_unchanged_from_gp1s_own_file():
    """Their texts always; their labels too, once version 2's changes are undone."""
    assert [original_labels(item) for item in read_jsonl(EXPENSES)[:160]] == gp1_expenses()


def test_labels_version_2_is_applied_once_and_recorded():
    items = {item["id"]: item for path in (EXPENSES, TOOL_CASES) for item in read_jsonl(path)}
    changed = {item_id for item_id, item in items.items() if "label_change" in item}
    assert changed == {change[1] for change in LABEL_CHANGES} == {"GP1-E032", "G-E029", "G-E037", "G-E043", "G-C26",
                                                                   "G-C34"}
    for _file, item_id, path, old, new, rule in LABEL_CHANGES:
        node, key = _locate(items[item_id], path)
        assert node[key] == new
        assert {"field": path, "old": old, "new": new, "rule": rule, "date": "2026-12-13"} in items[item_id]["label_change"]


def test_relabel_refuses_a_value_that_is_not_the_expected_old_one():
    item = {"id": "X", "expected": {"category": "صحة"}}
    with pytest.raises(ValueError, match="expected 'صيانة'"):
        relabel(item, [("expenses.jsonl", "X", "expected.category", "صيانة", "فواتير", 1)])
    case = {"id": "Y", "setup": [{"ref": "a", "category": "بنزين ومواصلات"}]}
    relabel(case, [("tool_cases.jsonl", "Y", "setup[ref=a].category", "بنزين ومواصلات", "فواتير", 1)])
    assert case["setup"][0]["category"] == "فواتير" and original_labels(case)["setup"][0]["category"] == "بنزين ومواصلات"


@pytest.mark.parametrize("item", read_jsonl(EXPENSES), ids=lambda item: item["id"])
def test_expense_labels(item):
    assert expense_problems(item) == []


@pytest.mark.parametrize("case", read_jsonl(TOOL_CASES), ids=lambda case: case["id"])
def test_case_labels_and_targets_in_the_setup(case):
    assert case_problems(case) == []


@pytest.mark.parametrize("question", read_jsonl(NUMERIC), ids=lambda question: question["id"])
def test_question_labels(question):
    assert question_problems(question) == []


def test_the_checks_catch_wrong_labels():
    good = read_jsonl(EXPENSES)[0]
    assert expense_problems({**good, "expected": {**good["expected"], "category": "طعام"}}) == ["category"]
    case = {"id": "x", "who": "member", "setup": [{"ref": "a", "member": "member", "amount": 1, "currency": "unspecified",
                                                   "category": "صحة", "date": "days_ago:3"}],
            "turns": [{"text": "امسح", "expect": {"behavior": "execute", "meanings": [{"meaning": "remove", "target": "b"}]}}],
            "unclear_type": "none", "source": "generated_reviewed"}
    assert case_problems(case) == ["turn 1: remove: target 'b' is not in the setup"]


def test_no_item_repeats_the_prompt_example_a_ui_example_or_a_pilot_question():
    """The one accepted overlap is GP1's first sentence, used as a chat-page example; it never reaches the model."""
    assert set(overlaps()) == ACCEPTED_OVERLAPS


def test_relative_labels_against_the_fixed_day():
    assert resolve_date("today", TODAY) == TODAY
    assert resolve_date("days_ago:1", TODAY) == date(2026, 12, 11)
    assert resolve_date("weekday:thursday", TODAY) == date(2026, 12, 10)
    assert resolve_date("weekday:saturday", TODAY) == date(2026, 12, 5), "the day before today, never today"
    assert resolve_month("month:10", TODAY) == "2026-10" and resolve_month("month:12", TODAY) == "2026-12"
    assert resolve_month("last_month", date(2026, 1, 5)) == "2025-12"
    assert resolve_month("month:2", date(2026, 1, 5)) == "2025-02", "the latest month that is not in the future"


# ---------- RQ3 (step 9c, decision E), frozen on 25 December 2026 ----------

def test_the_rq3_files_are_in_the_manifest_with_their_own_agent():
    import json
    from eval.datasets import RQ3_FILES
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    assert set(RQ3_FILES) <= set(manifest["files"])
    assert manifest["rq3_frozen_on"] == "2026-12-25" and manifest["rq3_agent"] == "eval-agent-v2"
    from eval.run_rq3 import RQ3_AGENT
    assert RQ3_AGENT == manifest["rq3_agent"], "the runner checks backend/app against the RQ3 agent"


def test_the_rq3_messages_are_valid_and_16_of_each_habit():
    from collections import Counter
    from eval.build_rq3 import GENERATED_RQ3, HABITS, generated_problems
    generated = read_jsonl(GENERATED_RQ3)
    assert [p for item in generated if (p := generated_problems(item))] == []
    assert Counter(item["kind"] for item in generated) == {kind: 16 for kind in HABITS}
    assert {item["review"] for item in generated} == {"accepted"}
    assert not {item["text"] for item in generated} & {e["text"] for e in read_jsonl(EXPENSES)}


def test_the_builder_still_writes_the_frozen_sequences():
    from collections import Counter
    from eval.build_rq3 import GENERATED_RQ3, SEQUENCES, build
    lines = build(read_jsonl(GENERATED_RQ3), read_jsonl(EXPENSES))
    assert lines == read_jsonl(SEQUENCES)
    counts = Counter((line["split"], line["kind"] == "neutral") for line in lines)
    assert counts == {("dev", False): 16, ("dev", True): 16, ("test", False): 48, ("test", True): 16}
