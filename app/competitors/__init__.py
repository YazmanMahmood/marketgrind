"""Competitor intelligence: who a business watches, and what they did.

Two rules shape every file here, and both are enforced by the schema rather
than by anybody remembering them.

**A suggestion is a question.** A company name the model proposes is stored
with `status = SUGGESTED`. In that state it is not counted, not matched, not
compared and produces nothing. It appears in one place -- a list asking "are
these your competitors?" -- until a person answers.

**A claim needs a sentence.** `company_developments.article_id` is NOT NULL,
so there is no way to record that a company did something without the article
that said so. The evidence sentence is stored with it and shown beneath it.
Where we have nothing, the interface says "Not reported" rather than guessing,
because a competitor profile with invented detail is worse than an empty one:
it is the kind of wrong somebody acts on.

Nothing here holds revenue, market share or valuation unless an article
printed the figure.
"""

from app.competitors import discovery, timeline

__all__ = ["discovery", "timeline"]
