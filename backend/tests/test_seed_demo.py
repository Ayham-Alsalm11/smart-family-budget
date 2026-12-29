"""العائلة التجريبية للعرض (scripts/seed_demo.py، الخطوة 10b) على قاعدة بيانات مؤقتة وبخدمات بحث وهمية.

أهم ما يُختبر: --reset يحذف العائلة التجريبية وحدها، وكلمات السر لا تُطبع، والتنبيه يظهر في أي يوم من الشهر.
"""
from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import event, func, select

from app.db.categories import CATEGORY_NAMES
from app.db.models import Budget, Correction, Expense, Family, LlmCall, Member, Message, PendingAction, ToolLog, utcnow
from app.db.session import init_db, make_engine, make_session_factory
from app.services import accounts, budgets, goals
from app.services.expenses import add_expense
from app.settings import Settings
from scripts import seed_demo

from conftest import FakeEmbedder, FakeVectorStore, ctx_for, make_family, make_member

TODAY = date(2026, 12, 29)
MANAGER_PASSWORD, MEMBER_PASSWORD = "manager-pass-1", "member-pass-1"


class ReadyEmbedder(FakeEmbedder):
    def status(self) -> dict:
        return {"ok": True}


def fast_engine(url: str):
    """محرك لا ينتظر القرص بعد كل commit (للعائلة نحو 100 منها): قاعدة الاختبار مؤقتة، فلا يهم ضياعها إذا انقطعت
    الكهرباء.
    """
    engine = make_engine(url)
    event.listen(engine, "connect", lambda connection, _record: connection.execute("PRAGMA synchronous=OFF").close())
    return engine


@pytest.fixture
def store() -> FakeVectorStore:
    return FakeVectorStore()


@pytest.fixture
def run(tmp_path, monkeypatch, store):
    """تشغّل main() على قاعدة مؤقتة، وChromaDB وOllama الوهميان يعملان."""
    url = f"sqlite:///{(tmp_path / 'demo.db').as_posix()}"
    monkeypatch.setattr(seed_demo, "get_settings",
                        lambda: Settings(_env_file=None, database_url=url, agent_today=TODAY))
    monkeypatch.setattr(seed_demo, "make_engine", fast_engine)
    monkeypatch.setattr(seed_demo, "connect_store", lambda _settings: store)
    monkeypatch.setattr(seed_demo.OllamaEmbedder, "from_settings", lambda _settings: ReadyEmbedder())
    monkeypatch.setenv(seed_demo.MANAGER_VARIABLE, MANAGER_PASSWORD)
    monkeypatch.setenv(seed_demo.MEMBER_VARIABLE, MEMBER_PASSWORD)
    return lambda *argv: seed_demo.main(list(argv))


@pytest.fixture
def db(tmp_path):
    engine = fast_engine(f"sqlite:///{(tmp_path / 'demo.db').as_posix()}")
    init_db(engine)
    with make_session_factory(engine)() as session:
        yield session
    engine.dispose()


def members(db) -> dict[str, Member]:
    return {m.username: m for m in db.scalars(select(Member))}


def snapshot(db, family_id: int) -> list[tuple]:
    db.expire_all()
    return [(e.expense_date, e.amount, e.currency, e.category_id, e.description) for e in db.scalars(
        select(Expense).where(Expense.family_id == family_id).order_by(Expense.id))]


def test_creates_a_complete_family(run, db, store, capsys):
    assert run() == 0
    people = members(db)
    manager, member = people["demo_abu_samer"], people["demo_um_samer"]
    assert (manager.role, member.role) == ("manager", "member")
    family = db.get(Family, manager.family_id)
    assert (family.name, family.monthly_income) == ("عائلة أبو سامر", Decimal(5_000_000))

    rows = db.scalars(select(Expense)).all()
    assert {r.category.name_ar for r in rows} == set(CATEGORY_NAMES), "all 12 categories"
    assert {r.currency for r in rows} == {"SYP_OLD", "SYP_NEW", "USD"}
    assert {r.member_id for r in rows} == {manager.id, member.id}
    assert min(r.expense_date for r in rows) >= date(2026, 9, 30) and max(r.expense_date for r in rows) <= TODAY
    assert not any(r.created_by_agent for r in rows)
    assert db.scalar(select(func.count()).select_from(Message)) == 0, "no fake conversation"

    goal = goals.check_goals(db, ctx_for(manager, TODAY))["goals"][0]
    assert goal["name"] == "لابتوب لسامر" and goal["saved"] == 750_000 and not goal["reached"]
    assert len(store.items) == len(rows) and all(r.embedded_at for r in rows)

    for username, password in (("demo_abu_samer", MANAGER_PASSWORD), ("demo_um_samer", MEMBER_PASSWORD)):
        assert accounts.login(db, username, password).username == username
    output = "".join(capsys.readouterr())
    assert "demo_abu_samer" in output and MANAGER_PASSWORD not in output and MEMBER_PASSWORD not in output


@pytest.mark.parametrize("today", [date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 29), date(2027, 1, 23),
                                   date(2027, 2, 28), date(2027, 3, 31)])
def test_one_alert_on_any_day(db, today):
    seed_demo.seed_categories(db)
    family = seed_demo.create_demo(db, MANAGER_PASSWORD, MEMBER_PASSWORD, today)
    ctx = ctx_for(members(db)["demo_abu_samer"], today)
    alerts = budgets.budget_alerts(budgets.check_budget(db, ctx)["categories"])
    assert [(a["category"], a["status"], a["percent_used"]) for a in alerts] == [("أكل وشرب", "warning", 90)]
    dates = [row[0] for row in snapshot(db, family.id)]
    start, _ = seed_demo.window(today)
    assert start <= min(dates) and max(dates) <= today and today - start <= timedelta(days=92)
    names = {r.category.name_ar for r in db.scalars(select(Expense))}
    assert names == set(CATEGORY_NAMES)


def test_stops_when_the_family_exists(run, db, capsys):
    assert run() == 0
    family_id = members(db)["demo_abu_samer"].family_id
    before = snapshot(db, family_id)
    assert run() == 1
    assert "--reset" in capsys.readouterr().err
    assert snapshot(db, family_id) == before


def test_reset_deletes_only_the_demo_family(run, db, store):
    seed_demo.seed_categories(db)
    # عائلة حقيقية تحمل الاسم نفسه: لا يجوز أن تُمس
    real = make_family(db)
    real.name = seed_demo.FAMILY_NAME
    owner = make_member(db, real, "real_manager", "manager")
    embedder = FakeEmbedder()
    kept = add_expense(db, ctx_for(owner, TODAY), amount=7000, category="صحة", description="دوا", embedder=embedder,
                       vector_store=store)
    budgets.set_budget(db, ctx_for(owner, TODAY), category="صحة", amount=9000)
    assert run() == 0

    demo = members(db)["demo_abu_samer"]
    expenses = snapshot(db, demo.family_id)
    # أسطر يتركها استعمال التطبيق في كل الجداول التابعة، ويجب أن يحذفها --reset بلا خطأ مفتاح أجنبي
    message = Message(family_id=demo.family_id, member_id=demo.id, role="user", content="امسحه")
    db.add(message)
    db.flush()
    db.add_all([
        PendingAction(family_id=demo.family_id, member_id=demo.id, message_id=message.id, tool_name="delete_expense",
                      arguments={}, expires_at=utcnow()),
        ToolLog(family_id=demo.family_id, member_id=demo.id, message_id=message.id, step=1, tool_name="x", status="ok"),
        LlmCall(message_id=message.id, model="m", step=1, attempt=1, status="ok"),
        Correction(family_id=demo.family_id, member_id=demo.id, message="م", wrong_call={}, corrected_call={}),
    ])
    db.commit()
    store.upsert("corrections", "1", [1.0], "م", {"family_id": demo.family_id})

    assert run("--reset") == 0
    db.expire_all()
    assert snapshot(db, members(db)["demo_abu_samer"].family_id) == expenses, "the same seed gives the same expenses"
    for table in (Message, PendingAction, ToolLog, LlmCall, Correction):
        assert db.scalar(select(func.count()).select_from(table)) == 0
    assert ("corrections", "1") not in store.items
    assert db.get(Family, real.id).name == seed_demo.FAMILY_NAME and "real_manager" in members(db)
    assert [e.id for e in db.scalars(select(Expense).where(Expense.family_id == real.id))] == [kept["id"]]
    assert db.scalar(select(func.count()).select_from(Budget).where(Budget.family_id == real.id)) == 1
    assert ("expenses", str(kept["id"])) in store.items
    assert db.scalar(select(func.count()).select_from(Family)) == 2


def test_reset_refuses_a_family_that_is_not_the_demo(run, db, capsys):
    real = make_family(db)  # اسمها «عائلة اختبار»
    make_member(db, real, seed_demo.MANAGER_USERNAME, "manager")
    assert run("--reset") == 1
    assert "nothing was changed" in capsys.readouterr().err
    db.expire_all()
    assert db.get(Family, real.id) is not None


@pytest.mark.parametrize("password", ["", "short"])
def test_stops_on_a_bad_password_before_deleting(run, db, monkeypatch, capsys, password):
    assert run() == 0
    monkeypatch.setenv(seed_demo.MEMBER_VARIABLE, password)
    assert run("--reset") == 1
    err = capsys.readouterr().err
    assert seed_demo.MEMBER_VARIABLE in err and (not password or password not in err)
    assert "demo_abu_samer" in members(db)


def test_goes_on_without_chromadb(run, db, monkeypatch, capsys):
    monkeypatch.setattr(seed_demo, "connect_store", lambda _settings: None)
    assert run() == 0
    assert "not indexed" in capsys.readouterr().out
    assert db.scalar(select(func.count()).select_from(Expense)) > 0
