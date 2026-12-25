"""The RQ3 summary (§9.3, §9.4, step 9c decision E): the correction memory off against on.

For each condition: errors on the habit messages before the first correction of their kind and after it (after is the
main measure), the number of corrections, errors on the neutral messages (harm), the precision of retrieval (the share
of retrieved examples of the same kind as the message), amount and date errors (counted, never corrected), and tokens
per step. Then the paired comparison on the habit messages after the first appearance of their kind, which is the same
set in both conditions, with McNemar's exact test of eval/rq1_summary.py.

Every habit message is `generated_reviewed`; the neutral ones are also given by source (decision B of step 8c).
"""
from collections import defaultdict
from statistics import mean
from typing import Any

from eval.build_rq3 import HABITS, NEUTRAL
from eval.datasets import SOURCES
from eval.rq1_summary import _rate, mcnemar_exact

CONDITIONS = ("off", "on")


def _errors(rows: list[dict[str, Any]]) -> dict[str, Any]:
    wrong = sum(1 for r in rows if not r["category_ok"])
    return {"steps": len(rows), "errors": wrong, "error_rate": _rate(wrong, len(rows))}


def condition_block(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """The numbers of one condition (memory off or on): habit errors before and after the first correction of their
    kind, neutral errors (harm), corrections, the retrieval counts and the share of retrieved examples of the
    right kind, amount and date errors, invalid calls, API failures, tokens and time."""
    habit = [r for r in rows if r["kind"] != NEUTRAL]
    neutral = [r for r in rows if r["kind"] == NEUTRAL]
    retrieved_habit = [e for r in habit for e in r["retrieved"]]
    tool_ok = [r for r in rows if r["tool_ok"]]
    return {
        "steps": len(rows),
        "habit_before_first_correction": _errors([r for r in habit if r["phase"] == "before"]),
        "habit_after_first_correction": _errors([r for r in habit if r["phase"] == "after"]),
        "habit_after_first_appearance": _errors([r for r in habit if not r["first_of_kind"]]),
        "habit_all": _errors(habit),
        "habit_common_category_chosen": sum(1 for r in habit if r["common_chosen"]),
        "neutral": _errors(neutral),
        "neutral_by_source": {s: _errors([r for r in neutral if r["source"] == s]) for s in SOURCES},
        "corrections": sum(1 for r in rows if r["correction"]),
        "corrections_on_neutral": sum(1 for r in neutral if r["correction"]),
        "retrieval": {
            "examples_on_habit_messages": len(retrieved_habit),
            "same_kind_share": _rate(sum(1 for r in habit for e in r["retrieved"] if e["kind"] == r["kind"]),
                                     len(retrieved_habit)),
            "examples_on_neutral_messages": sum(len(r["retrieved"]) for r in neutral),
            "steps_with_examples": sum(1 for r in rows if r["retrieved"]),
        },
        "amount_errors": sum(1 for r in tool_ok if not r["args"]["amount"]),
        "date_errors": sum(1 for r in tool_ok if not r["args"]["date"]),
        "not_one_add_expense": sum(1 for r in rows if not r["tool_ok"]),
        "invalid_calls": sum(1 for r in rows if r["outcome"] == "invalid_call"),
        "api_failures": sum(1 for r in rows if r["outcome"] == "api_failure"),
        "tokens_per_step": round(mean(r["tokens"]["total"] for r in rows)) if rows else None,
        "prompt_tokens_per_step": round(mean(r["tokens"]["prompt"] for r in rows)) if rows else None,
        "tokens_total": sum(r["tokens"]["total"] for r in rows),
        "mean_seconds": round(mean(r["seconds"] - r["waited_s"] for r in rows), 2) if rows else None,
        "by_kind_after_first_correction": {
            kind: _errors([r for r in habit if r["kind"] == kind and r["phase"] == "after"]) for kind in HABITS},
    }


def compare(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """On against off, paired by (seed, position), on the habit messages after the first appearance of their kind."""
    by_key: dict[tuple[int, int], dict[str, dict[str, Any]]] = defaultdict(dict)
    for r in rows:
        if r["kind"] != NEUTRAL and not r["first_of_kind"]:
            by_key[(r["seed"], r["position"])][r["condition"]] = r
    pairs = [both for _, both in sorted(by_key.items()) if set(both) == set(CONDITIONS)]
    on = [p["on"]["category_ok"] for p in pairs]
    off = [p["off"]["category_ok"] for p in pairs]
    result = mcnemar_exact(on, off)
    return {"measure": "category right, habit messages after the first appearance of their kind",
            "difference": _rate(sum(on) - sum(off), len(pairs)), "on_right": sum(on), "off_right": sum(off),
            **result}


def summarise(rows: list[dict[str, Any]], config: dict[str, Any]) -> dict[str, Any]:
    """summary.json of an RQ3 run: one block per condition, the paired comparison, and per seed when there are
    several."""
    seeds = sorted({r["seed"] for r in rows})
    summary: dict[str, Any] = {
        "conditions": {c: condition_block([r for r in rows if r["condition"] == c]) for c in CONDITIONS},
        "comparison": compare(rows),
    }
    if len(seeds) > 1:
        summary["by_seed"] = {seed: {c: condition_block([r for r in rows if r["condition"] == c and r["seed"] == seed])
                                     for c in CONDITIONS} for seed in seeds}
    return summary


# ---------- Markdown ----------

def _cell(block: dict[str, Any]) -> str:
    return f"{block['errors']}/{block['steps']}" + (f" ({block['error_rate']})" if block["error_rate"] is not None else "")


ROWS = [
    ("Steps", lambda b: b["steps"]),
    ("**Habit errors after the first correction of their kind** (main)", lambda b: _cell(b["habit_after_first_correction"])),
    ("Habit errors before the first correction of their kind", lambda b: _cell(b["habit_before_first_correction"])),
    ("Habit errors after the first appearance of their kind", lambda b: _cell(b["habit_after_first_appearance"])),
    ("Habit errors, all", lambda b: _cell(b["habit_all"])),
    ("Habit messages given the shared rule's category", lambda b: b["habit_common_category_chosen"]),
    ("Neutral errors (harm)", lambda b: _cell(b["neutral"])),
    ("Corrections", lambda b: b["corrections"]),
    ("Corrections on neutral messages", lambda b: b["corrections_on_neutral"]),
    ("Examples retrieved on habit messages", lambda b: b["retrieval"]["examples_on_habit_messages"]),
    ("Retrieval precision (same kind)", lambda b: b["retrieval"]["same_kind_share"]),
    ("Examples retrieved on neutral messages", lambda b: b["retrieval"]["examples_on_neutral_messages"]),
    ("Amount errors (not corrected)", lambda b: b["amount_errors"]),
    ("Date errors (not corrected)", lambda b: b["date_errors"]),
    ("Not one add_expense", lambda b: b["not_one_add_expense"]),
    ("Invalid calls / API failures", lambda b: f"{b['invalid_calls']} / {b['api_failures']}"),
    ("Tokens per step (prompt)", lambda b: f"{b['tokens_per_step']} ({b['prompt_tokens_per_step']})"),
    ("Tokens in total", lambda b: b["tokens_total"]),
    ("Mean seconds, without waits", lambda b: b["mean_seconds"]),
]


def _value(fn: Any, block: dict[str, Any]) -> str:
    try:
        value = fn(block)
    except (KeyError, TypeError):
        value = None
    return "–" if value is None else str(value)


def summary_markdown(config: dict[str, Any], summary: dict[str, Any]) -> str:
    """summary.md: the condition table and the paired comparison, from `summarise`'s output and the config."""
    blocks = summary["conditions"]
    lines = [f"# RQ3 run {config['run_id']}", "",
             f"`{config['model_id']}` at `{config['reasoning_effort']}`, date fixed at {config['today']}, seeds "
             f"{config['seeds']}, k = {config['k']}, max distance {config['max_distance']}.", ""]
    if config.get("stopped"):
        lines += [f"**Stopped:** {config['stopped']['reason']}", ""]
    lines += ["| | Memory off | Memory on |", "|---|---|---|"]
    lines += [f"| {label} | {_value(fn, blocks['off'])} | {_value(fn, blocks['on'])} |" for label, fn in ROWS]
    lines += ["", "**Habit errors after the first correction, by kind**", "", "| Kind | Off | On |", "|---|---|---|"]
    lines += [f"| {kind} | {_cell(blocks['off']['by_kind_after_first_correction'][kind])} | "
              f"{_cell(blocks['on']['by_kind_after_first_correction'][kind])} |" for kind in HABITS]
    lines += ["", "**Neutral errors by source**", "", "| Source | Off | On |", "|---|---|---|"]
    lines += [f"| {s} | {_cell(blocks['off']['neutral_by_source'][s])} | {_cell(blocks['on']['neutral_by_source'][s])} |"
              for s in SOURCES]
    c = summary["comparison"]
    lines += ["", "**On against off** (paired, McNemar's exact test): " + c["measure"], "",
              "| Pairs | Difference | On right | Off right | Only on right | Only off right | p |",
              "|---|---|---|---|---|---|---|",
              f"| {c['pairs']} | {'–' if c['difference'] is None else c['difference']} | {c['on_right']} | "
              f"{c['off_right']} | {c['first_only']} | {c['second_only']} | {c['p_value']} |"]
    return "\n".join(lines) + "\n"
