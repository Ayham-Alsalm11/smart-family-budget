"""The evaluation datasets in data/eval/ (§9.1): their label vocabulary, loaders, checks, and the one-off build.

The files are frozen (data/eval/manifest.json). Labels are neutral: they say what a message means, never which tool the
agent should call, so that the data does not depend on the agent's design; eval/expectations.py turns them into tool
calls. Relative dates and months are resolved against a fixed day for RQ1 (step 8c, decision C).

    backend\\.venv\\Scripts\\python -m eval.datasets --build --source C:\\Users\\Ayham\\Desktop\\eval_data
    backend\\.venv\\Scripts\\python -m eval.datasets --manifest
    backend\\.venv\\Scripts\\python -m eval.datasets --inspect

--build and --manifest were run once, on 12 December 2026 (README.md written in between), and refuse or must not be
run again on frozen files. --relabel applied version 2 of the labels once, on 13 December 2026 (`LABEL_CHANGES`), and
refuses to run twice; --manifest was then run again. On 25 December 2026 the RQ3 files were added to DATA_FILES and
--manifest was run once more (step 9c); the hashes of the earlier files did not change. --inspect prints the
distributions and anything that looks inconsistent, and changes nothing.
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
EVALUATED_COMMIT = "9a708b30dbdff972f1d7ccb9966eb2244d5107ce"  # decision A: the agent of version 2.0, 14 tools
# Version 2 of the labels (13 December 2026, before any official run): one category rule, the student's own rule in
# GP1's sentences. 1: home energy → فواتير (gas cylinder, heating diesel, generator fuel, ampere subscription).
# 2: everything about the car and getting around → بنزين ومواصلات (fuel, oil, tyres, repair, servicing).
# 3: repairs to the home and its devices → صيانة (plumber, electrician, painter, installations, phone, appliances).
LABELS_VERSION = 2
LABELS_CHANGED_ON = "2026-12-13"
CATEGORY_RULES = {1: "home energy → فواتير", 2: "car and transport → بنزين ومواصلات",
                  3: "home and device repairs → صيانة"}
# (file, item id, field path, old, new, rule). Only labels change: never a text.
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
MEMBER_NAMES = {"manager": "أبو سامر", "member": "أم سامر"}  # §9.2 and decision D
# The fields each meaning may carry; "meaning" itself is not listed.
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


# ---------- loading ----------

def read_jsonl(path: Path) -> list[dict[str, Any]]:
    """Every non-empty line of a JSON Lines file, parsed, in order."""
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def sha256(path: Path) -> str:
    """The hex SHA-256 of a file's bytes: the fingerprint manifest.json freezes."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# ---------- relative labels → real values (decision C) ----------

def resolve_date(label: str, today: date) -> date:
    """today | days_ago:N | weekday:<day> (the latest such day before today, never today itself)."""
    if label == "today":
        return today
    if match := _DAYS_AGO.match(label):
        return today - timedelta(days=int(match.group(1)))
    if (match := _WEEKDAY.match(label)) and match.group(1) in WEEKDAYS:
        back = (today.weekday() - WEEKDAYS.index(match.group(1))) % 7 or 7
        return today - timedelta(days=back)
    raise ValueError(f"unknown date label {label!r}")


def resolve_month(label: str, today: date) -> str:
    """this_month | last_month | month:N (the latest month N that is not in the future) → YYYY-MM."""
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
    """A period keyword stays as it is; month:N becomes YYYY-MM."""
    return label if label in PERIODS else resolve_month(label, today)


# ---------- checks ----------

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
    """Checks one item of expenses.jsonl against the label vocabulary.

    Returns the names of the failed checks (`amount`, `category`, `currency`, `date`, `source`, `second_check`,
    `features`); an empty list means the item is valid.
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
    """Checks one meaning of an `execute` turn: its fields, their values, and that a `change` or `remove` targets a
    ref of the conversation's setup (`refs`). Returns readable problem strings, empty when valid."""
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
    """Checks one conversation of tool_cases.jsonl: the speaker, the unclear type, the source, every setup expense,
    1–3 turns, and each turn's expectation. Returns readable problem strings, empty when valid."""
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
    """Checks one numeric question: a known type, a known source and, if given, a known category."""
    from eval.questions import TYPES  # pandas only where it is needed
    problems = []
    if question.get("type") not in TYPES:
        problems.append("type")
    if question.get("source") not in SOURCES:
        problems.append("source")
    params = question.get("params") or {}
    if "category" in params and params["category"] not in CATEGORY_NAMES:
        problems.append("category")
    return problems


# ---------- overlap with what the agent or its developers have seen ----------

def prompt_example() -> str:
    """The example sentence of the agent's system prompt, so that no evaluation item can repeat it."""
    from app.agent.prompts import SYSTEM_PROMPT
    return re.search(r'Example: "([^"]+)"', SYSTEM_PROMPT).group(1)


def ui_examples() -> list[str]:
    """The example messages of the chat page (`EXAMPLES` in web/src/pages/ChatPage.tsx), read from its source."""
    source = (ROOT / "web" / "src" / "pages" / "ChatPage.tsx").read_text(encoding="utf-8")
    return re.findall(r'"([^"]+)"', re.search(r"const EXAMPLES = \[([^\]]*)\]", source).group(1))


def pilot_questions() -> list[str]:
    """The 10 pilot questions of step 8a, which no evaluation item may repeat."""
    return [q["question"] for q in read_jsonl(DATA_DIR / "pilot_numeric_questions.jsonl")]


def message_texts() -> list[tuple[str, str]]:
    """(id, text) of every message in the three datasets."""
    texts = [(item["id"], item["text"]) for item in read_jsonl(EXPENSES)]
    texts += [(f"{case['id']}.{n}", turn["text"]) for case in read_jsonl(TOOL_CASES)
              for n, turn in enumerate(case["turns"], start=1)]
    texts += [(q["id"], q["question"]) for q in read_jsonl(NUMERIC)]
    return texts


def overlaps() -> list[tuple[str, str]]:
    """(item id, what it repeats): the same text, after normalisation, as the prompt example, a UI example or a pilot
    question."""
    known = [("prompt example", prompt_example())] + [("ui example", t) for t in ui_examples()] \
        + [("pilot question", t) for t in pilot_questions()]
    found = []
    for item_id, text in message_texts():
        for name, other in known:
            if normalise(text) == normalise(other):
                found.append((item_id, name))
    return found


# GP1's first test sentence, "دفعت 5000 بنزين", was also used as the chat page's first example in step 9a. The example is
# never sent to the model, and GP1's file is frozen, so it stays: this is the only accepted overlap (reported in §9.1).
ACCEPTED_OVERLAPS = {("GP1-E001", "ui example")}


# ---------- the one-off build ----------

_GP1_CURRENCY = re.compile(r"دولار|ليرة|ليره|ل\.س|\$|usd|syp|(?<!ال)(?:جديدة|قديمة)", re.IGNORECASE)
_GP1_DATE = re.compile(r"مبارح|أمس|امس|البارح|اليوم|الماضي|الماضية|الجاي|بكرا|السبت|الأحد|الاحد|الاتنين|التلاتا|"
                       r"الأربعا|الاربعا|الخميس|الجمعة|من \S+ (?:ايام|أيام|يوم)")


def gp1_mentions(sentence: str) -> dict[str, list[str]]:
    """Currency or date words in a GP1 sentence, which is labelled `unspecified` and `today`."""
    return {"currency": _GP1_CURRENCY.findall(sentence), "date": _GP1_DATE.findall(sentence)}


def gp1_expenses() -> list[dict[str, Any]]:
    """The 160 expense sentences of GP1's own test file, unchanged (§3.1: the 14 May evaluation's 180 sentences)."""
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
    """The reviewed generated item, its labels moved under `expected` (§9.1) and every other field kept."""
    labels = ("amount", "currency", "category", "date")
    rest = {key: value for key, value in item.items() if key not in (*labels, "id", "text", "source")}
    return {"id": item["id"], "text": item["text"], "expected": {key: item[key] for key in labels},
            "source": item["source"], "second_check": None, **rest}


def _write_jsonl(path: Path, items: list[dict[str, Any]]) -> None:
    path.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items), encoding="utf-8",
                    newline="\n")


# The RQ3 files (step 9c, decision E) were frozen later, on RQ3_FROZEN_ON, for the agent of the tag RQ3_AGENT.
RQ3_FILES = ("rq3_generated.jsonl", "rq3_generation_spec.txt", "review/rq3_review_2026-12-25.xlsx",
             "correction_sequences.jsonl")
RQ3_FROZEN_ON = "2026-12-25"
RQ3_AGENT = "eval-agent-v2"
DATA_FILES = ("expenses.jsonl", "tool_cases.jsonl", "numeric_questions.jsonl", "generation_spec.txt", REVIEW_FILE,
              "README.md") + RQ3_FILES


def write_manifest() -> dict[str, Any]:
    """Writes data/eval/manifest.json: the SHA-256 of every file of DATA_FILES (and the item count of each .jsonl),
    with the freezing dates and the evaluated agents. Returns the manifest written."""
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
    """The one-off build of 12 December 2026: writes expenses.jsonl (GP1's 160 sentences, then the reviewed generated
    ones) and copies the other reviewed files from `source`. Raises FileExistsError if any frozen file exists
    already."""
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


# ---------- labels version 2: the one category rule ----------

_PATH_PART = re.compile(r"^(\w+)(?:\[(\d+)\]|\[ref=(\w+)\])?$")


def _locate(item: dict[str, Any], path: str) -> tuple[dict[str, Any], str]:
    """The dict that holds the field named by `path` ("expected.category", "turns[0].expect.meanings[2].category",
    "setup[ref=a].category"), and the field's key."""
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
    """Apply version 2's changes to one item and keep each old value in `label_change`. Refuses a field whose value
    is not the expected old one, so a change can never be applied twice or to the wrong item."""
    for _file, _id, path, old, new, rule in changes:
        node, key = _locate(item, path)
        if node[key] != old:
            raise ValueError(f"{item['id']}: {path} is {node[key]!r}, expected {old!r}")
        node[key] = new
        item.setdefault("label_change", []).append(
            {"field": path, "old": old, "new": new, "rule": rule, "date": LABELS_CHANGED_ON})
    return item


def original_labels(item: dict[str, Any]) -> dict[str, Any]:
    """The item as it was before any label change: for checking it against its source."""
    original = json.loads(json.dumps(item, ensure_ascii=False))
    for change in reversed(original.pop("label_change", [])):
        node, key = _locate(original, change["field"])
        node[key] = change["old"]
    return original


def apply_label_changes() -> None:
    """The one-off relabelling of 13 December 2026. Only the changed lines are rewritten; every other line stays
    byte for byte the same."""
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


# ---------- inspection (task 8 of step 8c): prints, changes nothing ----------

_NUMBER = re.compile(r"[0-9٠-٩][0-9٠-٩,٬.]*")
_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def digits_in(text: str) -> list[float]:
    """Every number written in digits in the text (Arabic digits too), without thousands separators."""
    values = []
    for raw in _NUMBER.findall(text.translate(_ARABIC_DIGITS)):
        cleaned = raw.replace(",", "").replace("٬", "").rstrip(".")
        try:
            values.append(float(cleaned))
        except ValueError:
            pass
    return values


def amount_mismatch(text: str, amount: float) -> bool:
    """A number written in digits that is neither the amount nor the amount in thousands ("85 الف"). Words are not
    parsed, so an amount written only in words is never flagged."""
    numbers = digits_in(text)
    if not numbers:
        return False
    return not any(n in (amount, amount / 1000, amount / 1_000_000) for n in numbers)


def inspect() -> dict[str, Any]:
    """The report of --inspect: counts and distributions of every dataset, every failed check, amounts that do not
    match the digits in the text, currency or date words in GP1's sentences, and overlaps. Changes nothing."""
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
    """The command line (see the module docstring). Returns 0; the steps run in the order build, relabel, manifest,
    inspect."""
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
