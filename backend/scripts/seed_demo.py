"""Create the seeded demo family for presentations (step 10b).

السطر الأول بالإنكليزية لأنه وصف الأمر في --help (يُقرأ من __doc__).

ينشئ «عائلة أبو سامر» في قاعدة بيانات التطوير: مسؤول وعضو (§5)، ومصاريف في الفئات الـ 12 على ثلاثة أشهر تنتهي اليوم،
وحدود ميزانية أحدها قريب من نهايته (§4)، وهدف ادخار (§7.2). لا يكتب أي رسالة محادثة، ولا يستدعي Groq.

    cd backend
    $env:DEMO_MANAGER_PASSWORD = "..."        (PowerShell، وكلمة السر 8 أحرف على الأقل)
    $env:DEMO_MEMBER_PASSWORD = "..."
    .venv\\Scripts\\python -m scripts.seed_demo            # يتوقف إذا كانت العائلة موجودة
    .venv\\Scripts\\python -m scripts.seed_demo --reset    # يحذف العائلة التجريبية وحدها، ثم ينشئها من جديد

تأتي كلمتا السر من متغيرات البيئة فقط، ولا تُطبعان ولا تُكتبان في أي ملف. البذرة (seed) ثابتة، فاليوم نفسه يعطي
المصاريف نفسها. وإذا كان Ollama وChromaDB يعملان تُفهرس المصاريف للبحث بالمعنى، وإلا يقول السكربت ذلك ويتابع.

لماذا سكربت جديد وليس app.db.seed؟ لأن اختبارات ذلك الملف وقياسات §13 مبنية على عائلته كما هي (ليرة قديمة فقط، وبلا
حدود ولا أهداف).
"""
import argparse
import os
import random
import sys
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, NamedTuple

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.agent.context import ToolContext
from app.auth.passwords import validate_password
from app.db.models import (
    Budget, Correction, Expense, Family, Invite, LlmCall, Member, Message, PendingAction, SavingsGoal, ToolLog,
)
from app.db.seed import seed_categories
from app.db.session import init_db, make_engine, make_session_factory
from app.rag.embeddings import OllamaEmbedder
from app.rag.vector_store import ChromaVectorStore
from app.services import accounts, budgets, goals
from app.services.errors import ValidationError
from app.services.expenses import add_expense, reindex_missing
from app.services.periods import month_period, shift_month
from app.settings import get_settings

FAMILY_NAME = "عائلة أبو سامر"
MANAGER_NAME, MANAGER_USERNAME = "أبو سامر", "demo_abu_samer"
MEMBER_NAME, MEMBER_USERNAME = "أم سامر", "demo_um_samer"
MANAGER_VARIABLE, MEMBER_VARIABLE = "DEMO_MANAGER_PASSWORD", "DEMO_MEMBER_PASSWORD"

INCOME = Decimal("5000000")  # ليرات قديمة، شهرياً
USD_RATE = Decimal("120")  # ليرات جديدة لكل دولار: قيمة للعرض مثل قيمة التقييم (§9.4)، وليست سعر السوق
RNG_SEED = 42
MONTHS = 3

# حدود شهرية بالليرة القديمة. الفئات الأخرى تأخذ حدها من نسبة الدخل (§4).
LIMITS = {"أكل وشرب": 1_000_000, "بنزين ومواصلات": 600_000, "ملابس": 300_000, "ترفيه": 250_000, "ادخار": 400_000}

# الفئة القريبة من حدها: تُكمَّل مصاريفها في الشهر الحالي إلى هذه النسبة، فيظهر تنبيه (من 80 % إلى أقل من 100 %) في
# أي يوم من الشهر جرى العرض.
ALERT_CATEGORY = "أكل وشرب"
ALERT_PERCENT = 90
STOCK_UP = "مونة الشهر من سوق الجملة"

GOAL_NAME = "لابتوب لسامر"
GOAL_TARGET = 1_500_000
GOAL_MONTHS = 5  # الموعد النهائي: آخر يوم من الشهر الخامس بعد الحالي


class Plan(NamedTuple):
    """نوع من المصاريف يتكرر كل شهر: كم مرة، ومن يدفعه، ومجال مبلغه بعملته."""
    category: str
    who: str  # manager أو member أو any
    times: int
    currency: str
    low: int
    high: int
    step: int
    descriptions: tuple[str, ...]
    day: int | None = None  # يوم ثابت في الشهر، أو None ليوم عشوائي


# المجالات محسوبة حتى يبقى مجموع كل فئة في الشهر تحت 80 % من حدها، فلا يظهر إلا تنبيه ALERT_CATEGORY.
PLANS = (
    Plan("إيجار", "manager", 1, "SYP_OLD", 900_000, 900_000, 1, ("أجار البيت",), day=1),
    Plan("ادخار", "manager", 1, "SYP_OLD", 250_000, 250_000, 1, ("حطينا جنب للابتوب",), day=2),
    Plan("أكل وشرب", "any", 10, "SYP_OLD", 30_000, 75_000, 1_000, (
        "خضرا من سوق الهال", "لحمة من عند اللحام", "خبز وحليب وجبنة", "أغراض من البقالية", "فواكه للبيت",
        "سندويشات فلافل للعيلة", "غدا شاورما")),
    Plan("بنزين ومواصلات", "manager", 3, "SYP_OLD", 30_000, 60_000, 5_000, ("تعبئة بنزين للسيارة", "تكسي عالشغل")),
    Plan("بنزين ومواصلات", "member", 2, "SYP_NEW", 100, 300, 25, ("سرفيس للجامعة", "تكسي من السوق")),
    Plan("فواتير", "manager", 1, "SYP_OLD", 60_000, 90_000, 5_000, ("فاتورة الكهربا",)),
    Plan("فواتير", "manager", 1, "USD", 8, 8, 1, ("اشتراك النت الشهري",)),
    Plan("فواتير", "member", 1, "SYP_NEW", 250, 450, 50, ("تعبئة رصيد موبايل",)),
    Plan("صحة", "member", 2, "SYP_OLD", 30_000, 90_000, 5_000, (
        "كشفية دكتور الأطفال", "دوا من الصيدلية", "تحاليل بالمخبر")),
    Plan("تعليم", "member", 2, "SYP_OLD", 40_000, 90_000, 5_000, ("قرطاسية المدرسة", "كتب لسامر", "قسط دورة الإنكليزي")),
    Plan("ملابس", "member", 1, "USD", 10, 18, 1, ("جاكيت شتوي", "حذاء لسامر", "تياب للولاد")),
    Plan("ترفيه", "any", 2, "SYP_NEW", 400, 900, 50, ("قعدة بالكافيه", "سينما مع الولاد", "نزهة عالغوطة")),
    Plan("هدايا ومناسبات", "any", 1, "SYP_OLD", 40_000, 75_000, 5_000, ("هدية عيد ميلاد", "هدية خطوبة")),
    Plan("صيانة", "manager", 1, "SYP_OLD", 30_000, 75_000, 5_000, ("تصليح الغسالة", "أجرة السباك", "تبديل قفل الباب")),
    Plan("متفرقات", "any", 2, "SYP_NEW", 50, 180, 10, ("أغراض متفرقة للبيت", "صورة وتصديق أوراق")),
)


class DemoError(Exception):
    """لا يمكن إنشاء العائلة التجريبية أو حذفها كما طُلب. الرسالة تقول السبب."""


def read_passwords() -> tuple[str, str]:
    """كلمتا السر من البيئة، بعد فحصهما بقواعد التطبيق (§5). ترمي DemoError باسم المتغير فقط، لا بقيمته."""
    values = []
    for variable in (MANAGER_VARIABLE, MEMBER_VARIABLE):
        password = os.environ.get(variable, "")
        if not password:
            raise DemoError(f"set the environment variable {variable} first")
        try:
            validate_password(password)
        except ValidationError as exc:
            raise DemoError(f"{variable} breaks the password rules: {exc}") from None
        values.append(password)
    return values[0], values[1]


def find_demo(session: Session) -> Family | None:
    """العائلة التجريبية، ويحددها اسم المستخدم الثابت لا اسم العائلة، لأن عائلة حقيقية قد تحمل الاسم نفسه.

    ترمي DemoError إذا كان أحد اسمي المستخدم في عائلة لا تبدو تجريبية: لا يجوز أن يحذف --reset عائلة حقيقية.
    """
    members = session.scalars(select(Member).where(Member.username.in_((MANAGER_USERNAME, MEMBER_USERNAME)))).all()
    if not members:
        return None
    families = {m.family_id for m in members}
    family = session.get(Family, members[0].family_id)
    if len(families) > 1 or family.name != FAMILY_NAME:
        raise DemoError(f"the usernames {MANAGER_USERNAME} / {MEMBER_USERNAME} belong to a family that is not "
                        f"'{FAMILY_NAME}'; nothing was changed")
    return family


def delete_demo(session: Session, family: Family) -> dict[str, list[int]]:
    """تحذف هذه العائلة وحدها مع كل أسطرها في معاملة واحدة، وتعيد أرقام ما كان له متجهات (مصاريف وتصحيحات).

    ترتيب الحذف من الجداول التابعة إلى العائلة، لأن المفاتيح الأجنبية مفعّلة (§4).
    """
    vectors = {
        "expenses": list(session.scalars(select(Expense.id).where(Expense.family_id == family.id))),
        "corrections": list(session.scalars(select(Correction.id).where(Correction.family_id == family.id))),
    }
    messages = select(Message.id).where(Message.family_id == family.id)
    session.execute(delete(LlmCall).where(LlmCall.message_id.in_(messages)))
    for table in (ToolLog, PendingAction, Correction, Expense, Budget, SavingsGoal, Message, Invite, Member):
        session.execute(delete(table).where(table.family_id == family.id))
    session.execute(delete(Family).where(Family.id == family.id))
    session.commit()
    return vectors


def window(today: date) -> tuple[date, date]:
    """ثلاثة أشهر تنتهي اليوم: من اليوم التالي لمثل هذا اليوم قبل 3 أشهر (30 أيلول إلى 29 كانون الأول)."""
    back = month_period(*shift_month(today.year, today.month, -MONTHS))
    return back.start.replace(day=min(today.day, back.end.day)) + timedelta(days=1), today


def _expenses(start: date, end: date) -> list[dict[str, Any]]:
    """مصاريف الخطط بين التاريخين، مرتبة بالتاريخ. يُسحب الشهر كاملاً ثم يُقص، حتى لا تغيّر الحوافُ بقية السحوبات."""
    rng = random.Random(RNG_SEED)
    rows = []
    for back in range(MONTHS, -1, -1):
        month = month_period(*shift_month(end.year, end.month, -back))
        for plan in PLANS:
            for _ in range(plan.times):
                day = plan.day or rng.randint(1, month.end.day)
                amount = rng.randrange(plan.low, plan.high + 1, plan.step)
                who = rng.choice(("manager", "member")) if plan.who == "any" else plan.who
                description = rng.choice(plan.descriptions)
                when = month.start.replace(day=day)
                if start <= when <= end:
                    rows.append({"category": plan.category, "who": who, "amount": amount, "currency": plan.currency,
                                 "description": description, "expense_date": when})
    return sorted(rows, key=lambda row: row["expense_date"])


def create_demo(session: Session, manager_password: str, member_password: str, today: date) -> Family:
    """تنشئ العائلة بدوال الخدمات نفسها التي يستعملها التطبيق، فتمر بكل قواعده (التحويل، والصلاحيات، والأسماء)."""
    manager = accounts.register_family(
        session, family_name=FAMILY_NAME, monthly_income=INCOME, base_currency="SYP_OLD", usd_rate=USD_RATE,
        name=MANAGER_NAME, username=MANAGER_USERNAME, password=manager_password)
    manager_ctx = ToolContext(family_id=manager.family_id, member_id=manager.id, role=manager.role, today=today)
    invite = accounts.create_invite(session, manager_ctx, role="member")
    member = accounts.join_with_code(session, code=invite["code"], name=MEMBER_NAME, username=MEMBER_USERNAME,
                                     password=member_password)
    contexts = {"manager": manager_ctx,
                "member": ToolContext(family_id=member.family_id, member_id=member.id, role=member.role, today=today)}

    for category, limit in LIMITS.items():
        budgets.set_budget(session, manager_ctx, category=category, amount=limit)
    deadline = month_period(*shift_month(today.year, today.month, GOAL_MONTHS)).end
    goal = goals.create_goal(session, manager_ctx, name=GOAL_NAME, target_amount=GOAL_TARGET, deadline=deadline)

    for row in _expenses(*window(today)):
        who = row.pop("who")
        add_expense(session, contexts[who], **row, goal_id=goal["id"] if row["category"] == "ادخار" else None)

    spent = budgets.check_budget(session, manager_ctx, category=ALERT_CATEGORY)["categories"][0]["spent"]
    stock_up = Decimal(LIMITS[ALERT_CATEGORY]) * ALERT_PERCENT / 100 - spent
    if stock_up > 0:
        add_expense(session, manager_ctx, amount=stock_up, category=ALERT_CATEGORY, description=STOCK_UP,
                    expense_date=today.replace(day=1))
    return session.get(Family, manager.family_id)


def connect_store(settings: Any) -> ChromaVectorStore | None:
    """مخزن المتجهات، أو None إذا كان ChromaDB متوقفاً."""
    try:
        store = ChromaVectorStore(settings.chroma_host, settings.chroma_port)
        store.ensure_collections()
    except Exception:
        return None
    return store


def main(argv: list[str] | None = None) -> int:
    """سطر الأوامر: يعيد 0 عند النجاح، و1 إذا توقف (كلمة سر ناقصة أو غير مقبولة، أو العائلة موجودة بلا --reset)."""
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="python -m scripts.seed_demo", description=__doc__.splitlines()[0])
    parser.add_argument("--reset", action="store_true", help="delete the demo family (only it) and create it again")
    args = parser.parse_args(argv)

    settings = get_settings()
    try:
        passwords = read_passwords()  # قبل أي حذف: كلمة سر ناقصة يجب ألا تترك الطالب بلا عائلة
    except DemoError as exc:
        print(f"Stopped: {exc}.", file=sys.stderr)
        return 1

    engine = make_engine(settings.database_url)
    try:
        init_db(engine)
        with make_session_factory(engine)() as session:
            seed_categories(session)
            existing = find_demo(session)
            if existing is not None and not args.reset:
                raise DemoError(f"the demo family '{FAMILY_NAME}' already exists; use --reset to delete it and "
                                "create it again")
            store = connect_store(settings)
            if existing is not None:
                removed = delete_demo(session, existing)
                print(f"Deleted the old demo family and its {len(removed['expenses'])} expenses.")
                if store is not None:
                    for collection, ids in removed.items():
                        for item_id in ids:
                            store.delete(collection, str(item_id))

            family = create_demo(session, *passwords, settings.today())
            count = session.scalar(select(func.count()).select_from(Expense).where(Expense.family_id == family.id))
            print(f"Created '{FAMILY_NAME}' with {count} expenses. Usernames: {MANAGER_USERNAME} (manager), "
                  f"{MEMBER_USERNAME} (member).")

            embedder = OllamaEmbedder.from_settings(settings)
            if store is None or not embedder.status()["ok"]:
                print("Search by meaning: not indexed, because Ollama or ChromaDB is not running. Start both, then run: "
                      "python -m app.rag.reindex")
            else:
                stored = reindex_missing(session, embedder, store, family_id=family.id)
                print(f"Search by meaning: {stored} of {count} expenses indexed.")
    except DemoError as exc:
        print(f"Stopped: {exc}.", file=sys.stderr)
        return 1
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
