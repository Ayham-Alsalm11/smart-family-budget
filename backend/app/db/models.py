"""Database schema (ARCHITECTURE.md §4). The `events` table is Priority 4 and not created yet."""
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator

CURRENCIES = ("SYP_NEW", "SYP_OLD", "USD")
ROLES = ("manager", "member")
GOAL_STATUSES = ("active", "done", "cancelled")
ACTION_STATUSES = ("pending", "confirmed", "cancelled", "expired")
MESSAGE_ROLES = ("user", "assistant")
MESSAGE_OUTCOMES = (
    "reply", "clarification", "confirmation", "confirmed", "cancelled", "step_limit", "llm_error", "tool_rejected",
    "confirm_error",
)
# `tool_log.tool_name` is free text, so the server's own confirm_action and cancel_action need no list of their own;
# `conflict` is their status when an action has expired or already ran.
TOOL_STATUSES = (
    "ok", "error", "invalid_args", "forbidden", "confirmation_required", "not_found", "ungrounded", "conflict",
)

Money = Numeric(14, 2)
Rate = Numeric(20, 10)


def utcnow() -> datetime:
    """The current time, timezone-aware in UTC: the only kind of timestamp the database accepts."""
    return datetime.now(timezone.utc)


def _one_of(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class UTCDateTime(TypeDecorator):
    """Timezone-aware UTC timestamps. SQLite has no time zones, so values are stored as naive UTC."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Any) -> datetime | None:
        """Aware → naive UTC on the way in; a naive value raises ValueError, so a local time cannot slip in."""
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("naive datetime: use a timezone-aware UTC value")
        return value.astimezone(timezone.utc).replace(tzinfo=None)

    def process_result_value(self, value: datetime | None, dialect: Any) -> datetime | None:
        """Naive UTC from SQLite → aware UTC on the way out."""
        return None if value is None else value.replace(tzinfo=timezone.utc)


class Base(DeclarativeBase):
    """The declarative base of every table; `init_db` creates them from its metadata."""
    pass


class Family(Base):
    """A family: its income and base currency (§4), and the USD rate that converts dollar expenses."""
    __tablename__ = "families"
    __table_args__ = (
        CheckConstraint(_one_of("base_currency", CURRENCIES), name="ck_families_base_currency"),
        CheckConstraint("usd_rate IS NULL OR usd_rate > 0", name="ck_families_usd_rate"),
        CheckConstraint("monthly_income >= 0", name="ck_families_income"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    monthly_income: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    base_currency: Mapped[str] = mapped_column(String(8), default="SYP_NEW")
    usd_rate: Mapped[Decimal | None] = mapped_column(Rate)  # units of new SYP per 1 USD
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Member(Base):
    """An account of a family with its role (§5). Members are stopped (`is_active`), never deleted."""
    __tablename__ = "members"
    __table_args__ = (CheckConstraint(_one_of("role", ROLES), name="ck_members_role"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    family_id: Mapped[int] = mapped_column(ForeignKey("families.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    username: Mapped[str] = mapped_column(String(50), unique=True)
    password_hash: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(10))
    is_active: Mapped[bool] = mapped_column(default=True)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)  # consecutive; reset by a successful login
    locked_until: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Invite(Base):
    """A one-time code that adds a member with a given role to the family until it expires."""
    __tablename__ = "invites"
    __table_args__ = (CheckConstraint(_one_of("role", ROLES), name="ck_invites_role"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    family_id: Mapped[int] = mapped_column(ForeignKey("families.id"), index=True)
    code: Mapped[str] = mapped_column(String(8), unique=True)
    role: Mapped[str] = mapped_column(String(10))
    created_by: Mapped[int] = mapped_column(ForeignKey("members.id"))
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    used_by: Mapped[int | None] = mapped_column(ForeignKey("members.id"))
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class Category(Base):
    """One of the 12 fixed categories (db/categories.py), with its default budget share of the income."""
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(primary_key=True)
    name_ar: Mapped[str] = mapped_column(String(50), unique=True)
    name_en: Mapped[str] = mapped_column(String(50))
    budget_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    keywords: Mapped[list[str]] = mapped_column(JSON, default=list)
    icon: Mapped[str] = mapped_column(String(16))


class SavingsGoal(Base):
    """A savings goal (§7.2); progress is computed from the linked "ادخار" expenses, not stored."""
    __tablename__ = "savings_goals"
    __table_args__ = (
        CheckConstraint(_one_of("status", GOAL_STATUSES), name="ck_savings_goals_status"),
        CheckConstraint("target_amount > 0", name="ck_savings_goals_target"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    family_id: Mapped[int] = mapped_column(ForeignKey("families.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    target_amount: Mapped[Decimal] = mapped_column(Money)
    deadline: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10), default="active")
    created_by: Mapped[int] = mapped_column(ForeignKey("members.id"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Expense(Base):
    """An expense: the amount in its own currency, and `amount_base` in the family's base currency with the rate
    used. `source_text` is the user's message when the agent added it; `embedded_at` is empty until it is in the
    vector store."""
    __tablename__ = "expenses"
    __table_args__ = (
        CheckConstraint(_one_of("currency", CURRENCIES), name="ck_expenses_currency"),
        CheckConstraint("amount > 0", name="ck_expenses_amount"),
        CheckConstraint("amount_base >= 0", name="ck_expenses_amount_base"),
        CheckConstraint("rate_to_base > 0", name="ck_expenses_rate"),
        Index("ix_expenses_family_date", "family_id", "expense_date"),
        Index("ix_expenses_member", "member_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    family_id: Mapped[int] = mapped_column(ForeignKey("families.id"))
    member_id: Mapped[int] = mapped_column(ForeignKey("members.id"))
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"))
    amount: Mapped[Decimal] = mapped_column(Money)
    currency: Mapped[str] = mapped_column(String(8))
    amount_base: Mapped[Decimal] = mapped_column(Money)
    rate_to_base: Mapped[Decimal] = mapped_column(Rate)
    description: Mapped[str] = mapped_column(String(255), default="")
    source_text: Mapped[str] = mapped_column(Text, default="")
    expense_date: Mapped[date] = mapped_column(Date)
    goal_id: Mapped[int | None] = mapped_column(ForeignKey("savings_goals.id"))
    created_by_agent: Mapped[bool] = mapped_column(default=False)
    embedded_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    category: Mapped[Category] = relationship()


class Budget(Base):
    """A category's limit for one month, or its recurring limit when `month` is NULL (§4)."""
    __tablename__ = "budgets"
    __table_args__ = (
        CheckConstraint("monthly_limit >= 0", name="ck_budgets_limit"),
        CheckConstraint("month IS NULL OR month LIKE '____-__'", name="ck_budgets_month"),
        UniqueConstraint("family_id", "category_id", "month", name="uq_budgets_family_category_month"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    family_id: Mapped[int] = mapped_column(ForeignKey("families.id"))
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"))
    monthly_limit: Mapped[Decimal] = mapped_column(Money)
    month: Mapped[str | None] = mapped_column(String(7))  # YYYY-MM, or NULL for a recurring default
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Message(Base):
    """One chat message, the user's or the agent's; the conversation memory reads these (§6.8)."""
    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint(_one_of("role", MESSAGE_ROLES), name="ck_messages_role"),
        CheckConstraint(f"ended_by IS NULL OR {_one_of('ended_by', MESSAGE_OUTCOMES)}", name="ck_messages_ended_by"),
        Index("ix_messages_member_created", "member_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    family_id: Mapped[int] = mapped_column(ForeignKey("families.id"))
    member_id: Mapped[int] = mapped_column(ForeignKey("members.id"))
    role: Mapped[str] = mapped_column(String(10))
    content: Mapped[str] = mapped_column(Text)
    tool_summary: Mapped[str | None] = mapped_column(Text)
    ended_by: Mapped[str | None] = mapped_column(String(15))  # how the turn ended; assistant messages only
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class PendingAction(Base):
    """An edit or deletion waiting for the member's confirmation (§6.5), with its arguments and expiry."""
    __tablename__ = "pending_actions"
    __table_args__ = (CheckConstraint(_one_of("status", ACTION_STATUSES), name="ck_pending_actions_status"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    family_id: Mapped[int] = mapped_column(ForeignKey("families.id"))
    member_id: Mapped[int] = mapped_column(ForeignKey("members.id"), index=True)
    message_id: Mapped[int | None] = mapped_column(ForeignKey("messages.id"))
    tool_name: Mapped[str] = mapped_column(String(50))
    arguments: Mapped[dict[str, Any]] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(10), default="pending")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)


class Correction(Base):
    """A recorded correction (§6.7): the user's message, the agent's call, and the call as corrected."""
    __tablename__ = "corrections"

    id: Mapped[int] = mapped_column(primary_key=True)
    family_id: Mapped[int] = mapped_column(ForeignKey("families.id"), index=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("members.id"))
    message: Mapped[str] = mapped_column(Text)
    wrong_call: Mapped[dict[str, Any]] = mapped_column(JSON)
    corrected_call: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class ToolLog(Base):
    """One tool call of a turn with its arguments, result and status, or the server's confirm and cancel actions."""
    __tablename__ = "tool_log"
    __table_args__ = (CheckConstraint(_one_of("status", TOOL_STATUSES), name="ck_tool_log_status"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    message_id: Mapped[int | None] = mapped_column(ForeignKey("messages.id"), index=True)
    family_id: Mapped[int] = mapped_column(ForeignKey("families.id"))
    member_id: Mapped[int] = mapped_column(ForeignKey("members.id"))
    step: Mapped[int] = mapped_column(Integer)
    tool_name: Mapped[str] = mapped_column(String(50))
    arguments: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(25))
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    model: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class LlmCall(Base):
    """One HTTP attempt to the LLM with its status, latency and tokens (§6.3), written from `on_attempt`."""
    __tablename__ = "llm_calls"

    id: Mapped[int] = mapped_column(primary_key=True)
    message_id: Mapped[int | None] = mapped_column(ForeignKey("messages.id"), index=True)
    model: Mapped[str] = mapped_column(String(100))
    step: Mapped[int] = mapped_column(Integer)
    attempt: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20))
    http_status: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    prompt_tokens: Mapped[int | None] = mapped_column(Integer)
    completion_tokens: Mapped[int | None] = mapped_column(Integer)
    reasoning_tokens: Mapped[int | None] = mapped_column(Integer)  # part of completion_tokens (§6.3)
    cached_tokens: Mapped[int | None] = mapped_column(Integer)  # part of prompt_tokens (§6.3)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
