"""Correction memory (§6.7, RQ3): recording a correction and retrieving similar past ones.

A correction is recorded when an expense the agent created is changed in a decisive field (category, amount,
currency or date), through chat after the confirmation or through PATCH: both run `services.expenses.update_expense`,
which calls `record_edit` here. The RQ3 runner records its simulated corrections through `record_correction` too, so
the rows and the vectors have one shape whatever made them.

Each correction is a row in `corrections` and a vector of its message in the Chroma collection `corrections`
(cosine). Retrieval returns the closest `CORRECTIONS_K` under `max_distance`, scoped like every other query (§5): a
manager sees the family's corrections, a member only their own, because a message can reveal another member's expense.
"""
import logging
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.agent.context import ToolContext
from app.db.models import Correction

log = logging.getLogger(__name__)

COLLECTION = "corrections"
DECISIVE_FIELDS = ("category", "amount", "currency", "date")
CORRECTIONS_K = 3


def _plain(value: Any) -> Any:
    """JSON-friendly values for the JSON columns and the Chroma metadata (Decimal and date are neither)."""
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, date):
        return value.isoformat()
    return value


def call_values(category: str, amount: Any, currency: str, day: Any) -> dict[str, Any]:
    """The four decisive fields of an add_expense call as JSON-friendly values: the shape of `wrong_call` and
    `corrected_call`."""
    return {"category": category, "amount": _plain(amount), "currency": currency, "date": _plain(day)}


def changed_fields(wrong: dict[str, Any], corrected: dict[str, Any]) -> list[str]:
    """The decisive fields (category, amount, currency, date) whose values differ between the two calls, in that
    order."""
    return [name for name in DECISIVE_FIELDS if wrong.get(name) != corrected.get(name)]


def record_correction(
    session: Session,
    *,
    family_id: int,
    member_id: int,
    message: str,
    wrong_call: dict[str, Any],
    corrected_call: dict[str, Any],
    embedder: Any = None,
    vector_store: Any = None,
) -> Correction:
    """Store one correction and mirror its message in Chroma. A failed embedding is logged and the row stays: the
    correction then simply cannot be retrieved, and the edit that caused it is not undone."""
    row = Correction(family_id=family_id, member_id=member_id, message=message,
                     wrong_call={k: _plain(v) for k, v in wrong_call.items()},
                     corrected_call={k: _plain(v) for k, v in corrected_call.items()})
    session.add(row)
    session.commit()
    if embedder is not None and vector_store is not None:
        try:
            vector_store.upsert(COLLECTION, str(row.id), embedder.embed(message), message, {
                "correction_id": row.id, "family_id": family_id, "member_id": member_id,
                "category": str(row.corrected_call.get("category") or ""),
                "wrong_category": str(row.wrong_call.get("category") or ""),
            })
        except Exception as exc:
            log.warning("embedding of correction #%s failed: %s", row.id, exc)
    return row


def record_edit(session: Session, expense: Any, before: dict[str, Any], embedder: Any = None,
                vector_store: Any = None) -> Correction | None:
    """Called by update_expense after it saved `expense`. Records a correction only for an expense the agent created,
    with its original message, and only when a decisive field changed: a new description alone teaches nothing about
    how the agent reads a message."""
    if not expense.created_by_agent or not (expense.source_text or "").strip():
        return None
    after = call_values(expense.category.name_ar, expense.amount, expense.currency, expense.expense_date)
    if not changed_fields(before, after):
        return None
    # member_id is the author of the message (the expense's owner), not the editor: the privacy rule is about whose
    # words the message holds.
    return record_correction(session, family_id=expense.family_id, member_id=expense.member_id,
                             message=expense.source_text, wrong_call=before, corrected_call=after,
                             embedder=embedder, vector_store=vector_store)


@dataclass(frozen=True)
class Retrieved:
    """One retrieved correction and its cosine distance to the new message."""
    correction: Correction
    distance: float

    @property
    def line(self) -> str:
        """The correction as one line of the system prompt (`example_line`)."""
        return example_line(self.correction)


def example_line(correction: Correction) -> str:
    """One short line per correction, to keep the prompt cheap (§9.5): «message» → the corrected fields (not the old).
    A wrong call without the field (in RQ3, the model asked or called another tool) shows the category alone."""
    wrong, right = correction.wrong_call, correction.corrected_call
    fields = [name for name in DECISIVE_FIELDS if name in wrong and wrong[name] != right.get(name)] or ["category"]
    parts = [f"{name}: {right.get(name)}" + (f" (not {wrong[name]})" if wrong.get(name) is not None else "")
             for name in fields]
    return f"«{correction.message}» → {', '.join(parts)}"


def similar_corrections(session: Session, ctx: ToolContext, message: str, embedder: Any, vector_store: Any,
                        max_distance: float, k: int = CORRECTIONS_K) -> list[Retrieved]:
    """The closest `k` corrections under `max_distance`, nearest first, within the caller's scope. Never raises: the
    memory is an aid, and a turn must not fail because Ollama or ChromaDB is down."""
    if embedder is None or vector_store is None:
        return []
    try:
        hits = vector_store.query(COLLECTION, ctx, embedder.embed(message), n_results=k)
    except Exception as exc:
        log.warning("retrieving corrections failed: %s", exc)
        return []
    found = []
    for hit in hits:
        if hit["distance"] is None or hit["distance"] > max_distance:
            continue
        row = session.get(Correction, int(hit["metadata"]["correction_id"]))
        # Checked again in SQL, so that the scope never depends on the vector store's filter alone.
        if row is None or row.family_id != ctx.family_id or (not ctx.is_manager and row.member_id != ctx.member_id):
            continue
        found.append(Retrieved(row, float(hit["distance"])))
    return sorted(found, key=lambda r: r.distance)[:k]
