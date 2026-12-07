"""The Business Impact Estimator's audit trail and its editable coefficients.

Two tables, and the reason for each matters:

**impact_estimates** stores the inputs *and* the output of every calculation.
Months from now, when a user asks "where did this number come from?", the
answer must be reconstructible exactly -- including from a profile they have
since edited and coefficients that have since been retuned. So the facts used
and a snapshot of the profile are written into the row, not looked up again.

**impact_coefficients** holds the tunable numbers the formulas multiply by, so
an admin can correct them without a code change or a deployment. The formulas
themselves stay in one documented Python file; only the dials live here.
"""

from __future__ import annotations

import datetime as dt

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.countries import DEFAULT_CURRENCY
from app.models.base import Base, TimestampMixin, vocab
from app.models.enums import Confidence, Topic


class ImpactEstimate(TimestampMixin, Base):
    """One "why this matters to you" calculation, with everything behind it."""

    __tablename__ = "impact_estimates"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    article_id: Mapped[int] = mapped_column(
        ForeignKey("articles.id", ondelete="CASCADE"), nullable=False
    )
    topic: Mapped[Topic] = mapped_column(vocab(Topic, "impact_topic"), nullable=False, index=True)

    # -- could we even estimate? -------------------------------------------
    # False when a required fact was missing. The user is then shown
    # "impact can't be estimated" and the reason, rather than a guess.
    estimated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    unestimable_reason: Mapped[str | None] = mapped_column(String(200))

    # -- the answer ---------------------------------------------------------
    # A range, never a single figure: the inputs are ranges themselves.
    # Positive numbers mean additional cost; negative means a saving.
    #
    # Denominated in `currency` below, not in rupees by assumption. The
    # amount and the unit it is counted in are stored together because an
    # estimate is an audit record: months from now somebody asks what a
    # figure meant, and "6,200" without its currency is not an answer.
    impact_low_amount: Mapped[float | None] = mapped_column(Numeric(18, 2))
    impact_high_amount: Mapped[float | None] = mapped_column(Numeric(18, 2))
    # ISO 4217, copied from the business profile at the moment the estimate
    # was made. Copied rather than joined, for the same reason the profile
    # snapshot beside it is stored: a business that later changes currency
    # must not retroactively change what an old estimate said.
    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        default=DEFAULT_CURRENCY,
        server_default=DEFAULT_CURRENCY,
    )
    # The same thing as a share of monthly cost, which is often more meaningful
    # to a small business than an absolute money figure.
    impact_low_pct: Mapped[float | None] = mapped_column(Numeric(8, 4))
    impact_high_pct: Mapped[float | None] = mapped_column(Numeric(8, 4))
    confidence: Mapped[Confidence | None] = mapped_column(vocab(Confidence, "impact_confidence"))
    # "immediate", "1-3 months", "6+ months".
    time_horizon: Mapped[str | None] = mapped_column(String(40))
    # Which channel is affected: cost, supply, demand, compliance.
    effect_channel: Mapped[str | None] = mapped_column(String(40))

    # -- what the user is shown ---------------------------------------------
    explanation: Mapped[str | None] = mapped_column(Text)
    # The assumptions, in plain language, as a JSON list of strings. Always
    # shown; an estimate without its assumptions is not honest.
    assumptions: Mapped[list | None] = mapped_column(JSONB)
    # Two or three concrete things the user could do. JSON list of strings.
    suggested_actions: Mapped[list | None] = mapped_column(JSONB)

    # -- the audit trail -----------------------------------------------------
    # Which formula produced this. Bump it whenever the arithmetic changes, so
    # old estimates stay explainable by the version that made them.
    formula_version: Mapped[str] = mapped_column(String(20), nullable=False, default="1")
    # The extracted_facts rows used, copied in full.
    facts_used: Mapped[dict | None] = mapped_column(JSONB)
    # The business profile as it was at calculation time.
    profile_snapshot: Mapped[dict | None] = mapped_column(JSONB)
    # The coefficient values used, so retuning them later does not make this
    # row unreproducible.
    coefficients_used: Mapped[dict | None] = mapped_column(JSONB)

    __table_args__ = (
        UniqueConstraint("user_id", "article_id", name="uq_impact_user_article"),
        Index("ix_impact_estimates_article", "article_id"),
    )


class ImpactCoefficient(TimestampMixin, Base):
    """One tunable number used by the formulas, editable by an admin.

    Example: for the fuel topic, the share of a transport cost line that
    actually moves with the pump price. Low and high give the width of the
    estimate range; the gap between them is the honest uncertainty.
    """

    __tablename__ = "impact_coefficients"

    id: Mapped[int] = mapped_column(primary_key=True)
    topic: Mapped[Topic] = mapped_column(
        vocab(Topic, "coefficient_topic"), nullable=False, index=True
    )
    # Machine name used by the formula, e.g. "fuel_passthrough".
    key: Mapped[str] = mapped_column(String(80), nullable=False)
    # Optional narrowing, so cement and textiles can differ on the same
    # coefficient. Empty string means "applies to every industry" -- an empty
    # string rather than NULL, because NULL does not work in a unique index.
    industry: Mapped[str] = mapped_column(String(80), nullable=False, default="")

    value_low: Mapped[float] = mapped_column(Numeric(10, 4), nullable=False)
    value_high: Mapped[float] = mapped_column(Numeric(10, 4), nullable=False)
    unit: Mapped[str | None] = mapped_column(String(40))
    # Plain-language explanation of what this number means and where it came
    # from. Shown in the admin editor so the next person is not guessing.
    description: Mapped[str | None] = mapped_column(Text)
    source_note: Mapped[str | None] = mapped_column(Text)

    updated_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    updated_by_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (UniqueConstraint("topic", "key", "industry", name="uq_coefficient_scope"),)
