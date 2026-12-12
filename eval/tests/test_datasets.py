"""The frozen evaluation datasets (§9.1, step 8c): labels from the known vocabulary, no overlap with what the agent's
prompt or its developers used, and files that still match manifest.json."""
from datetime import date

import pytest

from eval import DATA_DIR
from eval.datasets import (
    ACCEPTED_OVERLAPS, EVALUATED_COMMIT, EXPENSES, MANIFEST, NUMERIC, TOOL_CASES, case_problems, expense_problems,
    gp1_expenses, overlaps, question_problems, read_jsonl, resolve_date, resolve_month, sha256,
)
from eval.questions import TYPES, load_questions

TODAY = date(2026, 12, 12)  # decision C: a Saturday


def test_every_file_matches_the_manifest():
    import json
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    assert manifest["evaluated_commit"] == EVALUATED_COMMIT and manifest["frozen_on"] == "2026-12-12"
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
    assert read_jsonl(EXPENSES)[:160] == gp1_expenses()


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
