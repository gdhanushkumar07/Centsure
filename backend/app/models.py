"""SQLAlchemy 2 ORM models aligned with DATABASE_DESIGN.md."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import (
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def new_id() -> str:
    return str(uuid4())


def utc_now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


class Family(Base):
    __tablename__ = "families"

    id: Mapped[str] = mapped_column(Text, primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(Text, nullable=False, default=utc_now)


class Member(Base):
    __tablename__ = "members"
    __table_args__ = (
        CheckConstraint(
            "relation IN ('self','spouse','parent','adult_child','minor_child','sons_wife')",
            name="ck_members_relation",
        ),
        Index("ix_members_family", "family_id"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True, default=new_id)
    family_id: Mapped[str] = mapped_column(Text, ForeignKey("families.id"), nullable=False)
    display_name: Mapped[str] = mapped_column(Text, nullable=False)
    relation: Mapped[str] = mapped_column(Text, nullable=False)
    date_of_birth: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_resident: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[str] = mapped_column(Text, nullable=False, default=utc_now)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('head','member')", name="ck_users_role"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True, default=new_id)
    family_id: Mapped[str] = mapped_column(Text, ForeignKey("families.id"), nullable=False)
    member_id: Mapped[str | None] = mapped_column(Text, ForeignKey("members.id"), nullable=True)
    display_name: Mapped[str] = mapped_column(Text, nullable=False, default="")
    role: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(Text, nullable=False, default=utc_now)


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("family_id", "sha256", name="uq_documents_family_sha256"),
        CheckConstraint(
            "status IN ('uploaded','extracted','needs_review','ready','failed')",
            name="ck_documents_status",
        ),
        Index("ix_documents_scope", "family_id", "member_id", "status"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True, default=new_id)
    family_id: Mapped[str] = mapped_column(Text, ForeignKey("families.id"), nullable=False)
    member_id: Mapped[str | None] = mapped_column(Text, ForeignKey("members.id"), nullable=True)
    uploaded_by: Mapped[str | None] = mapped_column(Text, ForeignKey("users.id"), nullable=True)
    original_name: Mapped[str] = mapped_column(Text, nullable=False)
    stored_path: Mapped[str] = mapped_column(Text, nullable=False)
    sha256: Mapped[str] = mapped_column(Text, nullable=False)
    doc_type: Mapped[str] = mapped_column(Text, nullable=False)
    parser_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    parser_version: Mapped[str | None] = mapped_column(Text, nullable=True)
    as_of_date: Mapped[str | None] = mapped_column(Text, nullable=True)
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="uploaded")
    status_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(Text, nullable=False, default=utc_now)


class TaxProfileRow(Base):
    __tablename__ = "tax_profiles"
    __table_args__ = (
        UniqueConstraint("member_id", "tax_year", name="uq_tax_profiles_member_year"),
        CheckConstraint("regime IN ('new','old') OR regime IS NULL", name="ck_tp_regime"),
        CheckConstraint("source IN ('document','user_stated')", name="ck_tp_source"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True, default=new_id)
    family_id: Mapped[str] = mapped_column(Text, ForeignKey("families.id"), nullable=False)
    member_id: Mapped[str] = mapped_column(Text, ForeignKey("members.id"), nullable=False)
    tax_year: Mapped[str] = mapped_column(Text, nullable=False)
    regime: Mapped[str | None] = mapped_column(Text, nullable=True)
    salary_gross_paise: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pension_gross_paise: Mapped[int | None] = mapped_column(Integer, nullable=True)
    other_interest_paise: Mapped[int | None] = mapped_column(Integer, nullable=True)
    deductions_paise: Mapped[int | None] = mapped_column(Integer, nullable=True)
    has_special_rate_income: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    document_id: Mapped[str | None] = mapped_column(
        Text, ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )
    updated_at: Mapped[str] = mapped_column(Text, nullable=False, default=utc_now)


class Page(Base):
    __tablename__ = "pages"
    __table_args__ = (
        UniqueConstraint("document_id", "page_no", name="uq_pages_doc_page"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True, default=new_id)
    document_id: Mapped[str] = mapped_column(
        Text, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    page_no: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str | None] = mapped_column(Text, nullable=True)
    width: Mapped[float | None] = mapped_column(Float, nullable=True)
    height: Mapped[float | None] = mapped_column(Float, nullable=True)


class Chunk(Base):
    __tablename__ = "chunks"
    __table_args__ = (
        Index("ix_chunks_scope", "family_id", "member_id"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True, default=new_id)
    family_id: Mapped[str] = mapped_column(Text, ForeignKey("families.id"), nullable=False)
    member_id: Mapped[str | None] = mapped_column(Text, ForeignKey("members.id"), nullable=True)
    document_id: Mapped[str] = mapped_column(
        Text, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    page_no: Mapped[int] = mapped_column(Integer, nullable=False)
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(Text, nullable=True)


class ExtractedRecord(Base):
    __tablename__ = "extracted_records"

    id: Mapped[str] = mapped_column(Text, primary_key=True, default=new_id)
    family_id: Mapped[str] = mapped_column(Text, ForeignKey("families.id"), nullable=False)
    member_id: Mapped[str | None] = mapped_column(Text, ForeignKey("members.id"), nullable=True)
    document_id: Mapped[str] = mapped_column(
        Text, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    record_type: Mapped[str] = mapped_column(Text, nullable=False)
    entity_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(Text, nullable=False, default=utc_now)


class ExtractedField(Base):
    __tablename__ = "extracted_fields"
    __table_args__ = (
        CheckConstraint(
            "value_type IN ('paise','bps','date','text','int','decimal')",
            name="ck_fields_value_type",
        ),
        CheckConstraint(
            "validation_status IN ('passed','warning','error','corrected','confirmed','rejected')",
            name="ck_fields_validation_status",
        ),
        Index("ix_fields_record", "record_id", "name"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True, default=new_id)
    record_id: Mapped[str] = mapped_column(
        Text, ForeignKey("extracted_records.id", ondelete="CASCADE"), nullable=False
    )
    family_id: Mapped[str] = mapped_column(Text, ForeignKey("families.id"), nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    raw_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    normalized_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    value_type: Mapped[str] = mapped_column(Text, nullable=False)
    page_no: Mapped[int | None] = mapped_column(Integer, nullable=True)
    bbox_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    validation_status: Mapped[str] = mapped_column(Text, nullable=False, default="passed")
    validation_messages_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(Text, nullable=False, default=utc_now)


class FieldReview(Base):
    __tablename__ = "field_reviews"
    __table_args__ = (
        CheckConstraint("action IN ('confirm','correct','reject')", name="ck_reviews_action"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True, default=new_id)
    field_id: Mapped[str] = mapped_column(
        Text, ForeignKey("extracted_fields.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(Text, ForeignKey("users.id"), nullable=False)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    old_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    new_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(Text, nullable=False, default=utc_now)


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (
        UniqueConstraint(
            "family_id", "institution", "kind", "masked_number",
            name="uq_accounts_identity",
        ),
        CheckConstraint("kind IN ('bank','fd','mf')", name="ck_accounts_kind"),
        Index("ix_accounts_scope", "family_id", "member_id", "kind"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True, default=new_id)
    family_id: Mapped[str] = mapped_column(Text, ForeignKey("families.id"), nullable=False)
    member_id: Mapped[str] = mapped_column(Text, ForeignKey("members.id"), nullable=False)
    institution: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    masked_number: Mapped[str] = mapped_column(Text, nullable=False)
    balance_paise: Mapped[int | None] = mapped_column(Integer, nullable=True)
    as_of_date: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_record_id: Mapped[str | None] = mapped_column(
        Text, ForeignKey("extracted_records.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[str] = mapped_column(Text, nullable=False, default=utc_now)


class FixedDepositRow(Base):
    __tablename__ = "fixed_deposits"
    __table_args__ = (
        CheckConstraint(
            "payout IN ('monthly','quarterly','annual','cumulative') OR payout IS NULL",
            name="ck_fd_payout",
        ),
    )

    account_id: Mapped[str] = mapped_column(
        Text, ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
    principal_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    rate_bps: Mapped[int] = mapped_column(Integer, nullable=False)
    payout: Mapped[str | None] = mapped_column(Text, nullable=True)
    start_date: Mapped[str | None] = mapped_column(Text, nullable=True)
    maturity_date: Mapped[str | None] = mapped_column(Text, nullable=True)
    premature_penalty_bps: Mapped[int | None] = mapped_column(Integer, nullable=True)
    held_period_rate_bps: Mapped[int | None] = mapped_column(Integer, nullable=True)
    as_of_date: Mapped[str | None] = mapped_column(Text, nullable=True)


class MFHoldingRow(Base):
    __tablename__ = "mf_holdings"

    id: Mapped[str] = mapped_column(Text, primary_key=True, default=new_id)
    account_id: Mapped[str] = mapped_column(
        Text, ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False
    )
    family_id: Mapped[str] = mapped_column(Text, ForeignKey("families.id"), nullable=False)
    scheme_name: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str | None] = mapped_column(Text, nullable=True)
    units: Mapped[str | None] = mapped_column(Text, nullable=True)
    nav: Mapped[str | None] = mapped_column(Text, nullable=True)
    market_value_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    valuation_date: Mapped[str] = mapped_column(Text, nullable=False)


class BankTransactionRow(Base):
    __tablename__ = "bank_transactions"
    __table_args__ = (
        Index("ix_txn_account_date", "account_id", "txn_date"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True, default=new_id)
    account_id: Mapped[str] = mapped_column(
        Text, ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False
    )
    family_id: Mapped[str] = mapped_column(Text, ForeignKey("families.id"), nullable=False)
    txn_date: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    debit_paise: Mapped[int | None] = mapped_column(Integer, nullable=True)
    credit_paise: Mapped[int | None] = mapped_column(Integer, nullable=True)
    balance_paise: Mapped[int | None] = mapped_column(Integer, nullable=True)
    page_no: Mapped[int | None] = mapped_column(Integer, nullable=True)
    bbox_json: Mapped[str | None] = mapped_column(Text, nullable=True)


class Conflict(Base):
    __tablename__ = "conflicts"
    __table_args__ = (
        CheckConstraint("status IN ('open','resolved','dismissed')", name="ck_conflicts_status"),
        Index("ix_conflicts_open", "family_id", "status"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True, default=new_id)
    family_id: Mapped[str] = mapped_column(Text, ForeignKey("families.id"), nullable=False)
    entity_key: Mapped[str] = mapped_column(Text, nullable=False)
    field_name: Mapped[str] = mapped_column(Text, nullable=False)
    field_a_id: Mapped[str] = mapped_column(
        Text, ForeignKey("extracted_fields.id", ondelete="CASCADE"), nullable=False
    )
    field_b_id: Mapped[str] = mapped_column(
        Text, ForeignKey("extracted_fields.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, default="open")
    chosen_field_id: Mapped[str | None] = mapped_column(
        Text, ForeignKey("extracted_fields.id", ondelete="SET NULL"), nullable=True
    )
    resolved_by: Mapped[str | None] = mapped_column(Text, ForeignKey("users.id"), nullable=True)
    resolved_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_at: Mapped[str | None] = mapped_column(Text, nullable=True)


class ChatSession(Base):
    __tablename__ = "chat_sessions"

    id: Mapped[str] = mapped_column(Text, primary_key=True, default=new_id)
    family_id: Mapped[str] = mapped_column(Text, ForeignKey("families.id"), nullable=False)
    user_id: Mapped[str] = mapped_column(Text, ForeignKey("users.id"), nullable=False)
    created_at: Mapped[str] = mapped_column(Text, nullable=False, default=utc_now)


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    __table_args__ = (
        CheckConstraint("role IN ('user','assistant')", name="ck_messages_role"),
        Index("ix_messages_session", "session_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(
        Text, ForeignKey("chat_sessions.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(Text, nullable=False)
    content: Mapped[str | None] = mapped_column(Text, nullable=True)
    intent: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str | None] = mapped_column(Text, nullable=True)
    answer_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    verifier_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[str] = mapped_column(Text, nullable=False, default=utc_now)


class RetrievalResult(Base):
    __tablename__ = "retrieval_results"
    __table_args__ = (
        CheckConstraint(
            "method IN ('sql','bm25','vector','rule')", name="ck_retrieval_method"
        ),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True, default=new_id)
    message_id: Mapped[str] = mapped_column(
        Text, ForeignKey("chat_messages.id", ondelete="CASCADE"), nullable=False
    )
    method: Mapped[str] = mapped_column(Text, nullable=False)
    source_type: Mapped[str] = mapped_column(Text, nullable=False)
    source_id: Mapped[str] = mapped_column(Text, nullable=False)
    rank: Mapped[int | None] = mapped_column(Integer, nullable=True)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)


class CalculationRun(Base):
    __tablename__ = "calculation_runs"

    id: Mapped[str] = mapped_column(Text, primary_key=True, default=new_id)
    message_id: Mapped[str] = mapped_column(
        Text, ForeignKey("chat_messages.id", ondelete="CASCADE"), nullable=False
    )
    formula_id: Mapped[str] = mapped_column(Text, nullable=False)
    inputs_json: Mapped[str] = mapped_column(Text, nullable=False)
    output_json: Mapped[str] = mapped_column(Text, nullable=False)
    rules_version: Mapped[str | None] = mapped_column(Text, nullable=True)
    engine_version: Mapped[str | None] = mapped_column(Text, nullable=True)


class Citation(Base):
    __tablename__ = "citations"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('field','chunk','rule','calculation','user_stated')",
            name="ck_citations_kind",
        ),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True, default=new_id)
    message_id: Mapped[str] = mapped_column(
        Text, ForeignKey("chat_messages.id", ondelete="CASCADE"), nullable=False
    )
    marker: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    source_id: Mapped[str] = mapped_column(Text, nullable=False)
    snapshot_json: Mapped[str] = mapped_column(Text, nullable=False)


class EvalCase(Base):
    __tablename__ = "eval_cases"
    __table_args__ = (
        CheckConstraint("split IN ('dev','holdout')", name="ck_eval_cases_split"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    dataset: Mapped[str] = mapped_column(Text, nullable=False)
    split: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(Text, nullable=False)
    spec_json: Mapped[str] = mapped_column(Text, nullable=False)


class EvalRun(Base):
    __tablename__ = "eval_runs"

    id: Mapped[str] = mapped_column(Text, primary_key=True, default=new_id)
    system: Mapped[str] = mapped_column(Text, nullable=False)
    split: Mapped[str] = mapped_column(Text, nullable=False)
    git_commit: Mapped[str | None] = mapped_column(Text, nullable=True)
    model: Mapped[str | None] = mapped_column(Text, nullable=True)
    rules_version: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[str | None] = mapped_column(Text, nullable=True)
    finished_at: Mapped[str | None] = mapped_column(Text, nullable=True)
    metrics_json: Mapped[str | None] = mapped_column(Text, nullable=True)


class EvalResult(Base):
    __tablename__ = "eval_results"
    __table_args__ = (
        Index("ix_results_run", "run_id", "outcome"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True, default=new_id)
    run_id: Mapped[str] = mapped_column(
        Text, ForeignKey("eval_runs.id", ondelete="CASCADE"), nullable=False
    )
    case_id: Mapped[str] = mapped_column(Text, ForeignKey("eval_cases.id"), nullable=False)
    outcome: Mapped[str] = mapped_column(Text, nullable=False)
    checks_json: Mapped[str] = mapped_column(Text, nullable=False)
    answer_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)


class LLMCache(Base):
    __tablename__ = "llm_cache"

    cache_key: Mapped[str] = mapped_column(Text, primary_key=True)
    model: Mapped[str] = mapped_column(Text, nullable=False)
    response_json: Mapped[str] = mapped_column(Text, nullable=False)
    tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[str] = mapped_column(Text, nullable=False, default=utc_now)
