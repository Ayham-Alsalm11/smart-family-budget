"""Builds the RQ3 data (§9.1, §9.4, step 9c decision E): data/eval/correction_sequences.jsonl, from the reviewed
generated habit messages (data/eval/rq3_generated.jsonl) and neutral messages of the frozen expenses.jsonl.

السطران الأولان بالإنكليزية لأن الأول وصف الأمر في --help (يُقرأ من __doc__). يبني الملف بيانات RQ3 من رسائل
العادات المولَّدة والمراجَعة، ومن رسائل محايدة من expenses.jsonl المجمَّد.

    backend\\.venv\\Scripts\\python -m eval.build_rq3                (يكتب data/eval/correction_sequences.jsonl)
    backend\\.venv\\Scripts\\python -m eval.build_rq3 --check        (يبني في الذاكرة ويطبع الأعداد فقط)

لعائلة RQ1 (أبو سامر يكتب كل الرسائل) أربع عادات مخفية تخالف قاعدة الفئات المشتركة في data/eval/README.md، كما في
CIPHER: الكافيه ← أكل وشرب (المشتركة: ترفيه)، ونقل المدرسة ← تعليم (المشتركة: بنزين ومواصلات)، واستقبال الضيوف ←
أكل وشرب (المشتركة: هدايا ومناسبات)، والدخان ← ترفيه (المشتركة: متفرقات). تُوسم كل رسالة عادة بفئة العائلة، ويحفظ
`common_category` الفئة المشتركة.

سطر لكل رسالة. الحقل `split` إما `dev` (4 لكل عادة، تُستعمل فقط لضبط حد المسافة، بلا أي نموذج لغوي) أو `test` (12
لكل عادة مع 16 رسالة محايدة: 64 خطوة). لا يُخزَّن ترتيب الخطوات: يخلط برنامج التشغيل عناصر الاختبار ببذرة ثابتة،
وبالترتيب نفسه مع الذاكرة ومن دونها. تحتفظ الرسائل المحايدة بفئتها الصحيحة، وتُختار ببذرة ثابتة، ولا تكون أبداً عن
كافيه أو مدرسة أو ضيوف أو تدخين، وفيها بعض رسائل أكل وشرب وترفيه لقياس الضرر. ويأخذ قسم dev أيضاً 16 رسالة محايدة
خاصة به (لا تُستعمل في test)، حتى يكون في الضبط أزواج من عادة ورسالة محايدة بلا النظر إلى قسم الاختبار.
"""
import argparse
import json
import random
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from eval import DATA_DIR
from eval.datasets import CURRENCY_LABELS, EXPENSES, _date_label_ok, read_jsonl

from app.db.categories import CATEGORY_NAMES  # noqa: E402
from app.textnorm import normalise  # noqa: E402

GENERATED_RQ3 = DATA_DIR / "rq3_generated.jsonl"
SEQUENCES = DATA_DIR / "correction_sequences.jsonl"
SEED = 9  # الخطوة 9c، وثُبِّتت قبل رؤية الرسائل المولَّدة
# العادة ← (فئة العائلة، فئة القاعدة المشتركة)
HABITS = {
    "cafe": ("أكل وشرب", "ترفيه"),
    "school_ride": ("تعليم", "بنزين ومواصلات"),
    "guests": ("أكل وشرب", "هدايا ومناسبات"),
    "tobacco": ("ترفيه", "متفرقات"),
}
NEUTRAL = "neutral"
PER_KIND = 16
DEV_PER_KIND = 4
NEUTRAL_TEST = 16
NEUTRAL_DEV = 16
# يجب ألا تمس الرسائل المحايدة أي عادة: كلمات عن كافيه أو مدرسة أو ضيوف أو تدخين، بعد التطبيع. القائمة واسعة عن قصد
# (قهوة البيت «أكل وشرب» بالقاعدة المشتركة، لكنها قريبة من عادة الكافيه).
HABIT_WORDS = ("كافيه", "كافي", "كافتيريا", "مقهى", "قهوه", "قهوة", "نسكافيه", "كوفي", "مدرسه", "مدرسة", "مدارس", "مدرسي",
               "مدرسية", "روضه", "روضة", "باص", "ضيوف", "ضيف", "عزيمه", "عزيمة", "عزايم", "زوار", "سهره", "سهرة", "دخان",
               "سجائر", "سجاير", "سيجاره", "سيجارة", "تتن", "معسل", "اركيله", "اركيلة", "ارجيله", "ارجيلة", "شيشه",
               "شيشة", "تبغ", "باكيت", "قهوى", "اراكيل", "كروز", "ضيافه", "ضيافة")
# بعض الرسائل المحايدة من الفئات التي تمسها العادات، حتى يظهر الضرر إن وُجد (القرار E).
NEUTRAL_QUOTAS = {"أكل وشرب": 4, "ترفيه": 4}
GENERATED_FIELDS = ("id", "text", "kind", "amount", "currency", "date", "description", "features", "source")


class BuildError(Exception):
    """ترميه `build` عندما تفشل الرسائل المولَّدة في فحص ما، وتحوّله `main` إلى رفض (رمز الخروج 1)."""
    pass


def _forms(word: str) -> set[str]:
    """الكلمة بلا الحروف التي تلتصق بأولها في العامية السورية: و، ب، ل، ف، و«ال» التعريف (بالقهوى)."""
    forms = {word}
    for _ in range(2):
        forms |= {f[1:] for f in forms if len(f) > 3 and f[0] in "وبلف"}
        forms |= {f[2:] for f in forms if len(f) > 4 and f.startswith("ال")}
    return forms


def _has_habit_word(text: str) -> bool:
    """True إذا كانت كلمة من النص، بعد التطبيع وبلا الحروف الملتصقة، من كلمات العادات. قائمة كلمات لا نموذج، ليكون
    اختيار الرسائل المحايدة قابلاً للإعادة. والجذع من 4 أحرف أو أكثر يطابق كلمات أطول أيضاً (مدرس ← مدرسين).
    """
    wanted = {normalise(w) for w in HABIT_WORDS}
    return any(form in wanted or any(form.startswith(w) and len(w) >= 4 for w in wanted)
               for word in normalise(text).split() for form in _forms(word))


def generated_problems(item: dict[str, Any]) -> list[str]:
    """تفحص رسالة عادة مولَّدة واحدة مقابل مفردات expenses.jsonl. تعيد أسماء الفحوص الفاشلة (`missing <field>` و`kind`
    و`amount` و`currency` و`date` و`text`)، والقائمة الفارغة تعني أن العنصر صالح. ترجع التواريخ 6 أيام على الأكثر،
    كما تطلب مواصفة التوليد.
    """
    problems = [f"missing {name}" for name in GENERATED_FIELDS if name not in item]
    if item.get("kind") not in HABITS:
        problems.append("kind")
    amount = item.get("amount")
    if not isinstance(amount, (int, float)) or isinstance(amount, bool) or amount <= 0:
        problems.append("amount")
    if item.get("currency") not in CURRENCY_LABELS:
        problems.append("currency")
    if not _date_label_ok(item.get("date"), max_days=6):
        problems.append("date")
    if not str(item.get("text", "")).strip():
        problems.append("text")
    return problems


def habit_line(item: dict[str, Any], split: str) -> dict[str, Any]:
    """سطر من correction_sequences.jsonl لرسالة عادة، في القسم `split` (`dev` أو `test`). الحقل `expected.category` هو
    فئة العائلة لهذه العادة، و`common_category` ما تعطيه القاعدة المشتركة.
    """
    family, common = HABITS[item["kind"]]
    return {"id": item["id"], "split": split, "kind": item["kind"], "text": item["text"],
            "expected": {"amount": item["amount"], "currency": item["currency"], "category": family,
                         "date": item["date"]},
            "common_category": common, "description": item.get("description", ""),
            "features": item.get("features", []), "source": item["source"]}


def neutral_line(item: dict[str, Any], split: str) -> dict[str, Any]:
    """سطر من correction_sequences.jsonl لرسالة محايدة من expenses.jsonl، في القسم `split`. فئتها الصحيحة هي المتوقعة
    والمشتركة معاً، ويسمّي `origin` الملف الذي جاءت منه.
    """
    return {"id": item["id"], "split": split, "kind": NEUTRAL, "text": item["text"], "expected": item["expected"],
            "common_category": item["expected"]["category"], "description": item.get("description", ""),
            "features": item.get("features", []), "source": item["source"], "origin": "expenses.jsonl"}


def choose_neutral(expenses: list[dict[str, Any]], rng: random.Random, count: int,
                   taken: set[str]) -> list[dict[str, Any]]:
    """عدد `count` من الرسائل المحايدة: حصص NEUTRAL_QUOTAS أولاً، ثم أي فئة أخرى، وكلها عشوائياً."""
    pool = [e for e in expenses if e["id"] not in taken and not _has_habit_word(e["text"])]
    rng.shuffle(pool)
    chosen: list[dict[str, Any]] = []
    for category, quota in NEUTRAL_QUOTAS.items():
        chosen += [e for e in pool if e["expected"]["category"] == category][:min(quota, count - len(chosen))]
    rest = [e for e in pool if e not in chosen and e["expected"]["category"] not in NEUTRAL_QUOTAS]
    chosen += rest[:count - len(chosen)]
    if len(chosen) < count:
        raise BuildError(f"only {len(chosen)} neutral messages available, {count} needed")
    return chosen


def build(generated: list[dict[str, Any]], expenses: list[dict[str, Any]], *, per_kind: int = PER_KIND,
          dev_per_kind: int = DEV_PER_KIND, neutral_test: int = NEUTRAL_TEST, neutral_dev: int = NEUTRAL_DEV,
          seed: int = SEED) -> list[dict[str, Any]]:
    """تبني كل أسطر correction_sequences.jsonl في الذاكرة، بلا كتابة أي شيء.

    `generated` رسائل العادات المراجَعة، و`expenses` ملف expenses.jsonl المجمَّد. لكل عادة تذهب `dev_per_kind`
    رسالة إلى dev والباقي إلى test، ثم تُضاف `neutral_test` و`neutral_dev` رسالة محايدة، وكلها بمولِّد
    `random.Random(seed)` واحد، فتعطي المدخلات نفسها الأسطر نفسها دائماً. ترمي BuildError إذا كان عنصر غير صالح، أو
    تكرر رقم (أو كرر رقماً من expenses.jsonl)، أو لم يكن لعادة `per_kind` رسالة تماماً.
    """
    problems = {item.get("id", f"line {n}"): p for n, item in enumerate(generated, 1) if (p := generated_problems(item))}
    if problems:
        raise BuildError(f"invalid generated items: {problems}")
    ids = [item["id"] for item in generated]
    if len(set(ids)) != len(ids) or set(ids) & {e["id"] for e in expenses}:
        raise BuildError("ids must be unique and must not repeat an id of expenses.jsonl")
    counts = Counter(item["kind"] for item in generated)
    if any(counts[kind] != per_kind for kind in HABITS):
        raise BuildError(f"expected {per_kind} messages of each habit, got {dict(counts)}")

    rng = random.Random(seed)
    lines: list[dict[str, Any]] = []
    for kind in HABITS:
        mine = sorted((item for item in generated if item["kind"] == kind), key=lambda item: item["id"])
        rng.shuffle(mine)
        lines += [habit_line(item, "dev" if n < dev_per_kind else "test") for n, item in enumerate(mine)]
    test_neutral = choose_neutral(expenses, rng, neutral_test, set())
    dev_neutral = choose_neutral(expenses, rng, neutral_dev, {e["id"] for e in test_neutral})
    lines += [neutral_line(e, "test") for e in test_neutral] + [neutral_line(e, "dev") for e in dev_neutral]
    return lines


def write(lines: list[dict[str, Any]], path: Path) -> None:
    """تكتب الأسطر بصيغة JSON Lines في `path`، بترميز UTF-8 ونهايات أسطر LF."""
    text = "".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines)
    path.write_bytes(text.encode("utf-8"))  # LF على كل الأنظمة: سيُجمَّد الملف ببصمته SHA-256


def describe(lines: list[dict[str, Any]]) -> str:
    """ملخص من سطر واحد للطرفية: عدد كل قسم وكل عادة، وفئات الرسائل المحايدة في الاختبار."""
    counts = Counter((line["split"], line["kind"]) for line in lines)
    neutral = Counter(line["expected"]["category"] for line in lines if line["kind"] == NEUTRAL and line["split"] == "test")
    return (f"{len(lines)} lines; " + ", ".join(f"{split}/{kind} {n}" for (split, kind), n in sorted(counts.items()))
            + f"; test neutral by category: {dict(neutral)}")


def main(argv: list[str] | None = None) -> int:
    """سطر الأوامر (انظر توثيق الملف في أوله). يعيد 0 عند النجاح، و1 إذا رُفضت المدخلات أو كان ملف الخرج موجوداً
    (تُبنى بيانات RQ3 مرة واحدة ثم تُجمَّد).
    """
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--generated", type=Path, default=GENERATED_RQ3)
    parser.add_argument("--out", type=Path, default=SEQUENCES)
    parser.add_argument("--check", action="store_true", help="build in memory and print the counts; write nothing")
    args = parser.parse_args(argv)
    try:
        lines = build(read_jsonl(args.generated), read_jsonl(EXPENSES))
    except (BuildError, FileNotFoundError) as exc:
        print(f"Refused: {exc}", file=sys.stderr)
        return 1
    print(describe(lines))
    if not args.check:
        if args.out.exists():
            print(f"Refused: {args.out} exists; the RQ3 data is built once, then frozen.", file=sys.stderr)
            return 1
        write(lines, args.out)
        print(f"wrote {args.out}")
    return 0


assert all(family in CATEGORY_NAMES and common in CATEGORY_NAMES for family, common in HABITS.values())

if __name__ == "__main__":
    raise SystemExit(main())
