from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from extensions import db
from sqlalchemy import (Boolean, CheckConstraint, DateTime, Enum, ForeignKey, Index, Integer, JSON, Numeric, String,Text, UniqueConstraint, func, )
from sqlalchemy.orm import Mapped, mapped_column
from werkzeug.security import check_password_hash, generate_password_hash

MAPPING_TYPES = ("one_to_one", "one_to_many", "many_to_one", "native_python", "missing",)

VERIFICATION_STATUSES = ("pending_review", "auto_approved", "manually_approved", "rejected",)


class User(db.Model):
    __bind_key__ = "member"
    __tablename__ = "user"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    username: Mapped[str] = mapped_column(String(50), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="user")
    _password: Mapped[str] = mapped_column(String(200), nullable=False)

    __table_args__ = (
        CheckConstraint("role IN ('admin', 'user')", name="ck_user_role"),
    )

    def __init__(self, *args: Any, **kwargs: Any):
        password = kwargs.pop("password", None)
        super().__init__(**kwargs)
        if password is not None:
            self.password = password

    @property
    def password(self) -> str:
        return self._password

    @password.setter
    def password(self, raw_password: str) -> None:
        self._password = generate_password_hash(raw_password)

    def check_password(self, raw_password: str) -> bool:
        return check_password_hash(self._password, raw_password)


class class_mapping(db.Model):
    __tablename__ = "class_mapping"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    gee_class: Mapped[str] = mapped_column(String(50), nullable=False)
    oge_class: Mapped[str | None] = mapped_column(String(50))
    is_valid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    remark: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        UniqueConstraint("gee_class", "oge_class", name="uq_class_mapping_gee_oge"),
        CheckConstraint("is_valid IN (0, 1)", name="ck_class_mapping_is_valid"),
        Index("idx_class_mapping_gee_class", "gee_class"),
        Index("idx_class_mapping_oge_class", "oge_class"),
    )


class gee_api_info(db.Model):
    __tablename__ = "gee_api_info"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    api_full_name: Mapped[str] = mapped_column(String(200), nullable=False, unique=True)
    class_name: Mapped[str] = mapped_column(String(50), nullable=False)
    method_name: Mapped[str | None] = mapped_column(String(100))
    return_type: Mapped[str | None] = mapped_column(String(50))
    arg_types: Mapped[list[str] | None] = mapped_column(JSON)
    arg_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    description: Mapped[str | None] = mapped_column(Text)
    is_analytical: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.current_timestamp(),
    )

    __table_args__ = (
        CheckConstraint("is_analytical IN (0, 1)", name="ck_gee_api_info_is_analytical"),
        Index("idx_gee_api_info_class_name", "class_name"),
        Index("idx_gee_api_info_is_analytical", "is_analytical"),
    )


class oge_api_info(db.Model):
    __tablename__ = "oge_api_info"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    api_name: Mapped[str] = mapped_column(String(200), nullable=False, unique=True)
    catalog_id: Mapped[int | None] = mapped_column(Integer)
    catalog_name: Mapped[str | None] = mapped_column(String(100))
    input_types: Mapped[list[str] | None] = mapped_column(JSON)
    output_type: Mapped[str | None] = mapped_column(String(50))
    description: Mapped[str | None] = mapped_column(Text)
    is_custom_model: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_deprecated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_general_purpose: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    raw_definition_json: Mapped[dict[str, Any] | list[Any] | None] = mapped_column(JSON)
    sampleCode: Mapped[str | None] = mapped_column(String(10000))

    __table_args__ = (
        CheckConstraint("is_custom_model IN (0, 1)", name="ck_oge_api_info_is_custom_model"),
        CheckConstraint("is_deprecated IN (0, 1)", name="ck_oge_api_info_is_deprecated"),
        CheckConstraint(
            "is_general_purpose IN (0, 1)",
            name="ck_oge_api_info_is_general_purpose",
        ),
        Index("idx_oge_api_info_catalog_id", "catalog_id"),
        Index("idx_oge_api_info_output_type", "output_type"),
        Index(
            "idx_oge_api_info_filter_flags",
            "is_custom_model",
            "is_deprecated",
            "is_general_purpose",
        ),
    )


class mapping_candidates(db.Model):
    __tablename__ = "mapping_candidates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    gee_api_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("gee_api_info.id", ondelete="CASCADE"),
        nullable=False,
    )
    oge_api_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("oge_api_info.id", ondelete="CASCADE"),
        nullable=False,
    )
    candidate_rank: Mapped[int] = mapped_column(Integer, nullable=False)
    match_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    score_detail: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    match_reason: Mapped[str | None] = mapped_column(String(50))

    __table_args__ = (
        UniqueConstraint(
            "gee_api_id",
            "oge_api_id",
            name="uq_mapping_candidates_gee_oge",
        ),
        Index("idx_mapping_candidates_gee_api_id", "gee_api_id"),
        Index("idx_mapping_candidates_oge_api_id", "oge_api_id"),
    )


class operator_mapping(db.Model):
    __tablename__ = "operator_mapping"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    gee_api_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("gee_api_info.id", ondelete="CASCADE"),
        nullable=False,
    )
    oge_api_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("oge_api_info.id", ondelete="SET NULL"),
    )
    mapping_type: Mapped[str] = mapped_column(
        Enum(
            *MAPPING_TYPES,
            name="operator_mapping_type",
            native_enum=False,
            create_constraint=True,
            validate_strings=True,
        ),
        nullable=False,
    )
    combo_steps: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON)
    native_python_code: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    llm_judge_detail: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    verification_status: Mapped[str] = mapped_column(
        Enum(
            *VERIFICATION_STATUSES,
            name="operator_mapping_verification_status",
            native_enum=False,
            create_constraint=True,
            validate_strings=True,
        ),
        nullable=False,
        default="pending_review",
    )
    review_comment: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        Index("idx_operator_mapping_gee_api_id", "gee_api_id"),
        Index("idx_operator_mapping_oge_api_id", "oge_api_id"),
    )


class conversion_runs(db.Model):
    __bind_key__ = "member"
    __tablename__ = "conversion_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("user.id", ondelete="SET NULL"),
    )
    username: Mapped[str | None] = mapped_column(String(50))
    case_name: Mapped[str | None] = mapped_column(String(200))
    gee_code: Mapped[str] = mapped_column(Text, nullable=False)
    engine: Mapped[str | None] = mapped_column(String(50))
    llm_model: Mapped[str | None] = mapped_column(String(50))
    final_oge_code: Mapped[str | None] = mapped_column(Text)
    match_rate: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    feasibility: Mapped[str | None] = mapped_column(String(50))
    raw_result_json: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.current_timestamp(),
    )

    __table_args__ = (
        Index("idx_conversion_runs_user_id", "user_id"),
        Index("idx_conversion_runs_created_at", "created_at"),
    )

    steps: Mapped[list["conversion_steps"]] = db.relationship(
        "conversion_steps",
        back_populates="run",
        cascade="all, delete-orphan",
        order_by="conversion_steps.step_index",
    )


class conversion_steps(db.Model):
    __bind_key__ = "member"
    __tablename__ = "conversion_steps"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("conversion_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    step_index: Mapped[int] = mapped_column(Integer, nullable=False)
    step_description: Mapped[str | None] = mapped_column(Text)
    gee_code_snippet: Mapped[str] = mapped_column(Text, nullable=False)
    gee_operators_json: Mapped[str | None] = mapped_column(Text)
    mapping_result_json: Mapped[str | None] = mapped_column(Text)
    semantic_analysis: Mapped[str | None] = mapped_column(Text)
    oge_code: Mapped[str | None] = mapped_column(Text)
    feasibility: Mapped[str | None] = mapped_column(String(50))
    missing_apis_json: Mapped[str | None] = mapped_column(Text)
    raw_llm_result_json: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.current_timestamp(),
    )

    __table_args__ = (
        UniqueConstraint("run_id", "step_index", name="uq_conversion_steps_run_step"),
        Index("idx_conversion_steps_run_id", "run_id"),
    )

    run: Mapped["conversion_runs"] = db.relationship(
        "conversion_runs",
        back_populates="steps",
    )


