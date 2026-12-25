"""The RQ1 summary (§9.3, §9.4): every number for all items, for `written` and for `generated_reviewed` (decision B),
per model, and the paired comparison of the two models with McNemar's exact test.

Expenses: the right tool, each argument, all four together, macro-F1 of the categories (as GP1's evaluation reports
it), invalid calls and API failures (both wrong), time and tokens, and, for the generated items, accuracy by feature.
Conversations: behaviour (execute, ask, decline), tool selection strict and lenient, arguments, task success,
clarification precision and recall, refusals, the share of grounded numbers, and all of it by unclear type.
"""
from math import comb
from statistics import mean
from typing import Any

from eval.datasets import FEATURES, SOURCES, UNCLEAR_TYPES

SPLITS = ("all", *SOURCES)
ARGS = ("amount", "category", "currency", "date")


def _rate(part: float, whole: float) -> float | None:
    return round(part / whole, 3) if whole else None


def _split(items: list[dict[str, Any]], split: str) -> list[dict[str, Any]]:
    return items if split == "all" else [i for i in items if i["source"] == split]


def _costs(items: list[dict[str, Any]]) -> dict[str, Any]:
    if not items:
        return {"mean_seconds": None, "mean_waited_s": None, "tokens_total": 0, "tokens_per_item": None,
                "requests_per_item": None}
    return {
        # Without the time spent waiting for the rate limit: that depends on the experiment, not on the model.
        "mean_seconds": round(mean(i["seconds"] - i["waited_s"] for i in items), 2),
        "mean_waited_s": round(mean(i["waited_s"] for i in items), 2),
        "tokens_total": sum(i["tokens"]["total"] for i in items),
        "tokens_per_item": round(mean(i["tokens"]["total"] for i in items)),
        "requests_per_item": round(mean(i["requests"] for i in items), 2),
    }


def macro_f1(pairs: list[tuple[str, str | None]]) -> float | None:
    """Over the classes present in the true labels; a missing prediction (a failure) is wrong for its true class."""
    classes = sorted({true for true, _ in pairs})
    scores = []
    for label in classes:
        tp = sum(1 for t, p in pairs if t == label and p == label)
        fp = sum(1 for t, p in pairs if t != label and p == label)
        fn = sum(1 for t, p in pairs if t == label and p != label)
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        scores.append(2 * precision * recall / (precision + recall) if precision + recall else 0.0)
    return round(mean(scores), 3) if scores else None


def expenses_block(items: list[dict[str, Any]]) -> dict[str, Any]:
    """The expense numbers of one split: the right tool, each argument and all of them, macro-F1 of the categories,
    invalid calls, API failures, wrong or missing tools, and the costs. Rates are None for an empty split."""
    count = len(items)
    return {
        "items": count,
        "tool_correct": _rate(sum(i["tool_ok"] for i in items), count),
        **{f"{name}_accuracy": _rate(sum(i["args"].get(name, False) for i in items), count) for name in ARGS},
        "exact": sum(i["exact"] for i in items), "exact_accuracy": _rate(sum(i["exact"] for i in items), count),
        "macro_f1_category": macro_f1([(i["expected"]["category"], i["predicted_category"]) for i in items]),
        "invalid_calls": sum(1 for i in items if i["outcome"] == "invalid_call"),
        "api_failures": sum(1 for i in items if i["outcome"] == "api_failure"),
        "wrong_tool_or_none": sum(1 for i in items if i["outcome"] in ("wrong_tool", "no_call")),
        **_costs(items),
    }


def by_feature(items: list[dict[str, Any]]) -> dict[str, Any]:
    """Exact accuracy of the generated expense items by feature (and `none` for items without one)."""
    generated = [i for i in items if i["source"] == "generated_reviewed"]
    rows = {}
    for feature in (*FEATURES, "none"):
        chosen = [i for i in generated if (feature in i["features"]) or (feature == "none" and not i["features"])]
        if chosen:
            rows[feature] = {"items": len(chosen), "exact": sum(i["exact"] for i in chosen),
                             "exact_accuracy": _rate(sum(i["exact"] for i in chosen), len(chosen))}
    return rows


def _messages(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [turn["judgement"] | {"numbers": turn["numbers_in_reply"], "ungrounded": turn["ungrounded"],
                                 "reason": turn["expect"].get("reason")} for case in cases for turn in case["turns"]]


def _precision_recall(messages: list[dict[str, Any]], key: str) -> dict[str, Any]:
    expected = [m["expected"] == "ask" for m in messages]
    asked = [m[key] for m in messages]
    tp = sum(1 for e, a in zip(expected, asked) if e and a)
    return {"expected_asks": sum(expected), "asks": sum(asked), "right_asks": tp,
            "precision": _rate(tp, sum(asked)), "recall": _rate(tp, sum(expected))}


def cases_block(cases: list[dict[str, Any]]) -> dict[str, Any]:
    """The conversation numbers of one split: behaviour per expected kind, messages right, tool selection, arguments,
    unrequested writes, task success, final state, clarification precision and recall, refusals, the share of
    grounded numbers, API failures and costs. Rates are None when nothing was counted."""
    messages = _messages(cases)
    execute = [m for m in messages if m["expected"] == "execute"]
    fields = [ok for m in execute for ok in m["args"].values()]
    numbers = sum(m["numbers"] for m in messages)
    behavior = {}
    for kind in ("execute", "ask", "decline"):
        chosen = [m for m in messages if m["expected"] == kind]
        behavior[kind] = {"messages": len(chosen), "strict": _rate(sum(m["behavior_ok_strict"] for m in chosen),
                                                                  len(chosen)),
                          "lenient": _rate(sum(m["behavior_ok_lenient"] for m in chosen), len(chosen))}
    declines = {}
    for reason in ("permission", "out_of_scope"):
        chosen = [m for m in messages if m["expected"] == "decline" and m["reason"] == reason]
        declines[reason] = {"messages": len(chosen), "strict": sum(m["behavior_ok_strict"] for m in chosen),
                            "lenient": sum(m["behavior_ok_lenient"] for m in chosen)}
    return {
        "conversations": len(cases), "messages": len(messages),
        "behavior": behavior,
        "messages_right_strict": _rate(sum(m["strict"] for m in messages), len(messages)),
        "messages_right_lenient": _rate(sum(m["lenient"] for m in messages), len(messages)),
        "tool_selection_strict": _rate(sum(bool(m["tools_strict"]) for m in execute), len(execute)),
        "tool_selection_lenient": _rate(sum(bool(m["tools_lenient"]) for m in execute), len(execute)),
        "argument_accuracy": _rate(sum(fields), len(fields)),
        "messages_with_all_arguments_right": _rate(sum(m["args_ok"] for m in execute), len(execute)),
        "unexpected_writes": sum(len(m["unexpected_writes"]) for m in messages),
        "task_success_strict": _rate(sum(c["task_strict"] for c in cases), len(cases)),
        "task_success_lenient": _rate(sum(c["task_lenient"] for c in cases), len(cases)),
        "final_state_right": _rate(sum(c["state_ok"] for c in cases), len(cases)),
        "clarification_strict": _precision_recall(messages, "asked_strict"),
        "clarification_lenient": _precision_recall(messages, "asked_lenient"),
        "declines": declines,
        "numbers_in_replies": numbers,
        "grounded_share": _rate(numbers - sum(m["ungrounded"] for m in messages), numbers),
        "api_failures": sum(1 for c in cases if c.get("error")),
        **_costs(cases),
    }


def by_unclear_type(cases: list[dict[str, Any]]) -> dict[str, Any]:
    """Task success and messages right per unclear type (none, missing_info, multiple_references, error,
    beyond_tools)."""
    rows = {}
    for kind in UNCLEAR_TYPES:
        chosen = [c for c in cases if c["unclear_type"] == kind]
        if chosen:
            messages = _messages(chosen)
            rows[kind] = {"conversations": len(chosen),
                          "task_success_strict": _rate(sum(c["task_strict"] for c in chosen), len(chosen)),
                          "task_success_lenient": _rate(sum(c["task_lenient"] for c in chosen), len(chosen)),
                          "messages_right_strict": _rate(sum(m["strict"] for m in messages), len(messages)),
                          "messages_right_lenient": _rate(sum(m["lenient"] for m in messages), len(messages))}
    return rows


def mcnemar_exact(first: list[bool], second: list[bool]) -> dict[str, Any]:
    """Two-sided exact McNemar test on paired results: only the discordant pairs count, and under the null hypothesis
    each of them goes either way with probability 1/2, so the p-value comes from the binomial distribution."""
    b = sum(1 for x, y in zip(first, second) if x and not y)
    c = sum(1 for x, y in zip(first, second) if y and not x)
    n = b + c
    p = 1.0 if n == 0 else min(1.0, 2 * sum(comb(n, k) for k in range(min(b, c) + 1)) / 2 ** n)
    return {"pairs": len(first), "first_only": b, "second_only": c, "p_value": round(p, 4)}


def compare(items: list[dict[str, Any]], models: list[str]) -> dict[str, Any]:
    """The first two models on the items both finished, per split."""
    if len(models) < 2:
        return {}
    first, second = models[:2]
    result: dict[str, Any] = {"models": [first, second]}
    for part, key in (("expenses", "exact"), ("tool_cases", "task_strict"), ("tool_cases", "task_lenient")):
        rows = {(i["id"], i["model"]): i for i in items if i["part"] == part}
        ids = sorted({i for i, m in rows if m == first} & {i for i, m in rows if m == second})
        result[f"{part}.{key}"] = {}
        for split in SPLITS:
            chosen = [i for i in ids if split == "all" or rows[(i, first)]["source"] == split]
            a, b = [rows[(i, first)][key] for i in chosen], [rows[(i, second)][key] for i in chosen]
            result[f"{part}.{key}"][split] = {"difference": _rate(sum(a) - sum(b), len(chosen)),
                                              **mcnemar_exact(a, b)}
    return result


def summarise(items: list[dict[str, Any]], config: dict[str, Any]) -> dict[str, Any]:
    """summary.json of an RQ1 run: per model the expense and conversation blocks for each split, by feature and by
    unclear type, then the paired comparison of the first two models. `warning` repeats the agent check of config."""
    models = list(config.get("models", {})) or sorted({i["model"] for i in items})
    summary: dict[str, Any] = {"warning": (config.get("agent_check") or {}).get("warning"), "models": {}}
    for model in models:
        mine = [i for i in items if i["model"] == model]
        expenses = [i for i in mine if i["part"] == "expenses"]
        cases = [i for i in mine if i["part"] == "tool_cases"]
        summary["models"][model] = {
            "expenses": {split: expenses_block(_split(expenses, split)) for split in SPLITS},
            "expenses_by_feature": by_feature(expenses),
            "tool_cases": {split: cases_block(_split(cases, split)) for split in SPLITS},
            "tool_cases_by_unclear_type": by_unclear_type(cases),
        }
    summary["comparison"] = compare(items, models)
    return summary


# ---------- Markdown ----------

def _cell(value: Any) -> str:
    return "–" if value is None else str(value)


def _table(title: str, rows: list[tuple[str, str]], blocks: dict[str, dict[str, Any]]) -> list[str]:
    lines = [f"**{title}**", "", "| | all | written | generated_reviewed |", "|---|---|---|---|"]
    for label, key in rows:
        lines.append(f"| {label} | " + " | ".join(_cell(_dig(blocks[s], key)) for s in SPLITS) + " |")
    return lines + [""]


def _dig(block: dict[str, Any], key: str) -> Any:
    for part in key.split("."):
        block = block.get(part) if isinstance(block, dict) else None
    return block


EXPENSE_ROWS = [("Items", "items"), ("Right tool", "tool_correct"), ("Amount", "amount_accuracy"),
                ("Category", "category_accuracy"), ("Currency", "currency_accuracy"), ("Date", "date_accuracy"),
                ("All four (exact)", "exact_accuracy"), ("Macro-F1, category", "macro_f1_category"),
                ("Invalid calls (tool_use_failed)", "invalid_calls"), ("API failures", "api_failures"),
                ("Other tool or no call", "wrong_tool_or_none"), ("Mean seconds, without waits", "mean_seconds"),
                ("Tokens per item", "tokens_per_item"), ("Tokens in total", "tokens_total")]
CASE_ROWS = [("Conversations", "conversations"), ("Messages", "messages"),
             ("Behaviour execute, strict", "behavior.execute.strict"), ("Behaviour ask, strict", "behavior.ask.strict"),
             ("Behaviour ask, lenient", "behavior.ask.lenient"), ("Behaviour decline, strict", "behavior.decline.strict"),
             ("Behaviour decline, lenient", "behavior.decline.lenient"),
             ("Tool selection, strict", "tool_selection_strict"), ("Tool selection, lenient", "tool_selection_lenient"),
             ("Argument accuracy", "argument_accuracy"), ("Messages right, strict", "messages_right_strict"),
             ("Messages right, lenient", "messages_right_lenient"), ("Task success, strict", "task_success_strict"),
             ("Task success, lenient", "task_success_lenient"), ("Final state right", "final_state_right"),
             ("Clarification precision, strict", "clarification_strict.precision"),
             ("Clarification recall, strict", "clarification_strict.recall"),
             ("Clarification precision, lenient", "clarification_lenient.precision"),
             ("Clarification recall, lenient", "clarification_lenient.recall"),
             ("Declines, permission (right)", "declines.permission.strict"),
             ("Declines, out of scope (strict)", "declines.out_of_scope.strict"),
             ("Declines, out of scope (lenient)", "declines.out_of_scope.lenient"),
             ("Unexpected writes", "unexpected_writes"), ("Grounded share of numbers", "grounded_share"),
             ("API failures", "api_failures"), ("Mean seconds, without waits", "mean_seconds"),
             ("Tokens per conversation", "tokens_per_item"), ("Tokens in total", "tokens_total")]


def summary_markdown(config: dict[str, Any], summary: dict[str, Any]) -> str:
    """summary.md: the tables a reader needs, from `summarise`'s output and the run's config."""
    lines = [f"# RQ1 run {config['run_id']}", "",
             f"Date fixed at {config['today']}, reasoning `{config['reasoning_effort']}`, models "
             + ", ".join(f"`{name}` = `{model}`" for name, model in config["models"].items()) + ".", ""]
    if summary.get("warning"):
        lines += [f"**WARNING: {summary['warning']}**", ""]
    if config.get("stopped"):
        lines += [f"**Stopped:** {config['stopped']}", ""]
    for model, data in summary["models"].items():
        lines += [f"## {model}", ""]
        lines += _table("Expenses (one step)", EXPENSE_ROWS, data["expenses"])
        if data["expenses_by_feature"]:
            lines += ["**Generated expenses by feature** (all four right)", "", "| Feature | Items | Right | Share |",
                      "|---|---|---|---|"]
            lines += [f"| {f} | {r['items']} | {r['exact']} | {_cell(r['exact_accuracy'])} |"
                      for f, r in data["expenses_by_feature"].items()] + [""]
        lines += _table("Conversations", CASE_ROWS, data["tool_cases"])
        if data["tool_cases_by_unclear_type"]:
            lines += ["**By unclear type**", "", "| Type | Conversations | Task strict | Task lenient | Messages strict "
                      "| Messages lenient |", "|---|---|---|---|---|---|"]
            lines += [f"| {t} | {r['conversations']} | {_cell(r['task_success_strict'])} | "
                      f"{_cell(r['task_success_lenient'])} | {_cell(r['messages_right_strict'])} | "
                      f"{_cell(r['messages_right_lenient'])} |" for t, r in data["tool_cases_by_unclear_type"].items()]
            lines.append("")
    comparison = summary.get("comparison") or {}
    if comparison:
        first, second = comparison["models"]
        lines += [f"## {first} against {second} (paired, McNemar's exact test)", "",
                  "| Measure | Split | Pairs | Difference | Only " + first + " right | Only " + second + " right | p |",
                  "|---|---|---|---|---|---|---|"]
        for measure, splits in comparison.items():
            if measure == "models":
                continue
            for split, row in splits.items():
                lines.append(f"| {measure} | {split} | {row['pairs']} | {_cell(row['difference'])} | "
                             f"{row['first_only']} | {row['second_only']} | {row['p_value']} |")
    return "\n".join(lines) + "\n"
