"""Checking the model's numbers against the article they came from.

The brief's architecture rule is that the LLM must not invent numbers. Saying
so in the prompt is necessary but not sufficient -- a prompt is a request, and
a model under pressure will occasionally oblige by calculating a figure that
reads perfectly plausibly and appears nowhere in the source.

So every figure is checked here before it is stored. The check is simple and
hard to argue with: pull every number out of the article text, and require
that the model's figure is one of them. A figure that is not in the article
did not come from the article.

What happens to a figure that fails is deliberate. The *field* is dropped, not
the fact. If an article says "to Rs253.50 from Rs251.50" and the model helpfully
reports `magnitude: 2`, then 251.5 and 253.5 are kept and the magnitude is
discarded -- and Phase 8 subtracts the two in Python, which is where that
subtraction belonged. We lose nothing and the rule holds.

A fact whose evidence sentence is not in the article is dropped entirely. That
is not a rounding error; it means the model is describing something that was
not there.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal

from app.analysis.schema import FactOut

#: Numbers in the article text: 253.50, 1,234, 11, -0.5.
_NUMBER_IN_TEXT = re.compile(r"-?\d[\d,]*(?:\.\d+)?")

_WORD = re.compile(r"[a-z0-9]+")

#: How much of the evidence sentence has to be present in the article for us
#: to accept that it came from there. Not 1.0: trafilatura normalises quotes
#: and spacing, and a translated article is compared against its translation,
#: which the model may word slightly differently from the copy it was given.
EVIDENCE_OVERLAP_THRESHOLD = 0.6

#: Below this many words an evidence "sentence" is too short to verify
#: meaningfully -- almost any short phrase overlaps something.
MIN_EVIDENCE_WORDS = 4


@dataclass
class FactVerdict:
    """What survived verification for one fact, and what did not."""

    fact: FactOut | None
    dropped_fields: list[str] = field(default_factory=list)
    reason: str | None = None

    @property
    def kept(self) -> bool:
        return self.fact is not None


@dataclass
class VerificationReport:
    """The outcome for a whole article's worth of facts."""

    facts: list[FactOut] = field(default_factory=list)
    dropped_facts: int = 0
    dropped_fields: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)

    @property
    def anything_dropped(self) -> bool:
        return bool(self.dropped_facts or self.dropped_fields)


def numbers_in(text: str) -> set[Decimal]:
    """Every number that appears in the text, as Decimals.

    Comparing as Decimals rather than as strings is what makes "Rs253.50" and
    253.5 the same number, which they are. Doing it the other way round means
    writing out every way a Pakistani newspaper might format a rupee figure,
    and there are more of those than anyone would like.
    """
    found: set[Decimal] = set()
    if not text:
        return found
    for match in _NUMBER_IN_TEXT.finditer(text):
        try:
            found.add(Decimal(match.group(0).replace(",", "")))
        except Exception:
            continue
    return found


def _words(text: str) -> set[str]:
    return set(_WORD.findall(text.lower()))


def evidence_supported(evidence: str, haystack: str) -> bool:
    """Does this sentence plausibly come from this article?

    Word overlap rather than substring matching, for the reasons in
    EVIDENCE_OVERLAP_THRESHOLD. Numbers count as words here, which is the
    point: a sentence that matches on prose but whose figure is absent will
    still fail on the figure, through `verify_fact`.
    """
    evidence_words = _words(evidence)
    if len(evidence_words) < MIN_EVIDENCE_WORDS:
        return False
    article_words = _words(haystack)
    if not article_words:
        return False
    overlap = len(evidence_words & article_words) / len(evidence_words)
    return overlap >= EVIDENCE_OVERLAP_THRESHOLD


def verify_fact(fact: FactOut, haystack: str, article_numbers: set[Decimal]) -> FactVerdict:
    """Check one fact against the article text."""
    if not fact.evidence:
        return FactVerdict(None, reason="no evidence sentence")

    if not evidence_supported(fact.evidence, haystack):
        return FactVerdict(None, reason="evidence sentence is not in the article")

    dropped: list[str] = []
    kept = fact.model_copy()

    for name in ("magnitude", "previous_value", "new_value"):
        value = getattr(kept, name)
        if value is None:
            continue
        if not _number_present(value, article_numbers):
            setattr(kept, name, None)
            dropped.append(f"{name}={value}")

    # A fact with nothing left but a commodity name says nothing. Direction
    # alone is still worth keeping -- "diesel prices fell" is real information
    # and the product can say exactly that without a number.
    if kept.is_empty:
        return FactVerdict(
            None,
            dropped_fields=dropped,
            reason="no figure in the fact appears in the article",
        )

    return FactVerdict(kept, dropped_fields=dropped)


def _number_present(value: Decimal, article_numbers: set[Decimal]) -> bool:
    """Is this figure in the article?

    Exact match on the normalised value, with one allowance: a figure the
    model wrote to fewer decimal places than the article did (253.5 against
    253.50) is the same figure, and Decimal equality already treats it so.
    The second check covers the reverse, where the model added precision the
    article did not have.
    """
    if value in article_numbers:
        return True
    return any(
        candidate == value or candidate.normalize() == value.normalize()
        for candidate in article_numbers
    )


def verify_facts(
    facts: list[FactOut],
    title: str,
    body: str | None = None,
    translated_body: str | None = None,
) -> VerificationReport:
    """Check every fact from one article.

    The text checked against is whatever the model was actually shown. For a
    translated article that is the English translation, not the Urdu original
    -- checking an English evidence sentence against Urdu source text would
    fail every time and tell us nothing.
    """
    haystack = "\n".join(part for part in (title, translated_body or body) if part)
    article_numbers = numbers_in(haystack)

    report = VerificationReport()
    for fact in facts:
        verdict = verify_fact(fact, haystack, article_numbers)
        report.dropped_fields.extend(verdict.dropped_fields)
        if verdict.kept:
            report.facts.append(verdict.fact)
        else:
            report.dropped_facts += 1
            if verdict.reason:
                report.reasons.append(verdict.reason)
    return report
