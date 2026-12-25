"""The RQ3 builder, runner and summary (§9.4, step 9c decision E), on small made-up files, a scripted model and a
cosine store: no Groq, no Ollama, no real data."""
import json

import pytest

from eval import build_rq3, run_rq3
from eval.build_rq3 import HABITS, NEUTRAL, BuildError, build
from eval.rq3_summary import summarise, summary_markdown
from eval.run_rq1 import DailyQuota
from eval.run_rq3 import State, replay, run_sequences, step_order

from app.db.seed import seed_categories
from app.db.session import init_db, make_engine, make_session_factory
from app.llm.client import Attempt, LLMRateLimitError, Usage

from conftest import CosineStore
from fake_llm import call, respond

WORDS = {"cafe": "كافيه", "school_ride": "توصيلة المدرسة", "guests": "ضيوف", "tobacco": "دخان"}
CATEGORIES = ["أكل وشرب", "ترفيه", "صحة", "فواتير", "ملابس", "بنزين ومواصلات"]


def generated(per_kind=4):
    return [{"id": f"RQ3-{kind}-{n}", "text": f"دفعت {n + 1}0 الف {WORDS[kind]} رقم {n}", "kind": kind,
             "amount": (n + 1) * 10000, "currency": "unspecified", "date": "today", "description": WORDS[kind],
             "features": [], "source": "generated_reviewed"} for kind in HABITS for n in range(per_kind)]


def expenses(count=24):
    items = [{"id": f"X-{n:03d}", "text": f"اشتريت غرض {n} بـ {n + 1}000", "source": "written",
              "expected": {"amount": (n + 1) * 1000, "currency": "unspecified", "category": CATEGORIES[n % 6],
                           "date": "today"}} for n in range(count)]
    items.append({"id": "X-CAFE", "text": "دفعت حق الكافيه 3000", "source": "written",
                  "expected": {"amount": 3000, "currency": "unspecified", "category": "ترفيه", "date": "today"}})
    return items


SMALL = {"per_kind": 4, "dev_per_kind": 1, "neutral_test": 4, "neutral_dev": 2}


# ---------- the builder ----------

def test_the_split_the_labels_and_the_neutral_messages():
    lines = build(generated(), expenses(), **SMALL)
    habit_test = [l for l in lines if l["split"] == "test" and l["kind"] != NEUTRAL]
    assert len(habit_test) == 12 and len([l for l in lines if l["split"] == "dev" and l["kind"] != NEUTRAL]) == 4
    cafe = next(l for l in lines if l["kind"] == "cafe")
    assert (cafe["expected"]["category"], cafe["common_category"]) == ("أكل وشرب", "ترفيه")
    neutral = [l for l in lines if l["kind"] == NEUTRAL]
    assert len(neutral) == 6 and {l["split"] for l in neutral} == {"dev", "test"}
    assert "X-CAFE" not in {l["id"] for l in neutral}, "never a message about a habit"
    assert len({l["id"] for l in neutral}) == 6, "dev and test neutral messages are different ones"
    assert all(l["common_category"] == l["expected"]["category"] for l in neutral)


def test_the_neutral_messages_include_food_and_entertainment():
    lines = build(generated(), expenses(), per_kind=4, dev_per_kind=1, neutral_test=12, neutral_dev=2)
    test = [l["expected"]["category"] for l in lines if l["kind"] == NEUTRAL and l["split"] == "test"]
    assert test.count("أكل وشرب") == 4 and test.count("ترفيه") == 4 and len(test) == 12


def test_the_build_is_the_same_every_time():
    assert build(generated(), expenses(), **SMALL) == build(generated(), expenses(), **SMALL)
    assert build(generated(), expenses(), **SMALL) != build(generated(), expenses(), **SMALL, seed=1)


@pytest.mark.parametrize("change, message", [
    (lambda items: items.pop(), "expected 4"),
    (lambda items: items[0].update(kind="gym"), "invalid"),
    (lambda items: items[0].update(currency="euro"), "invalid"),
    (lambda items: items[0].update(date="days_ago:30"), "invalid"),
    (lambda items: items[1].update(id=items[0]["id"]), "unique"),
    (lambda items: items[0].pop("source"), "invalid"),
])
def test_wrong_generated_items_are_refused(change, message):
    items = generated()
    change(items)
    with pytest.raises(BuildError, match=message):
        build(items, expenses(), **SMALL)


@pytest.mark.parametrize("text, habit", [
    ("سهره بالقهوى مع الشباب", True), ("دفعت حق الكافيه", True), ("قسط المدرسة", True), ("اجونا ضيوف", True),
    ("كروز دخان", True), ("ارجيلة", True), ("دفعت 5000 بنزين", False), ("خضرا بـ 3000", False),
])
def test_habit_words(text, habit):
    assert build_rq3._has_habit_word(text) is habit


def test_the_file_is_written_once_with_lf(tmp_path, monkeypatch):
    source, out = tmp_path / "rq3_generated.jsonl", tmp_path / "correction_sequences.jsonl"
    source.write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in generated(16)), encoding="utf-8")
    monkeypatch.setattr(build_rq3, "read_jsonl", lambda path: expenses(60) if path == build_rq3.EXPENSES else
                        [json.loads(line) for line in source.read_text(encoding="utf-8").splitlines()])
    assert build_rq3.main(["--generated", str(source), "--out", str(out)]) == 0
    assert b"\r\n" not in out.read_bytes() and len(out.read_text(encoding="utf-8").splitlines()) == 96
    assert build_rq3.main(["--generated", str(source), "--out", str(out)]) == 1, "never built twice"


# ---------- the runner ----------

class HabitLLM:
    """Answers the shared rule's category, unless the prompt has an example line with this message's habit word,
    and then the family's: a model that learns only from the correction memory."""

    def __init__(self, lines, fail_at=None):
        self.by_text = {l["text"]: l for l in lines}
        self.requests = []
        self.fail_at = fail_at

    def chat(self, model, messages, tools=None, *, on_attempt=None, **_):
        self.requests.append(messages)
        if self.fail_at is not None and len(self.requests) == self.fail_at:
            raise LLMRateLimitError("tokens per day", 429, 3600)
        line = self.by_text[messages[1]["content"]]
        examples = [e for e in messages[0]["content"].splitlines() if e.startswith("- «")]
        word = WORDS.get(line["kind"])
        learned = word and any(word in e for e in examples)
        category = line["expected"]["category"] if learned or line["kind"] == NEUTRAL else line["common_category"]
        response = respond(call("add_expense", amount=line["expected"]["amount"], category=category))
        if on_attempt:
            on_attempt(Attempt(model, 1, "ok", 200, 5, Usage(100, 20, 5)))
        return response


class KindEmbedder:
    """Messages of one habit point the same way; any other message points elsewhere."""

    def embed(self, text):
        vector = [1.0 if word in text else 0.0 for word in WORDS.values()]
        return vector + [0.0 if any(vector) else 1.0]


def new_state(tmp_path, seeds=(42,)):
    engine = make_engine(f"sqlite:///{(tmp_path / f'rq3_{len(list(tmp_path.iterdir()))}.db').as_posix()}")
    init_db(engine)
    session = make_session_factory(engine)()
    seed_categories(session)
    return State(session, CosineStore(), KindEmbedder(), list(seeds))


CONFIG = {"seeds": [42], "model_id": "fake", "max_distance": 0.3, "limit": None}


def run(tmp_path, lines, llm, config=CONFIG):
    path = tmp_path / "items.jsonl"
    state = new_state(tmp_path, config["seeds"])
    replay(state, run_rq3.read_items(path))
    run_sequences(lines, config, state, llm, path)
    return run_rq3.read_items(path)


def test_the_memory_teaches_the_habits_and_off_does_not(tmp_path):
    lines = build(generated(), expenses(), **SMALL)
    rows = run(tmp_path, lines, HabitLLM(lines))
    assert len(rows) == 2 * 16, "12 habit and 4 neutral test steps, in both conditions"
    off = [r for r in rows if r["condition"] == "off"]
    on = [r for r in rows if r["condition"] == "on"]
    assert [r["id"] for r in off] == [r["id"] for r in on] == [l["id"] for l in step_order(lines, 42)]
    assert all(not r["category_ok"] for r in off if r["kind"] != NEUTRAL), "off never learns"
    assert sum(1 for r in on if r["correction"]) == 4, "on: one correction per habit, at its first appearance"
    assert all(r["category_ok"] for r in on if r["phase"] == "after")
    assert all(r["retrieved"] and {e["kind"] for e in r["retrieved"]} == {r["kind"]}
               for r in on if r["phase"] == "after")
    assert all(not r["retrieved"] for r in off), "off retrieves nothing"
    correction = next(r for r in off if r["correction"])["correction"]
    assert correction["corrected_call"] == {**correction["wrong_call"], "category": correction["corrected_call"]["category"]}
    assert correction["wrong_call"]["category"] != correction["corrected_call"]["category"], "only the category"


def test_the_summary_and_the_paired_comparison(tmp_path):
    lines = build(generated(), expenses(), **SMALL)
    config = {**CONFIG, "run_id": "rq3_test", "model_id": "fake", "reasoning_effort": "low", "today": "2026-12-12",
              "k": 3}
    summary = summarise(run(tmp_path, lines, HabitLLM(lines)), config)
    off, on = summary["conditions"]["off"], summary["conditions"]["on"]
    assert off["habit_after_first_correction"] == {"steps": 8, "errors": 8, "error_rate": 1.0}
    assert on["habit_after_first_correction"] == {"steps": 8, "errors": 0, "error_rate": 0.0}
    assert on["habit_before_first_correction"]["errors"] == 4 and on["corrections"] == 4 and off["corrections"] == 12
    assert off["neutral"]["errors"] == on["neutral"]["errors"] == 0
    assert on["retrieval"]["same_kind_share"] == 1.0 and on["retrieval"]["examples_on_neutral_messages"] == 0
    assert summary["comparison"]["pairs"] == 8 and summary["comparison"]["first_only"] == 8
    assert summary["comparison"]["p_value"] == pytest.approx(0.0078, abs=1e-4)
    text = summary_markdown(config, summary)
    assert "Habit errors after the first correction of their kind" in text and "| 8 | 1.0 | 8 | 0 |" in text


def test_a_message_without_an_add_expense_is_corrected_from_its_labels(tmp_path):
    lines = build(generated(), expenses(), **SMALL)

    class Asks(HabitLLM):
        def chat(self, model, messages, tools=None, *, on_attempt=None, **_):
            return respond(call("ask_clarification", question="شو هاد؟", missing_fields=["category"]))

    rows = run(tmp_path, lines, Asks(lines), {**CONFIG, "limit": 1})
    first = rows[0]
    assert first["outcome"] == "wrong_tool" and first["correction"]["wrong_call"] == {"tool": "ask_clarification"}
    assert first["correction"]["corrected_call"]["category"] == first["expected"]["category"]
    assert first["correction"]["corrected_call"]["date"] == "2026-12-12"


def test_the_daily_quota_stops_cleanly_and_resume_rebuilds_the_memory(tmp_path):
    lines = build(generated(), expenses(), **SMALL)
    with pytest.raises(DailyQuota):
        run(tmp_path, lines, HabitLLM(lines, fail_at=13))
    assert len(run_rq3.read_items(tmp_path / "items.jsonl")) == 12, "the step that hit the limit is not written"
    rows = run(tmp_path, lines, HabitLLM(lines))
    assert len(rows) == 32 and len({(r["position"], r["condition"]) for r in rows}) == 32
    on = [r for r in rows if r["condition"] == "on"]
    assert sum(1 for r in on if r["correction"]) == 4, "the corrections before the stop were replayed"
    assert all(r["category_ok"] for r in on if r["phase"] == "after")


def test_two_seeds_are_two_orders_kept_apart(tmp_path):
    lines = build(generated(), expenses(), **SMALL)
    rows = run(tmp_path, lines, HabitLLM(lines), {**CONFIG, "seeds": [42, 7]})
    assert len(rows) == 64
    for seed in (42, 7):
        on = [r for r in rows if r["seed"] == seed and r["condition"] == "on"]
        assert sum(1 for r in on if r["correction"]) == 4, "a seed's corrections never reach the other"
    assert step_order(lines, 42) != step_order(lines, 7)
