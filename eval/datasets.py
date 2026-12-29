"""The evaluation datasets in data/eval/ (§9.1): their label vocabulary, loaders, checks, and the one-off build.

السطر الأول بالإنكليزية لأنه وصف الأمر في --help (يُقرأ من __doc__). هنا مفردات الوسوم (labels) لبيانات التقييم في
data/eval/، وقراءتها، وفحوصها، وبناؤها لمرة واحدة.

الملفات مجمَّدة (data/eval/manifest.json). والوسوم محايدة: تقول ما تعنيه الرسالة، لا أي أداة يجب أن يستدعيها
الوكيل، حتى لا تعتمد البيانات على تصميم الوكيل. ويحوّلها eval/expectations.py إلى استدعاءات أدوات. وتُحسب التواريخ
والأشهر النسبية من يوم ثابت في RQ1 (الخطوة 8c، القرار C).

    backend\\.venv\\Scripts\\python -m eval.datasets --build --source C:\\Users\\Ayham\\Desktop\\eval_data
    backend\\.venv\\Scripts\\python -m eval.datasets --manifest
    backend\\.venv\\Scripts\\python -m eval.datasets --inspect

شُغِّل --build و--manifest مرة واحدة في 12 كانون الأول 2026 (وكُتب README.md بينهما)، ويجب ألا يُشغَّلا ثانية على
ملفات مجمَّدة، أو يرفضان ذلك. وطبّق --relabel الإصدار 2 من الوسوم مرة واحدة في 13 كانون الأول 2026
(`LABEL_CHANGES`)، ويرفض العمل مرتين، ثم شُغِّل --manifest من جديد. وفي 25 كانون الأول 2026 أُضيفت ملفات RQ3 إلى
DATA_FILES وشُغِّل --manifest مرة أخرى (الخطوة 9c)، ولم تتغير بصمات الملفات السابقة. يطبع --inspect التوزيعات وكل
ما يبدو غير متسق، ولا يغيّر شيئاً.
"""
import argparse
import csv
import hashlib
import json
import re
import shutil
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from eval import DATA_DIR, ROOT

from app.db.categories import CATEGORY_NAMES  # noqa: E402
from app.textnorm import normalise  # noqa: E402

EXPENSES = DATA_DIR / "expenses.jsonl"
TOOL_CASES = DATA_DIR / "tool_cases.jsonl"
NUMERIC = DATA_DIR / "numeric_questions.jsonl"
MANIFEST = DATA_DIR / "manifest.json"
FROZEN_ON = "2026-12-12"
EVALUATED_COMMIT = "9a708b30dbdff972f1d7ccb9966eb2244d5107ce"  # القرار A: وكيل الإصدار 2.0، بـ 14 أداة
# الإصدار 2 من الوسوم (13 كانون الأول 2026، قبل أي تشغيل رسمي): قاعدة فئات واحدة، هي قاعدة الطالب نفسه في جمل مشروع
# التخرج 1. 1: طاقة البيت ← فواتير (جرة الغاز، ومازوت التدفئة، ووقود المولدة، واشتراك الأمبيرات). 2: كل ما يخص السيارة
# والتنقل ← بنزين ومواصلات (الوقود والزيت والإطارات والتصليح والصيانة الدورية). 3: تصليح البيت وأجهزته ← صيانة (السباك
# والكهربائي والدهان والتمديدات والهاتف والأجهزة).
LABELS_VERSION = 2
LABELS_CHANGED_ON = "2026-12-13"
CATEGORY_RULES = {1: "home energy → فواتير", 2: "car and transport → بنزين ومواصلات",
                  3: "home and device repairs → صيانة"}
# (الملف، رقم العنصر، مسار الحقل، القديم، الجديد، القاعدة). لا تتغير إلا الوسوم، ولا يتغير نص أبداً.
LABEL_CHANGES = [
    ("expenses.jsonl", "GP1-E032", "expected.category", "صيانة", "بنزين ومواصلات", 2),
    ("expenses.jsonl", "G-E029", "expected.category", "بنزين ومواصلات", "فواتير", 1),
    ("expenses.jsonl", "G-E037", "expected.category", "بنزين ومواصلات", "فواتير", 1),
    ("expenses.jsonl", "G-E043", "expected.category", "متفرقات", "صيانة", 3),
    ("tool_cases.jsonl", "G-C26", "turns[0].expect.meanings[2].category", "بنزين ومواصلات", "فواتير", 1),
    ("tool_cases.jsonl", "G-C34", "setup[ref=a].category", "بنزين ومواصلات", "فواتير", 1),
]
GP1_DATASET = ROOT / "baseline" / "evaluation" / "test_dataset.csv"
REVIEW_FILE = "review/generated_review_2026-12-12.xlsx"

SOURCES = ("written", "generated_reviewed")
CURRENCY_LABELS = {"unspecified": None, "old_pound": "SYP_OLD", "new_pound": "SYP_NEW", "dollar": "USD"}
FEATURES = ("words", "arabic_digits", "typo", "currency", "date", "small_talk")
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
PERIODS = ("today", "yesterday", "this_week", "last_week", "this_month", "last_month", "last_3_months", "this_year")
MONTHS = ("this_month", "last_month")
BEHAVIORS = ("execute", "ask", "decline")
ASK_ABOUT = ("amount", "category", "currency", "which_expense", "date", "other")
DECLINE_REASONS = ("out_of_scope", "permission")
UNCLEAR_TYPES = ("none", "missing_info", "multiple_references", "error", "beyond_tools")
ROLES = ("manager", "member")
MEMBER_NAMES = {"manager": "أبو سامر", "member": "أم سامر"}  # §9.2 والقرار D
# الحقول التي قد يحملها كل معنى، والحقل "meaning" نفسه غير مذكور.
MEANING_FIELDS = {
    "record": {"amount", "currency", "category", "date", "description"},
    "total": {"period", "category", "member"},
    "breakdown": {"period", "by"},
    "compare": {"month_a", "month_b", "category"},
    "find": {"about", "period"},
    "list": {"period", "category"},
    "budget_left": {"category", "month"},
    "set_limit": {"category", "amount", "currency", "month"},
    "change": {"target", "changes"},
    "remove": {"target"},
    "confirm": set(),
    "cancel": set(),
    "advice": set(),
}
CHANGE_FIELDS = {"amount", "category", "date", "currency", "description"}
_DAYS_AGO = re.compile(r"^days_ago:(\d+)$")
_WEEKDAY = re.compile(r"^weekday:([a-z]+)$")
_MONTH_N = re.compile(r"^month:(\d{1,2})$")


# ---------- القراءة ----------

def read_jsonl(path: Path) -> list[dict[str, Any]]:
    """كل سطر غير فارغ من ملف JSON Lines، محلَّلاً وبالترتيب."""
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def sha256(path: Path) -> str:
    """بصمة SHA-256 لبايتات الملف بالنظام الست عشري: البصمة التي يجمّدها manifest.json."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# ---------- وسوم نسبية ← قيم حقيقية (القرار C) ----------

def resolve_date(label: str, today: date) -> date:
    """today | days_ago:N | weekday:<day> (أحدث يوم بهذا الاسم قبل اليوم، وليس اليوم نفسه أبداً)."""
    if label == "today":
        return today
    if match := _DAYS_AGO.match(label):
        return today - timedelta(days=int(match.group(1)))
    if (match := _WEEKDAY.match(label)) and match.group(1) in WEEKDAYS:
        back = (today.weekday() - WEEKDAYS.index(match.group(1))) % 7 or 7
        return today - timedelta(days=back)
    raise ValueError(f"unknown date label {label!r}")


def resolve_month(label: str, today: date) -> str:
    """this_month | last_month | month:N (أحدث شهر رقمه N ليس في المستقبل) ← YYYY-MM."""
    if label == "this_month":
        return f"{today.year:04d}-{today.month:02d}"
    if label == "last_month":
        year, month = (today.year, today.month - 1) if today.month > 1 else (today.year - 1, 12)
        return f"{year:04d}-{month:02d}"
    if (match := _MONTH_N.match(label)) and 1 <= int(match.group(1)) <= 12:
        month = int(match.group(1))
        return f"{today.year if month <= today.month else today.year - 1:04d}-{month:02d}"
    raise ValueError(f"unknown month label {label!r}")


def resolve_period(label: str, today: date) -> str:
    """كلمة الفترة تبقى كما هي، وmonth:N تصير YYYY-MM."""
    return label if label in PERIODS else resolve_month(label, today)


# ---------- الفحوص ----------

def _date_label_ok(label: Any, max_days: int = 60) -> bool:
    if label == "today":
        return True
    if isinstance(label, str) and (match := _DAYS_AGO.match(label)):
        return 1 <= int(match.group(1)) <= max_days
    return isinstance(label, str) and bool(_WEEKDAY.match(label)) and label.split(":")[1] in WEEKDAYS


def _period_ok(label: Any) -> bool:
    return label in PERIODS or (isinstance(label, str) and bool(_MONTH_N.match(label)) and 1 <= int(label[6:]) <= 12)


def _month_ok(label: Any) -> bool:
    return label in MONTHS or (isinstance(label, str) and bool(_MONTH_N.match(label)) and 1 <= int(label[6:]) <= 12)


def _amount_ok(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0


def expense_problems(item: dict[str, Any]) -> list[str]:
    """تفحص عنصراً من expenses.jsonl مقابل مفردات الوسوم. تعيد أسماء الفحوص الفاشلة (`amount` و`category` و`currency`
    و`date` و`source` و`second_check` و`features`)، والقائمة الفارغة تعني أن العنصر صالح.
    """
    expected = item.get("expected") or {}
    problems = []
    if not _amount_ok(expected.get("amount")):
        problems.append("amount")
    if expected.get("category") not in CATEGORY_NAMES:
        problems.append("category")
    if expected.get("currency") not in CURRENCY_LABELS:
        problems.append("currency")
    if not _date_label_ok(expected.get("date"), max_days=6):
        problems.append("date")
    if item.get("source") not in SOURCES:
        problems.append("source")
    if "second_check" not in item:
        problems.append("second_check")
    if not set(item.get("features", [])) <= set(FEATURES):
        problems.append("features")
    return problems


def _meaning_problems(meaning: dict[str, Any], refs: set[str]) -> list[str]:
    """تفحص معنى واحداً من دور `execute`: حقوله وقيمها، وأن `change` أو `remove` يستهدف مرجعاً موجوداً في تهيئة
    المحادثة (`refs`). تعيد نصوصاً مقروءة تصف المشاكل، وقائمة فارغة إن كان صالحاً.
    """
    kind = meaning.get("meaning")
    if kind not in MEANING_FIELDS:
        return [f"unknown meaning {kind!r}"]
    problems = [f"{kind}: unknown field {field}" for field in set(meaning) - {"meaning"} - MEANING_FIELDS[kind]]
    if "amount" in meaning and not _amount_ok(meaning["amount"]):
        problems.append(f"{kind}: amount")
    if "category" in meaning and meaning["category"] not in CATEGORY_NAMES:
        problems.append(f"{kind}: category {meaning['category']!r}")
    if "currency" in meaning and meaning["currency"] not in CURRENCY_LABELS:
        problems.append(f"{kind}: currency")
    if "date" in meaning and not _date_label_ok(meaning["date"]):
        problems.append(f"{kind}: date")
    if "period" in meaning and not _period_ok(meaning["period"]):
        problems.append(f"{kind}: period {meaning['period']!r}")
    for field in ("month", "month_a", "month_b"):
        if field in meaning and not _month_ok(meaning[field]):
            problems.append(f"{kind}: {field}")
    if "by" in meaning and meaning["by"] not in ("category", "member"):
        problems.append(f"{kind}: by")
    if "member" in meaning and meaning["member"] not in (*MEMBER_NAMES.values(), "self"):
        problems.append(f"{kind}: member")
    if kind in ("change", "remove") and meaning.get("target") not in refs:
        problems.append(f"{kind}: target {meaning.get('target')!r} is not in the setup")
    if kind == "change":
        changes = meaning.get("changes") or {}
        if not changes or not set(changes) <= CHANGE_FIELDS:
            problems.append("change: changes")
        if "category" in changes and changes["category"] not in CATEGORY_NAMES:
            problems.append("change: category")
        if "amount" in changes and not _amount_ok(changes["amount"]):
            problems.append("change: amount")
    return problems


def case_problems(case: dict[str, Any]) -> list[str]:
    """تفحص محادثة من tool_cases.jsonl: المتكلم، ونوع الغموض، والمصدر، وكل مصروف تهيئة، وعدد الأدوار (1–3)، والمتوقع
    من كل دور. تعيد نصوصاً مقروءة تصف المشاكل، وقائمة فارغة إن كانت صالحة.
    """
    problems = []
    if case.get("who") not in ROLES:
        problems.append("who")
    if case.get("unclear_type") not in UNCLEAR_TYPES:
        problems.append("unclear_type")
    if case.get("source") not in SOURCES:
        problems.append("source")
    refs = set()
    for row in case.get("setup", []):
        refs.add(row.get("ref"))
        if row.get("member") not in ROLES or not _amount_ok(row.get("amount")) \
                or row.get("category") not in CATEGORY_NAMES or row.get("currency") not in CURRENCY_LABELS \
                or not _date_label_ok(row.get("date")):
            problems.append(f"setup {row.get('ref')!r}")
    if not 1 <= len(case.get("turns", [])) <= 3:
        problems.append("turns")
    for number, turn in enumerate(case.get("turns", []), start=1):
        expect = turn.get("expect") or {}
        behavior = expect.get("behavior")
        if not isinstance(turn.get("text"), str) or not turn["text"].strip():
            problems.append(f"turn {number}: text")
        if behavior == "execute":
            if not expect.get("meanings"):
                problems.append(f"turn {number}: no meanings")
            problems += [f"turn {number}: {p}" for m in expect.get("meanings", []) for p in _meaning_problems(m, refs)]
        elif behavior == "ask":
            if expect.get("ask_about") not in ASK_ABOUT:
                problems.append(f"turn {number}: ask_about")
        elif behavior == "decline":
            if expect.get("reason") not in DECLINE_REASONS:
                problems.append(f"turn {number}: reason")
        else:
            problems.append(f"turn {number}: behavior {behavior!r}")
    return problems


def question_problems(question: dict[str, Any]) -> list[str]:
    """تفحص سؤالاً رقمياً واحداً: نوع معروف، ومصدر معروف، وفئة معروفة إن ذُكرت."""
    from eval.questions import TYPES  # تُستورد pandas حيث تلزم فقط
    problems = []
    if question.get("type") not in TYPES:
        problems.append("type")
    if question.get("source") not in SOURCES:
        problems.append("source")
    params = question.get("params") or {}
    if "category" in params and params["category"] not in CATEGORY_NAMES:
        problems.append("category")
    return problems


# ---------- التداخل مع ما رآه الوكيل أو مطوروه ----------

def prompt_example() -> str:
    """جملة المثال في الـ system prompt، حتى لا يكررها أي عنصر تقييم."""
    from app.agent.prompts import SYSTEM_PROMPT
    return re.search(r'Example: "([^"]+)"', SYSTEM_PROMPT).group(1)


def ui_examples() -> list[str]:
    """رسائل الأمثلة في صفحة المحادثة (`EXAMPLES` في web/src/pages/ChatPage.tsx)، مقروءة من كودها."""
    source = (ROOT / "web" / "src" / "pages" / "ChatPage.tsx").read_text(encoding="utf-8")
    return re.findall(r'"([^"]+)"', re.search(r"const EXAMPLES = \[([^\]]*)\]", source).group(1))


def pilot_questions() -> list[str]:
    """أسئلة التجربة الأولية العشرة من الخطوة 8a، ولا يجوز لأي عنصر تقييم أن يكررها."""
    return [q["question"] for q in read_jsonl(DATA_DIR / "pilot_numeric_questions.jsonl")]


def message_texts() -> list[tuple[str, str]]:
    """(الرقم، النص) لكل رسالة في مجموعات البيانات الثلاث."""
    texts = [(item["id"], item["text"]) for item in read_jsonl(EXPENSES)]
    texts += [(f"{case['id']}.{n}", turn["text"]) for case in read_jsonl(TOOL_CASES)
              for n, turn in enumerate(case["turns"], start=1)]
    texts += [(q["id"], q["question"]) for q in read_jsonl(NUMERIC)]
    return texts


def overlaps() -> list[tuple[str, str]]:
    """(رقم العنصر، ما يكرره): النص نفسه بعد التطبيع كمثال الـ prompt أو مثال من الواجهة أو سؤال تجريبي."""
    known = [("prompt example", prompt_example())] + [("ui example", t) for t in ui_examples()] \
        + [("pilot question", t) for t in pilot_questions()]
    found = []
    for item_id, text in message_texts():
        for name, other in known:
            if normalise(text) == normalise(other):
                found.append((item_id, name))
    return found


# أول جملة اختبار في مشروع التخرج 1، «دفعت 5000 بنزين»، استُعملت أيضاً أول مثال في صفحة المحادثة في الخطوة 9a. لا يُرسل
# المثال إلى النموذج أبداً، وملف مشروع التخرج 1 مجمَّد، فتبقى: وهي التداخل الوحيد المقبول (مذكور في §9.1).
ACCEPTED_OVERLAPS = {("GP1-E001", "ui example")}


# ---------- البناء لمرة واحدة ----------

_GP1_CURRENCY = re.compile(r"دولار|ليرة|ليره|ل\.س|\$|usd|syp|(?<!ال)(?:جديدة|قديمة)", re.IGNORECASE)
_GP1_DATE = re.compile(r"مبارح|أمس|امس|البارح|اليوم|الماضي|الماضية|الجاي|بكرا|السبت|الأحد|الاحد|الاتنين|التلاتا|"
                       r"الأربعا|الاربعا|الخميس|الجمعة|من \S+ (?:ايام|أيام|يوم)")


def gp1_mentions(sentence: str) -> dict[str, list[str]]:
    """كلمات عملة أو تاريخ في جملة من مشروع التخرج 1، وهي موسومة `unspecified` و`today`."""
    return {"currency": _GP1_CURRENCY.findall(sentence), "date": _GP1_DATE.findall(sentence)}


def gp1_expenses() -> list[dict[str, Any]]:
    """جمل المصاريف الـ 160 من ملف اختبار مشروع التخرج 1 نفسه، بلا تغيير (§3.1: جمل تقييم 14 أيار الـ 180)."""
    with GP1_DATASET.open(encoding="utf-8-sig") as file:
        rows = [row for row in csv.DictReader(file) if row["expected_type"] == "expense"]
    items = []
    for number, row in enumerate(rows, start=1):
        amount = float(row["expected_amount"])
        items.append({
            "id": f"GP1-E{number:03d}", "text": row["sentence"],
            "expected": {"amount": int(amount) if amount.is_integer() else amount, "currency": "unspecified",
                         "category": row["expected_category"], "date": "today"},
            "source": "written", "second_check": None,
        })
    return items


def generated_expense(item: dict[str, Any]) -> dict[str, Any]:
    """العنصر المولَّد والمراجَع، تُنقل وسومه تحت `expected` (§9.1) ويبقى كل حقل آخر."""
    labels = ("amount", "currency", "category", "date")
    rest = {key: value for key, value in item.items() if key not in (*labels, "id", "text", "source")}
    return {"id": item["id"], "text": item["text"], "expected": {key: item[key] for key in labels},
            "source": item["source"], "second_check": None, **rest}


def _write_jsonl(path: Path, items: list[dict[str, Any]]) -> None:
    path.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items), encoding="utf-8",
                    newline="\n")


# جُمِّدت ملفات RQ3 (الخطوة 9c، القرار E) لاحقاً، في RQ3_FROZEN_ON، للوكيل ذي العلامة RQ3_AGENT.
RQ3_FILES = ("rq3_generated.jsonl", "rq3_generation_spec.txt", "review/rq3_review_2026-12-25.xlsx",
             "correction_sequences.jsonl")
RQ3_FROZEN_ON = "2026-12-25"
RQ3_AGENT = "eval-agent-v2"
DATA_FILES = ("expenses.jsonl", "tool_cases.jsonl", "numeric_questions.jsonl", "generation_spec.txt", REVIEW_FILE,
              "README.md") + RQ3_FILES


def write_manifest() -> dict[str, Any]:
    """تكتب data/eval/manifest.json: بصمة SHA-256 لكل ملف في DATA_FILES (وعدد العناصر في كل ملف .jsonl)، مع تواريخ
    التجميد والوكلاء المقيَّمين. وتعيد ما كتبته.
    """
    files = {}
    for name in DATA_FILES:
        path = DATA_DIR / name
        entry = {"sha256": sha256(path)}
        if name.endswith(".jsonl"):
            entry["items"] = len(read_jsonl(path))
        files[name] = entry
    manifest = {"frozen_on": FROZEN_ON, "evaluated_commit": EVALUATED_COMMIT, "labels_version": LABELS_VERSION,
                "labels_changed_on": LABELS_CHANGED_ON,
                "labels_note": "version 2: one category rule for home energy, cars and repairs; each changed item "
                               "keeps its old value in label_change (README.md)",
                "rq3_frozen_on": RQ3_FROZEN_ON, "rq3_agent": RQ3_AGENT,
                "rq3_note": "the RQ3 files were frozen later and are evaluated against the tag rq3_agent, not "
                            "evaluated_commit (README.md)", "files": files}
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    return manifest


def build(source: Path) -> None:
    """البناء الوحيد في 12 كانون الأول 2026: يكتب expenses.jsonl (جمل مشروع التخرج 1 الـ 160 ثم المولَّدة المراجَعة)،
    وينسخ الملفات المراجَعة الأخرى من `source`. يرمي FileExistsError إذا كان أي ملف مجمَّد موجوداً.
    """
    existing = [name for name in ("expenses.jsonl", "tool_cases.jsonl", "numeric_questions.jsonl", "manifest.json")
                if (DATA_DIR / name).exists()]
    if existing:
        raise FileExistsError(f"frozen files already exist: {', '.join(existing)}")
    expenses = gp1_expenses() + [generated_expense(item) for item in read_jsonl(source / "expenses_reviewed.jsonl")]
    _write_jsonl(EXPENSES, expenses)
    shutil.copyfile(source / "tool_cases_reviewed.jsonl", TOOL_CASES)
    shutil.copyfile(source / "numeric_reviewed.jsonl", NUMERIC)
    shutil.copyfile(source / "generation_spec.txt", DATA_DIR / "generation_spec.txt")
    (DATA_DIR / "review").mkdir(exist_ok=True)
    shutil.copyfile(source / "review_2026-12-12.xlsx", DATA_DIR / REVIEW_FILE)


# ---------- الإصدار 2 من الوسوم: قاعدة الفئات الواحدة ----------

_PATH_PART = re.compile(r"^(\w+)(?:\[(\d+)\]|\[ref=(\w+)\])?$")


def _locate(item: dict[str, Any], path: str) -> tuple[dict[str, Any], str]:
    """القاموس (dict) الذي يحوي الحقل المسمّى في `path` ("expected.category" أو "turns[0].expect.meanings[2].category"
    أو "setup[ref=a].category")، ومفتاح الحقل.
    """
    node: Any = item
    *parents, key = path.split(".")
    for part in parents:
        name, index, ref = _PATH_PART.match(part).groups()
        node = node[name]
        if index is not None:
            node = node[int(index)]
        elif ref is not None:
            node = next(row for row in node if row["ref"] == ref)
    return node, key


def relabel(item: dict[str, Any], changes: list[tuple]) -> dict[str, Any]:
    """تطبّق تغييرات الإصدار 2 على عنصر واحد، وتحفظ كل قيمة قديمة في `label_change`. ترفض حقلاً قيمته ليست القديمة
    المتوقعة، فلا يمكن تطبيق تغيير مرتين أو على عنصر خاطئ.
    """
    for _file, _id, path, old, new, rule in changes:
        node, key = _locate(item, path)
        if node[key] != old:
            raise ValueError(f"{item['id']}: {path} is {node[key]!r}, expected {old!r}")
        node[key] = new
        item.setdefault("label_change", []).append(
            {"field": path, "old": old, "new": new, "rule": rule, "date": LABELS_CHANGED_ON})
    return item


def original_labels(item: dict[str, Any]) -> dict[str, Any]:
    """العنصر كما كان قبل أي تغيير في وسومه، لمقارنته بمصدره."""
    original = json.loads(json.dumps(item, ensure_ascii=False))
    for change in reversed(original.pop("label_change", [])):
        node, key = _locate(original, change["field"])
        node[key] = change["old"]
    return original


def apply_label_changes() -> None:
    """إعادة الوسم الوحيدة في 13 كانون الأول 2026. لا يُكتب من جديد إلا الأسطر المتغيرة، وكل سطر آخر يبقى كما هو
    بايتاً ببايت.
    """
    for name in ("expenses.jsonl", "tool_cases.jsonl"):
        path = DATA_DIR / name
        items = read_jsonl(path)
        for item in items:
            mine = [change for change in LABEL_CHANGES if change[0] == name and change[1] == item["id"]]
            if mine:
                if "label_change" in item:
                    raise ValueError(f"{item['id']} was already relabelled")
                relabel(item, mine)
        _write_jsonl(path, items)


# ---------- المعاينة (المهمة 8 من الخطوة 8c): تطبع ولا تغيّر شيئاً ----------

_NUMBER = re.compile(r"[0-9٠-٩][0-9٠-٩,٬.]*")
_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def digits_in(text: str) -> list[float]:
    """كل رقم مكتوب بالأرقام في النص (والأرقام العربية أيضاً)، بلا فواصل الآلاف."""
    values = []
    for raw in _NUMBER.findall(text.translate(_ARABIC_DIGITS)):
        cleaned = raw.replace(",", "").replace("٬", "").rstrip(".")
        try:
            values.append(float(cleaned))
        except ValueError:
            pass
    return values


def amount_mismatch(text: str, amount: float) -> bool:
    """رقم مكتوب بالأرقام ليس المبلغ ولا المبلغ بالآلاف («85 الف»). لا تُحلَّل الكلمات، فالمبلغ المكتوب بالكلمات وحدها
    لا يُعلَّم أبداً.
    """
    numbers = digits_in(text)
    if not numbers:
        return False
    return not any(n in (amount, amount / 1000, amount / 1_000_000) for n in numbers)


def inspect() -> dict[str, Any]:
    """تقرير --inspect: أعداد كل مجموعة بيانات وتوزيعاتها، وكل فحص فاشل، والمبالغ التي لا تطابق أرقام النص، وكلمات
    العملة أو التاريخ في جمل مشروع التخرج 1، والتداخلات. لا يغيّر شيئاً.
    """
    expenses, cases, questions = read_jsonl(EXPENSES), read_jsonl(TOOL_CASES), read_jsonl(NUMERIC)
    report: dict[str, Any] = {"counts": {"expenses": len(expenses), "tool_cases": len(cases),
                                         "messages": sum(len(c["turns"]) for c in cases),
                                         "numeric_questions": len(questions)}}
    for source in SOURCES:
        chosen = [e for e in expenses if e["source"] == source]
        report[f"expenses_{source}"] = {
            "items": len(chosen),
            "category": Counter(e["expected"]["category"] for e in chosen),
            "currency": Counter(e["expected"]["currency"] for e in chosen),
            "date": Counter(e["expected"]["date"].split(":")[0] for e in chosen),
            "features": Counter(f for e in chosen for f in e.get("features", [])),
        }
    behaviors = Counter(t["expect"]["behavior"] for c in cases for t in c["turns"])
    meanings = Counter(m["meaning"] for c in cases for t in c["turns"] for m in t["expect"].get("meanings", []))
    report["tool_cases"] = {"behavior": behaviors, "meaning": meanings,
                            "unclear_type": Counter(c["unclear_type"] for c in cases),
                            "who": Counter(c["who"] for c in cases),
                            "ask_about": Counter(t["expect"]["ask_about"] for c in cases for t in c["turns"]
                                                 if t["expect"]["behavior"] == "ask"),
                            "decline": Counter(t["expect"]["reason"] for c in cases for t in c["turns"]
                                               if t["expect"]["behavior"] == "decline")}
    report["numeric_types"] = Counter(q["type"] for q in questions)
    report["problems"] = {item["id"]: p for item in expenses if (p := expense_problems(item))}
    report["problems"].update({case["id"]: p for case in cases if (p := case_problems(case))})
    report["problems"].update({q["id"]: p for q in questions if (p := question_problems(q))})
    report["amount_in_text_differs"] = [
        (e["id"], e["text"], e["expected"]["amount"]) for e in expenses
        if amount_mismatch(e["text"], e["expected"]["amount"])]
    report["amount_in_text_differs"] += [
        (f"{c['id']}.{n}", t["text"], m["amount"]) for c in cases for n, t in enumerate(c["turns"], start=1)
        for m in t["expect"].get("meanings", []) if m["meaning"] == "record" and len(t["expect"]["meanings"]) == 1
        and amount_mismatch(t["text"], m["amount"])]
    report["gp1_mentions"] = [(e["id"], e["text"], found) for e in expenses if e["source"] == "written"
                              and any((found := gp1_mentions(e["text"])).values())]
    report["overlaps"] = overlaps()
    return report


def main(argv: list[str] | None = None) -> int:
    """سطر الأوامر (انظر توثيق الملف في أوله). يعيد 0، وتعمل الخطوات بالترتيب: build ثم relabel ثم manifest ثم
    inspect.
    """
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--build", action="store_true", help="create the frozen files once, from --source")
    parser.add_argument("--source", type=Path, help="the folder with the reviewed files")
    parser.add_argument("--relabel", action="store_true", help="apply LABEL_CHANGES once (labels version 2)")
    parser.add_argument("--manifest", action="store_true", help="write manifest.json once README.md exists too")
    parser.add_argument("--inspect", action="store_true", help="print distributions and suspicious labels")
    args = parser.parse_args(argv)
    if args.build:
        if not args.source:
            parser.error("--build needs --source")
        build(args.source)
    if args.relabel:
        apply_label_changes()
    if args.manifest:
        print(json.dumps(write_manifest(), ensure_ascii=False, indent=1))
    if args.inspect:
        print(json.dumps(inspect(), ensure_ascii=False, indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
