"""Builds the RQ3 data (§9.1, §9.4, step 9c decision E): data/eval/correction_sequences.jsonl, from the reviewed
generated habit messages (data/eval/rq3_generated.jsonl) and neutral messages of the frozen expenses.jsonl.

    backend\\.venv\\Scripts\\python -m eval.build_rq3                (writes data/eval/correction_sequences.jsonl)
    backend\\.venv\\Scripts\\python -m eval.build_rq3 --check        (builds in memory and prints the counts only)

The family of RQ1 (أبو سامر writes every message) has four hidden habits that break the shared category rule of
data/eval/README.md, as in CIPHER: a café → أكل وشرب (shared: ترفيه), the school ride → تعليم (shared: بنزين
ومواصلات), having guests → أكل وشرب (shared: هدايا ومناسبات), tobacco → ترفيه (shared: متفرقات). Each habit message is
labelled with the family's category; `common_category` keeps the shared one.

One line per message. `split` is `dev` (4 per habit, used only to tune the distance threshold, without any LLM) or
`test` (12 per habit and the 16 neutral messages: 64 steps). The order of the steps is not stored: the runner shuffles
the test items with a fixed seed, the same order for memory off and on. Neutral messages keep their gold label; they
are chosen with a fixed seed, never about a café, school, guests or smoking, and include some of أكل وشرب and ترفيه
to measure harm. The dev split also gets 16 neutral messages of its own (not used in test), so that the tuning has
pairs of a habit with a neutral message without looking at the test set.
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
SEED = 9  # step 9c; fixed before the generated messages were seen
# kind → (the family's category, the shared rule's category)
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
# Neutral messages must not touch a habit: words about a café, school, guests or smoking, after normalisation.
# Broad on purpose (coffee for the house is أكل وشرب by the shared rule, but it is close to a café habit).
HABIT_WORDS = ("كافيه", "كافي", "كافتيريا", "مقهى", "قهوه", "قهوة", "نسكافيه", "كوفي", "مدرسه", "مدرسة", "مدارس", "مدرسي",
               "مدرسية", "روضه", "روضة", "باص", "ضيوف", "ضيف", "عزيمه", "عزيمة", "عزايم", "زوار", "سهره", "سهرة", "دخان",
               "سجائر", "سجاير", "سيجاره", "سيجارة", "تتن", "معسل", "اركيله", "اركيلة", "ارجيله", "ارجيلة", "شيشه",
               "شيشة", "تبغ", "باكيت", "قهوى", "اراكيل", "كروز", "ضيافه", "ضيافة")
# Some neutral messages from the categories the habits touch, so that harm can show (decision E).
NEUTRAL_QUOTAS = {"أكل وشرب": 4, "ترفيه": 4}
GENERATED_FIELDS = ("id", "text", "kind", "amount", "currency", "date", "description", "features", "source")


class BuildError(Exception):
    """Raised by `build` when the generated messages fail a check; `main` turns it into a refusal (exit 1)."""
    pass


def _forms(word: str) -> set[str]:
    """The word without the clitics a Syrian message puts in front of it: و، ب، ل، ف and the article (بالقهوى)."""
    forms = {word}
    for _ in range(2):
        forms |= {f[1:] for f in forms if len(f) > 3 and f[0] in "وبلف"}
        forms |= {f[2:] for f in forms if len(f) > 4 and f.startswith("ال")}
    return forms


def _has_habit_word(text: str) -> bool:
    """True if a word of the text, after normalisation and without its clitics, is a habit word.

    A word list rather than a model, so that the choice of neutral messages is reproducible; a stem of 4 letters or more
    also matches longer words (مدرس → مدرسين).
    """
    wanted = {normalise(w) for w in HABIT_WORDS}
    return any(form in wanted or any(form.startswith(w) and len(w) >= 4 for w in wanted)
               for word in normalise(text).split() for form in _forms(word))


def generated_problems(item: dict[str, Any]) -> list[str]:
    """Checks one generated habit message against the vocabulary of expenses.jsonl.

    Returns the names of the failed checks (`missing <field>`, `kind`, `amount`, `currency`, `date`, `text`); an empty
    list means the item is valid. Dates may go back at most 6 days, as the generation spec asks.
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
    """One line of correction_sequences.jsonl for a habit message, in `split` (`dev` or `test`).

    `expected.category` is the family's category of the habit; `common_category` the one the shared rule would give.
    """
    family, common = HABITS[item["kind"]]
    return {"id": item["id"], "split": split, "kind": item["kind"], "text": item["text"],
            "expected": {"amount": item["amount"], "currency": item["currency"], "category": family,
                         "date": item["date"]},
            "common_category": common, "description": item.get("description", ""),
            "features": item.get("features", []), "source": item["source"]}


def neutral_line(item: dict[str, Any], split: str) -> dict[str, Any]:
    """One line of correction_sequences.jsonl for a neutral message of expenses.jsonl, in `split`.

    Its gold label is both the expected and the common category, and `origin` names the file it came from.
    """
    return {"id": item["id"], "split": split, "kind": NEUTRAL, "text": item["text"], "expected": item["expected"],
            "common_category": item["expected"]["category"], "description": item.get("description", ""),
            "features": item.get("features", []), "source": item["source"], "origin": "expenses.jsonl"}


def choose_neutral(expenses: list[dict[str, Any]], rng: random.Random, count: int,
                   taken: set[str]) -> list[dict[str, Any]]:
    """`count` neutral messages: first the quotas of NEUTRAL_QUOTAS, then any other category, all at random."""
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
    """Builds every line of correction_sequences.jsonl in memory, without writing anything.

    `generated` are the reviewed habit messages, `expenses` the frozen expenses.jsonl. Per habit, `dev_per_kind`
    messages go to dev and the rest to test; then `neutral_test` and `neutral_dev` neutral messages are added, all with
    one `random.Random(seed)`, so the same inputs always give the same lines. Raises BuildError if an item is invalid,
    an id repeats (or repeats one of expenses.jsonl), or a habit does not have exactly `per_kind` messages.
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
    """Writes the lines as JSON Lines to `path`, UTF-8 with LF line ends."""
    text = "".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines)
    path.write_bytes(text.encode("utf-8"))  # LF on every system: the file will be frozen by its SHA-256


def describe(lines: list[dict[str, Any]]) -> str:
    """A one-line summary for the console: the count of each split and kind, and the test neutral categories."""
    counts = Counter((line["split"], line["kind"]) for line in lines)
    neutral = Counter(line["expected"]["category"] for line in lines if line["kind"] == NEUTRAL and line["split"] == "test")
    return (f"{len(lines)} lines; " + ", ".join(f"{split}/{kind} {n}" for (split, kind), n in sorted(counts.items()))
            + f"; test neutral by category: {dict(neutral)}")


def main(argv: list[str] | None = None) -> int:
    """The command line (see the module docstring). Returns 0 on success, 1 when the input is refused or the output
    file already exists (the RQ3 data is built once, then frozen)."""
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
