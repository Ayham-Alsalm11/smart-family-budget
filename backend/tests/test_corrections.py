"""Correction memory, recording (§6.7, step 9c decision B): an edit of an expense the agent created is a correction,
through chat after «اي» and through PATCH alike; other edits are not."""
import pytest
from sqlalchemy import select

from app.agent.loop import run_turn
from app.db.models import Correction, Expense
from app.services import corrections, expenses

from api_support import make_api, register
from conftest import FakeEmbedder, FakeVectorStore
from fake_llm import FakeLLM, call, respond

FOOD = "أكل وشرب"
FUN = "ترفيه"
MESSAGE = "دفعت 30 الف قهوة مع الشباب بالكافيه"


def agent_expense(session, ctx, **extra) -> dict:
    """An expense as the agent's add_expense records it: created_by_agent, with the user's message."""
    values = {"amount": 30000, "category": FUN, "description": "قهوة", "source_text": MESSAGE,
              "created_by_agent": True, **extra}
    return expenses.add_expense(session, ctx, **values)


def stored(session) -> list[Correction]:
    return list(session.scalars(select(Correction).order_by(Correction.id)))


def stored_expense_id(session) -> int:
    return session.scalar(select(Expense.id).order_by(Expense.id.desc()).limit(1))


def test_chat_edit_after_yes_records_a_correction(session, manager_ctx):
    embedder, store = FakeEmbedder(), FakeVectorStore()
    run_turn(session, manager_ctx, MESSAGE, FakeLLM([
        respond(call("add_expense", amount=30000, category=FUN, description="قهوة")), respond(content="تم")]),
        model="fake", embedder=embedder, vector_store=store)
    expense_id = stored_expense_id(session)
    preview = run_turn(session, manager_ctx, "غيّر فئته لأكل وشرب", FakeLLM([
        respond(call("edit_expense", expense_id=expense_id, changes={"category": FOOD}))]),
        model="fake", embedder=embedder, vector_store=store)
    assert preview.ended_by == "confirmation" and stored(session) == []  # a preview changes nothing

    done = run_turn(session, manager_ctx, "اي", FakeLLM([]), model="fake", embedder=embedder, vector_store=store)
    assert done.ended_by == "confirmed"
    [row] = stored(session)
    assert row.message == MESSAGE
    assert row.family_id == manager_ctx.family_id and row.member_id == manager_ctx.member_id
    assert row.wrong_call == {"category": FUN, "amount": 30000, "currency": "SYP_OLD", "date": "2026-11-04"}
    assert row.corrected_call == {**row.wrong_call, "category": FOOD}
    vector = store.items[("corrections", str(row.id))]
    assert vector["document"] == MESSAGE
    assert vector["metadata"] == {"correction_id": row.id, "family_id": manager_ctx.family_id,
                                  "member_id": manager_ctx.member_id, "category": FOOD, "wrong_category": FUN}


def test_patch_of_an_agent_expense_records_a_correction(tmp_path, monkeypatch):
    with make_api(tmp_path, monkeypatch) as api:
        manager = register(api, "manager_a")
        with api.app.state.session_factory() as session:
            expense_id = agent_expense(session, manager.ctx)["id"]
        response = api.patch(f"/expenses/{expense_id}", json={"amount": 35000, "date": "2026-11-03"},
                             headers=manager.headers)
        assert response.status_code == 200, response.text
        with api.app.state.session_factory() as session:
            [row] = stored(session)
            assert row.message == MESSAGE
            assert (row.wrong_call["amount"], row.corrected_call["amount"]) == (30000, 35000)
            assert (row.wrong_call["date"], row.corrected_call["date"]) == ("2026-11-04", "2026-11-03")
            assert row.corrected_call["category"] == FUN
        assert ("corrections", str(row.id)) in api.store.items


def test_an_expense_the_agent_did_not_create_is_not_a_correction(tmp_path, monkeypatch):
    with make_api(tmp_path, monkeypatch) as api:
        manager = register(api, "manager_a")
        with api.app.state.session_factory() as session:
            expense_id = agent_expense(session, manager.ctx, created_by_agent=False)["id"]
        assert api.patch(f"/expenses/{expense_id}", json={"category": FOOD}, headers=manager.headers).status_code == 200
        with api.app.state.session_factory() as session:
            assert stored(session) == []
        assert not [key for key in api.store.items if key[0] == "corrections"]


@pytest.mark.parametrize("changes", [{"description": "قهوة وكعك"}, {"category": FUN}, {"amount": 30000}])
def test_no_decisive_change_is_not_a_correction(session, manager_ctx, changes):
    """A new description alone, or a field set to the value it already had."""
    expense = agent_expense(session, manager_ctx)
    expenses.update_expense(session, manager_ctx, expense["id"], changes, FakeEmbedder(), FakeVectorStore())
    assert stored(session) == []


def test_an_agent_expense_without_its_message_is_not_a_correction(session, manager_ctx):
    """Nothing to retrieve it by later."""
    expense = agent_expense(session, manager_ctx, source_text="")
    expenses.update_expense(session, manager_ctx, expense["id"], {"category": FOOD})
    assert stored(session) == []


def test_the_message_belongs_to_its_author_when_a_manager_corrects_it(session, manager_ctx, member_ctx):
    expense = agent_expense(session, member_ctx)
    expenses.update_expense(session, manager_ctx, expense["id"], {"category": FOOD})
    [row] = stored(session)
    assert row.member_id == member_ctx.member_id


def test_a_failed_embedding_keeps_the_correction_and_the_edit(session, manager_ctx, caplog):
    class Down:
        def embed(self, text):
            raise RuntimeError("Ollama is down")

    expense = agent_expense(session, manager_ctx)
    result = expenses.update_expense(session, manager_ctx, expense["id"], {"category": FOOD}, Down(), FakeVectorStore())
    assert result["category"] == FOOD
    assert len(stored(session)) == 1
    assert "embedding of correction" in caplog.text


def test_record_correction_is_the_one_function_for_every_path(session, manager_ctx):
    """The RQ3 runner records its simulated corrections through it, without an expense."""
    store = FakeVectorStore()
    row = corrections.record_correction(
        session, family_id=manager_ctx.family_id, member_id=manager_ctx.member_id, message="قهوة بالكافيه",
        wrong_call={"category": FUN, "amount": 5000.0}, corrected_call={"category": FOOD, "amount": 5000.0},
        embedder=FakeEmbedder(), vector_store=store)
    assert row.id and store.items[("corrections", str(row.id))]["metadata"]["category"] == FOOD
    assert corrections.example_line(row) == f"«قهوة بالكافيه» → category: {FOOD} (not {FUN})"
