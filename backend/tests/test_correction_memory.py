"""Correction memory, retrieval (§6.7, step 9c decisions C and D): the closest 3 corrections under the distance
threshold reach the prompt as one short line each; a member sees only their own; with the memory off nothing is
retrieved. The embedder is a fixed table and the store computes real cosine distances and applies the scope filter,
as ChromaDB does."""
import math

import pytest

from app.agent.loop import TurnOptions, run_turn
from app.agent.prompts import build_system_prompt
from app.rag.vector_store import scope_filter
from app.services import corrections
from app.settings import Settings

from conftest import TODAY, FakeEmbedder, FakeVectorStore, ctx_for, make_family, make_member
from fake_llm import FakeLLM, respond

FOOD, FUN = "أكل وشرب", "ترفيه"
NEW = "قعدنا بكافيه بالشعلان ب 45 الف"
HEADER = "Past corrections in this family"


class TableEmbedder:
    """Each text has a fixed 2-d direction, so the cosine distance to NEW is known: 1 - cos(angle)."""

    def __init__(self, angles: dict[str, float]) -> None:
        self.angles = {NEW: 0.0, **angles}
        self.calls: list[str] = []

    def embed(self, text: str) -> list[float]:
        self.calls.append(text)
        angle = math.radians(self.angles.get(text, 90.0))
        return [math.cos(angle), math.sin(angle)]


def _matches(metadata: dict, where: dict) -> bool:
    if "$and" in where:
        return all(_matches(metadata, part) for part in where["$and"])
    return all(metadata.get(key) == value for key, value in where.items())


class CosineStore:
    def __init__(self) -> None:
        self.items: dict[tuple[str, str], dict] = {}

    def upsert(self, collection, item_id, embedding, document, metadata) -> None:
        self.items[(collection, item_id)] = {"embedding": embedding, "document": document, "metadata": metadata}

    def delete(self, collection, item_id) -> None:
        self.items.pop((collection, item_id), None)

    def query(self, collection, ctx, embedding, n_results=5, where=None) -> list[dict]:
        scope = scope_filter(ctx)
        hits = []
        for (name, item_id), item in self.items.items():
            if name != collection or not _matches(item["metadata"], scope):
                continue
            other = item["embedding"]
            cosine = sum(a * b for a, b in zip(embedding, other)) / (math.hypot(*embedding) * math.hypot(*other))
            hits.append({"id": item_id, "document": item["document"], "metadata": item["metadata"],
                         "distance": 1 - cosine})
        return sorted(hits, key=lambda h: h["distance"])[:n_results]


def angle_for(distance: float) -> float:
    return math.degrees(math.acos(1 - distance))


def add(session, ctx, message, embedder, store, wrong=FUN, right=FOOD):
    return corrections.record_correction(
        session, family_id=ctx.family_id, member_id=ctx.member_id, message=message,
        wrong_call={"category": wrong, "amount": 30000}, corrected_call={"category": right, "amount": 30000},
        embedder=embedder, vector_store=store)


ON = TurnOptions(corrections_enabled=True, corrections_max_distance=0.3)


def turn(session, ctx, embedder, store, options=ON):
    llm = FakeLLM([respond(content="تمام")])
    result = run_turn(session, ctx, NEW, llm, model="fake", embedder=embedder, vector_store=store, options=options)
    return result, llm.requests[0][0]["content"]


def example_lines(prompt: str) -> list[str]:
    return [line for line in prompt.splitlines() if line.startswith("- «")]


def test_the_closest_three_under_the_threshold_nearest_first(session, manager_ctx):
    distances = {"قهوة بالكافيه": 0.05, "كافيه مع الشباب": 0.10, "نسكافيه وكعك": 0.20, "ارجيلة بالكافيه": 0.25,
                 "سينما": 0.29}
    embedder = TableEmbedder({text: angle_for(d) for text, d in distances.items()})
    store = CosineStore()
    for text in distances:
        add(session, manager_ctx, text, embedder, store)
    result, prompt = turn(session, manager_ctx, embedder, store)
    assert example_lines(prompt) == [f"- «{text}» → category: {FOOD} (not {FUN})"
                                     for text in ("قهوة بالكافيه", "كافيه مع الشباب", "نسكافيه وكعك")]
    assert [round(c["distance"], 2) for c in result.corrections_used] == [0.05, 0.10, 0.20]


def test_corrections_beyond_the_threshold_are_left_out(session, manager_ctx):
    embedder = TableEmbedder({"قهوة بالكافيه": angle_for(0.29), "فاتورة الكهربا": angle_for(0.31)})
    store = CosineStore()
    add(session, manager_ctx, "قهوة بالكافيه", embedder, store)
    add(session, manager_ctx, "فاتورة الكهربا", embedder, store, wrong="متفرقات", right="فواتير")
    result, prompt = turn(session, manager_ctx, embedder, store)
    assert example_lines(prompt) == [f"- «قهوة بالكافيه» → category: {FOOD} (not {FUN})"]
    _, strict = turn(session, manager_ctx, embedder, store,
                     TurnOptions(corrections_enabled=True, corrections_max_distance=0.2))
    assert HEADER not in strict


def test_a_member_sees_only_their_own_corrections(session, family, manager_ctx, member_ctx, other_member_ctx):
    embedder = TableEmbedder({"قهوة أبو سامر": angle_for(0.05), "قهوة أم سامر": angle_for(0.1),
                              "قهوة سامر": angle_for(0.15)})
    store = CosineStore()
    add(session, manager_ctx, "قهوة أبو سامر", embedder, store)
    add(session, member_ctx, "قهوة أم سامر", embedder, store)
    add(session, other_member_ctx, "قهوة سامر", embedder, store)

    _, mine = turn(session, member_ctx, embedder, store)
    assert example_lines(mine) == [f"- «قهوة أم سامر» → category: {FOOD} (not {FUN})"]
    _, everyone = turn(session, manager_ctx, embedder, store)
    assert len(example_lines(everyone)) == 3, "a manager sees the family's corrections"


def test_another_familys_corrections_never_reach_the_prompt(session, manager_ctx):
    stranger = ctx_for(make_member(session, make_family(session), "stranger", "manager"))
    embedder = TableEmbedder({"قهوة عند الجيران": angle_for(0.01)})
    store = CosineStore()
    add(session, stranger, "قهوة عند الجيران", embedder, store)
    _, prompt = turn(session, manager_ctx, embedder, store)
    assert HEADER not in prompt


def test_the_scope_is_checked_again_in_sql_even_if_the_store_ignores_it(session, manager_ctx, member_ctx):
    """FakeVectorStore returns everything; the rows of other members must still be dropped for a member."""
    store = FakeVectorStore()
    add(session, manager_ctx, "قهوة أبو سامر", FakeEmbedder(), store)
    assert corrections.similar_corrections(session, member_ctx, NEW, FakeEmbedder(), store, 0.3) == []
    assert len(corrections.similar_corrections(session, manager_ctx, NEW, FakeEmbedder(), store, 0.3)) == 1


def test_with_the_memory_off_nothing_is_retrieved(session, manager_ctx):
    embedder = TableEmbedder({"قهوة بالكافيه": angle_for(0.05)})
    store = CosineStore()
    add(session, manager_ctx, "قهوة بالكافيه", embedder, store)
    embedder.calls.clear()
    result, prompt = turn(session, manager_ctx, embedder, store, TurnOptions())
    assert HEADER not in prompt and result.corrections_used == []
    assert NEW not in embedder.calls, "the message is not even embedded"
    assert prompt == build_system_prompt(TODAY, "SYP_OLD")


def test_a_failing_store_leaves_the_turn_unharmed(session, manager_ctx):
    class Down(CosineStore):
        def query(self, *args, **kwargs):
            raise ConnectionError("ChromaDB is down")

    result, prompt = turn(session, manager_ctx, TableEmbedder({}), Down())
    assert result.reply == "تمام" and HEADER not in prompt


def test_one_short_line_per_correction(session, manager_ctx):
    row = add(session, manager_ctx, "دفعت 30 الف قهوة", None, None)
    assert corrections.example_line(row) == f"«دفعت 30 الف قهوة» → category: {FOOD} (not {FUN})"
    two = corrections.record_correction(
        session, family_id=manager_ctx.family_id, member_id=manager_ctx.member_id, message="سرفيس 5",
        wrong_call={"category": "بنزين ومواصلات", "amount": 5, "date": "2026-11-04"},
        corrected_call={"category": "بنزين ومواصلات", "amount": 5000, "date": "2026-11-03"})
    assert corrections.example_line(two) == "«سرفيس 5» → amount: 5000 (not 5), date: 2026-11-03 (not 2026-11-04)"


def test_the_application_has_the_memory_on_by_default():
    settings = Settings(_env_file=None)
    assert settings.corrections_enabled is True
    options = TurnOptions.from_settings(settings)
    assert options.corrections_enabled is True
    assert options.corrections_max_distance == settings.corrections_max_distance
    assert TurnOptions().corrections_enabled is False, "a TurnOptions built by hand stays offline"


@pytest.mark.parametrize("value", ["false", "0"])
def test_the_memory_can_be_switched_off(monkeypatch, value):
    monkeypatch.setenv("CORRECTIONS_ENABLED", value)
    assert TurnOptions.from_settings(Settings(_env_file=None)).corrections_enabled is False
