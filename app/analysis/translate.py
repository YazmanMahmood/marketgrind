"""Urdu to English, before analysis.

Urdu sources are a large part of what Pakistani businesses actually read, so
they matter -- but they are kept switched off in sources.yaml until the
translation quality has been looked at by a person. That review is what
`translation_log` exists for: every attempt stores a short extract of the
original beside the English it produced, so the two can be read side by side
in the admin portal before a single Urdu alert reaches a customer.

Translation and analysis are two calls, not one. Asking a model to translate
and analyse in a single step produces analysis of a translation nobody ever
saw, which cannot be checked. Two calls cost more and are worth it: the
English text is stored, shown to the reviewer, and is the text the extracted
figures are verified against.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from app.analysis.groq_client import GroqClient, LlmResult
from app.analysis.prompts import TRANSLATION_SYSTEM_PROMPT, build_translation_prompt
from app.logging import get_logger
from app.models.enums import Language, LlmPurpose, TranslationStatus
from app.models.monitoring import TranslationLog

log = get_logger("translate")

#: How much of each text is kept in translation_log for the reviewer. Enough
#: to judge quality; not a second copy of the article.
SNIPPET_CHARS = 500


@dataclass
class TranslationResult:
    """The English text, and the record of how it was produced."""

    ok: bool
    title: str | None
    body: str | None
    llm: LlmResult
    error: str | None = None

    @property
    def status(self) -> TranslationStatus:
        return TranslationStatus.DONE if self.ok else TranslationStatus.FAILED

    def to_log(
        self,
        article_id: int | None,
        from_language: Language,
        original_title: str,
        original_body: str | None,
    ) -> TranslationLog:
        original = "\n".join(part for part in (original_title, original_body) if part)
        translated = "\n".join(part for part in (self.title, self.body) if part)
        return TranslationLog(
            article_id=article_id,
            from_language=from_language,
            to_language=Language.ENGLISH,
            status=self.status,
            started_at=self.llm.started_at,
            latency_ms=self.llm.latency_ms,
            original_snippet=original[:SNIPPET_CHARS] or None,
            translated_snippet=translated[:SNIPPET_CHARS] or None,
            error=(self.error or self.llm.error or None),
        )


def translate(
    client: GroqClient,
    title: str,
    body: str | None = None,
    max_tokens: int = 3000,
) -> TranslationResult:
    """Translate one article's headline and body into English.

    Never raises for an ordinary failure. A failed translation leaves the
    article marked FAILED and the original untouched, and the worker moves on
    -- it is retried on a later pass.
    """
    result = client.complete(
        system=TRANSLATION_SYSTEM_PROMPT,
        user=build_translation_prompt(title, body),
        purpose=LlmPurpose.TRANSLATION,
        json_object=True,
        # Translation is the one place where creativity is actively unwanted.
        temperature=0.0,
        max_tokens=max_tokens,
    )

    if not result.ok or not result.data:
        return TranslationResult(
            ok=False,
            title=None,
            body=None,
            llm=result,
            error=result.error or "translation returned nothing usable",
        )

    english_title = _clean(result.data.get("title"))
    english_body = _clean(result.data.get("body"))

    if not english_title:
        # A translation with no headline is not usable: the headline is what a
        # reader sees first and what matching runs against.
        return TranslationResult(
            ok=False,
            title=None,
            body=english_body,
            llm=result,
            error="translation returned no headline",
        )

    return TranslationResult(ok=True, title=english_title, body=english_body, llm=result)


def _clean(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    return text or None


def unreviewed_sample(session, limit: int = 20) -> list[TranslationLog]:
    """The most recent translations, for the admin review page in Phase 4.

    Here rather than in the admin module because it belongs with the thing it
    reads, and because the Phase 3 review needs it before the admin portal
    exists.
    """
    from sqlalchemy import select

    return list(
        session.scalars(
            select(TranslationLog)
            .order_by(TranslationLog.started_at.desc())
            .limit(limit)
        )
    )


def recent_failures(session, hours: int = 24) -> int:
    """How many translations failed recently. Feeds the Phase 9 incident check."""
    from sqlalchemy import func, select

    since = dt.datetime.now(dt.UTC) - dt.timedelta(hours=hours)
    return (
        session.scalar(
            select(func.count(TranslationLog.id)).where(
                TranslationLog.started_at >= since,
                TranslationLog.status == TranslationStatus.FAILED,
            )
        )
        or 0
    )
