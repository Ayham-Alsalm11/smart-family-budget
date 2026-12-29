"""GP1's side of RQ2 (§9.4): answers the questions with ChatEngine.process_message, in GP1's own environment.

السطر الأول بالإنكليزية لأنه وصف الأمر في --help (يُقرأ من __doc__). هذه جهة مشروع التخرج 1 في RQ2: يجيب عن الأسئلة
بمحركه وفي بيئته.

يشغّله eval/run_rq2.py من داخل baseline/ ببيئة venv الجذر، مع PYTHONIOENCODING=utf-8 وGROQ_API_KEY والمتغيرات
الأربعة BASELINE_*. ويدوياً: python ..\\eval\\gp1_answer.py --questions <jsonl> --out <jsonl> [--only P01,P02]

يُكتب سطر لكل سؤال فور انتهائه، وتُتخطى الأسئلة الموجودة في الملف، فيمكن متابعة تشغيل متوقف. يُسجَّل أي استثناء
(مثل A1) فشلاً، كما في تقييم مشروع التخرج 1 نفسه. والسؤال الذي يظنه مشروع التخرج 1 مصروفاً يضيف سطراً، فيُحذف من
جديد، لأن الأجوبة المرجعية تفترض السجلات نفسها لكل سؤال. رمز الخروج 2: بُلغت الحصة اليومية، ويُترك السؤال الذي
بلغها للتشغيل التالي.
"""
import argparse
import json
import os
import sys
import time
from typing import Any

import gp1_http

DAILY_QUOTA_EXIT = 2


def answer(engine: Any, log: gp1_http.RequestLog, question: dict[str, Any], undo: Any = None) -> dict[str, Any]:
    """تسأل مشروع التخرج 1 سؤالاً واحداً وتعيد السطر المكتوب له: الرد، ونوع الرد عنده، والخطأ إن وُجد، واستدعاءات HTTP
    مع أزمنتها، ومبالغ أي مصروف أضافه (تحذفه `undo`). لا ترمي خطأ أبداً: الاستثناء داخل مشروع التخرج 1 فشل للنظام،
    ويُسجَّل في `error`.
    """
    log.calls.clear()
    started = time.perf_counter()
    reply, kind, error = "", "exception", None
    try:
        result = engine.process_message(question["question"])
        reply, kind = result["response"], result["type"]
    except Exception as exc:  # A1 وأي شيء آخر: فشل للنظام لا للتجربة
        error = f"{type(exc).__name__}: {exc}"
    seconds = time.perf_counter() - started
    if error is None:
        error = gp1_http.failure(log.calls) or (reply if kind == "error" else None)
    return {
        "id": question["id"], "reply": reply, "gp1_type": kind, "error": error, "calls": list(log.calls),
        "seconds": round(seconds, 2), "waited_s": round(sum(call.get("waited_s", 0) for call in log.calls), 2),
        "expense_added": undo() if undo else [],
    }


def _undo_writes(engine: Any, newest_id: int, session_factory: Any, expense_model: Any) -> Any:
    """دالة تحذف كل مصروف أحدث من `newest_id` من قاعدة مشروع التخرج 1 ومن مجموعته في Chroma، وتعيد مبالغها: السؤال
    الذي ظُن مصروفاً يجب ألا يغيّر سجلات الأسئلة التالية.
    """
    def undo() -> list[float]:
        session = session_factory()
        added = session.query(expense_model).filter(expense_model.id > newest_id).all()
        amounts, ids = [row.amount for row in added], [str(row.id) for row in added]
        for row in added:
            session.delete(row)
        session.commit()
        session.close()
        if ids:
            engine.retriever.embedding.collection.delete(ids=ids)
        return amounts
    return undo


def main() -> int:
    """تجيب عن الأسئلة غير الموجودة بعد في --out، وتضيف سطراً لكل منها. تعيد 0، أو 1 إذا لم يكن Ollama جاهزاً لمشروع
    التخرج 1، أو DAILY_QUOTA_EXIT (2) عند بلوغ الحصة اليومية.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--questions", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--only", help="comma-separated question ids")
    args = parser.parse_args()

    sys.path.insert(0, os.getcwd())
    log = gp1_http.RequestLog()
    log.install()
    from sqlalchemy import func  # noqa: E402

    from src.chat.engine import ChatEngine  # noqa: E402
    from src.database.models import Expense, get_session  # noqa: E402

    engine = ChatEngine(api_key=os.environ["GROQ_API_KEY"], family_id=1)
    # يتخطى مشروع التخرج 1 البحث بصمت إذا انتهت مهلة أول تضمين (A3)، وليس هذا ما يقيسه RQ2.
    if not engine.retriever.embedding_available or engine.retriever.embedding.get_embedding("تجربة") is None:
        print("Stopped: Ollama is not ready for GP1.", file=sys.stderr)
        return 1

    with open(args.questions, encoding="utf-8") as file:
        questions = [json.loads(line) for line in file if line.strip()]
    if args.only:
        wanted = set(args.only.split(","))
        questions = [question for question in questions if question["id"] in wanted]
    done = set()
    if os.path.exists(args.out):
        with open(args.out, encoding="utf-8") as file:
            done = {json.loads(line)["id"] for line in file if line.strip()}

    session = get_session()
    newest_id = session.query(func.max(Expense.id)).scalar()
    session.close()
    undo = _undo_writes(engine, newest_id, get_session, Expense)

    for question in questions:
        if question["id"] in done:
            continue
        item = answer(engine, log, question, undo)
        if log.daily_quota:
            print(f"Stopped at {question['id']}: the daily quota was reached.", file=sys.stderr)
            print(json.dumps({"stopped": "daily_quota", "limits": log.limits}), file=sys.stderr)
            return DAILY_QUOTA_EXIT
        with open(args.out, "a", encoding="utf-8") as file:
            file.write(json.dumps(item, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
