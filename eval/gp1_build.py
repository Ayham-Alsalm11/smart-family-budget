"""يبني قاعدة بيانات التقييم وChromaDB لمشروع التخرج 1 من السجلات المحايدة (§9.2)، بنماذجه وتضمينه هو.

يشغّله eval/generate_eval_db.py ببيئة venv الجذر، ومجلد العمل baseline/، مع ضبط BASELINE_DB_PATH
وBASELINE_CHROMA_DIR. الدالة `store_expense_embedding` هي دالة مشروع التخرج 1 نفسها، فيكون للنص المضمَّن والبيانات
الوصفية شكله (المبلغ float، وكل قيمة وصفية نص). ويتوقف إذا غاب أحد المتغيرين، فلا يمكن أن يكتب في baseline/data/.
"""
import json
import os
import sys
from datetime import date, datetime

sys.path.insert(0, os.getcwd())

if not (os.environ.get("BASELINE_DB_PATH") and os.environ.get("BASELINE_CHROMA_DIR")):
    sys.exit("BASELINE_DB_PATH and BASELINE_CHROMA_DIR are required: GP1's real data must stay as it is")

from src.database.models import Category, Expense, Family, get_session, init_db  # noqa: E402
from src.database.seed import seed_categories  # noqa: E402
from src.rag.retriever import FinancialRetriever  # noqa: E402


def main() -> int:
    """تقرأ ملف السجلات المسمّى في argv[1]، وتكتب العائلة 1 ومصاريفها بنماذج مشروع التخرج 1، ثم تخزّن متجهاً لكل مصروف
    بكود الاسترجاع عنده. تطبع {"expenses", "vectors"} في آخر سطر، وتعيد 0 إذا تساويا و1 إذا لم يتساويا. وتخرج
    برسالة إذا لم يكن رقم العائلة 1 أو لم يكن Ollama متاحاً له.
    """
    with open(sys.argv[1], encoding="utf-8") as file:
        records = json.load(file)

    init_db()
    seed_categories()
    session = get_session()
    family = Family(name=records["family"]["name"], monthly_income=float(records["family"]["monthly_income"]),
                    currency="SYP")
    session.add(family)
    session.commit()
    family_id = family.id
    if family_id != 1:
        sys.exit(f"GP1 always reads family 1, and this family has id {family_id}")

    categories = {c.name_ar: c.id for c in session.query(Category).all()}
    for item in records["expenses"]:
        day = date.fromisoformat(item["date"])
        # يرتب مشروع التخرج 1 «آخر المصاريف» حسب created_at، لذلك يتبع المصروفَ لا لحظة تشغيل هذا السكربت.
        session.add(Expense(id=item["id"], family_id=family_id, category_id=categories[item["category"]],
                            amount=float(item["amount"]), description=item["description"],
                            source_text=item["source_text"], expense_date=day,
                            created_at=datetime(day.year, day.month, day.day, 12)))
    session.commit()
    expenses = session.query(Expense).count()
    session.close()

    retriever = FinancialRetriever(family_id=family_id)
    if not retriever.embedding_available or retriever.embedding.get_embedding("تجربة") is None:
        sys.exit("Ollama is not available to GP1: an expense without its vector would make the databases differ")
    for item in records["expenses"]:
        retriever.store_expense_embedding(
            expense_id=item["id"], source_text=item["source_text"], amount=float(item["amount"]),
            category=item["category"], expense_date=item["date"], description=item["description"])
    vectors = retriever.embedding.collection.count()
    print(json.dumps({"expenses": expenses, "vectors": vectors}))
    return 0 if vectors == expenses else 1


if __name__ == "__main__":
    raise SystemExit(main())
