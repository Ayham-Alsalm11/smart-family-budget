"""The truncation check of §3.1, one level: does GP1's parser fit its reasoning and its JSON into max_tokens=200?

السطر الأول بالإنكليزية لأنه وصف الأمر في --help (يُقرأ من __doc__). فحص القطع لمستوى تفكير واحد: هل يتسع
max_tokens=200 لتفكير محلل مشروع التخرج 1 ولـ JSON الناتج معاً؟

يشغّله eval/check_truncation.py في بيئة مشروع التخرج 1 من داخل baseline/، مرة لكل مستوى. تمر الجمل عبر
`parse_expense` فقط، لأن الخطر في حد المحلل، وخطوة الجواب ليست من هذا الفحص. يُكتب سطر لكل جملة فور انتهائها. رمز
الخروج 2: بُلغت الحصة اليومية.
"""
import argparse
import json
import os
import sys
from typing import Any

import gp1_http

DAILY_QUOTA_EXIT = 2


def check(parser: Any, log: gp1_http.RequestLog, sentence: str) -> dict[str, Any]:
    """تحلّل جملة واحدة بمحلل مشروع التخرج 1 وتعيد سطرها: النوع والحقول التي أعادها، وهل كان JSON صالحاً، والانهيار إن
    حدث، واستهلاك آخر طلب (finish reason وأعداد الرموز). لا ترمي خطأ أبداً.
    """
    log.calls.clear()
    try:
        result = parser.parse_expense(sentence)
        kind, crash = result.get("type"), None
    except Exception as exc:  # A1: عند 429 في المحاولة الأخيرة يرمي مشروع التخرج 1 الخطأ خارج try الخاصة به
        result, kind, crash = {}, None, f"{type(exc).__name__}: {exc}"
    last = log.calls[-1] if log.calls else {}
    return {
        "sentence": sentence, "type": kind, "amount": result.get("amount"), "category": result.get("category"),
        "valid_json": kind is not None and kind != "error", "crash": crash, "finish_reason": last.get("finish_reason"),
        "completion_tokens": last.get("completion_tokens"), "reasoning_tokens": last.get("reasoning_tokens"),
        "prompt_tokens": last.get("prompt_tokens"), "content_length": last.get("content_length"),
        "requests": len(log.calls), "statuses": [call.get("http_status") for call in log.calls],
        "total_tokens": sum(call.get("prompt_tokens", 0) + call.get("completion_tokens", 0) for call in log.calls),
    }


def main() -> int:
    """تفحص كل جملة في --sentences وتضيف سطراً لكل منها إلى --out. تعيد 0، أو DAILY_QUOTA_EXIT (2) عند الحصة اليومية."""
    arguments = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    arguments.add_argument("--sentences", required=True, help="a JSON list of sentences")
    arguments.add_argument("--out", required=True)
    args = arguments.parse_args()

    sys.path.insert(0, os.getcwd())
    log = gp1_http.RequestLog()
    log.install()
    from src.llm.parser import ExpenseParser  # noqa: E402

    parser = ExpenseParser(api_key=os.environ["GROQ_API_KEY"])
    with open(args.sentences, encoding="utf-8") as file:
        sentences = json.load(file)
    for sentence in sentences:
        item = check(parser, log, sentence)
        if log.daily_quota:
            print("Stopped: the daily quota was reached.", file=sys.stderr)
            return DAILY_QUOTA_EXIT
        with open(args.out, "a", encoding="utf-8") as file:
            file.write(json.dumps(item, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
