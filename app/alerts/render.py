"""Turning matches into an email.

Email HTML is not web HTML. Outlook renders with Word's engine, Gmail strips
`<style>` blocks in some contexts, and flexbox and grid are unreliable
everywhere. So the templates here use tables and inline styles, which is
twenty-year-old markup and still the only thing that works.

The colours are inlined from `app/design/tokens.py`, so an email and the site
cannot drift apart. That requirement -- a stylesheet is not available, the
values must be literal -- is the reason the tokens live in Python at all.

Every message is built in both HTML and plain text. The text version is not a
courtesy: it is what a text-only client shows, what some screen readers
prefer, and a significant part of what keeps the message out of a spam folder.
"""

from __future__ import annotations

import datetime as dt

from app.alerts.tokens import preferences_url, unsubscribe_url
from app.config import get_settings
from app.design.tokens import COLOURS, tone_for_urgency
from app.models.content import Article
from app.models.matching import Match
from app.models.user import User
from app.timezones import label_for, zone_for
from app.web.templates import templates

#: Tone name -> the two colours an email uses for it. Resolved here rather
#: than in the template, because a Jinja expression that digs into a dict of
#: dicts is harder to read than a lookup with a name.
TONE_COLOURS: dict[str, tuple[str, str]] = {
    "danger": (COLOURS["danger-subtle"], COLOURS["danger-text"]),
    "warning": (COLOURS["warning-subtle"], COLOURS["warning-text"]),
    "success": (COLOURS["success-subtle"], COLOURS["success-text"]),
    "info": (COLOURS["info-subtle"], COLOURS["info-text"]),
    "brand": (COLOURS["brand-subtle"], COLOURS["brand-text"]),
    "plain": (COLOURS["surface-sunken"], COLOURS["text-muted"]),
}

#: Why each article is in the message, in the words the reader will recognise.
#: One entry per MatchReason, and `tests/test_alerts.py` checks that it stays
#: so: three of the six reasons were missing for a while, and half of every
#: digest read "it matched cement" -- which told the reader nothing about
#: which of their settings had put it there.
REASON_WORDING = {
    "company": "you track {value}",
    "dependency": "it is about {value}, which you buy or sell",
    "city": "it affects {value}",
    "industry": "it is about your sector, {value}",
    "keyword": "the headline mentions “{value}”",
    "topic": "you follow {value}",
    "saved_search": "it matches your saved search “{value}”",
}


def base_url() -> str:
    """Where links in an email point.

    From APP_BASE_URL, falling back to localhost in development. A digest with
    links to localhost is obviously wrong the moment anyone reads it, which is
    better than links that look right and go nowhere.
    """
    settings = get_settings()
    return settings.app_base_url.rstrip("/") or f"http://localhost:{settings.app_port}"


def explain(match: Match | None) -> str:
    """Why an article is in the message, in the reader's own terms.

    `None` is a real case, not a guard: a past issue is rebuilt from its
    `notification_items`, and the match row that put an article there may
    since have been pruned. The sentence then says only what is still
    known to be true.
    """
    if match is None:
        return "it matched what you asked us to watch at the time"
    if match.reason.value == "company":
        from app.users.relationships import company_reason

        return company_reason(match)
    template = REASON_WORDING.get(match.reason.value, "it matched {value}")
    return template.format(value=match.matched_value)


def _context(user: User, link_target: str | None = None) -> dict:
    root = base_url()
    zone = zone_for(user)
    return {
        # Which clock every time in the message is read on. The footer
        # names it, because "8 am" without a zone is a guess for a reader
        # whose business is not where the server is.
        "timezone_label": label_for(zone),
        # Set when the message is shown inside a frame on the site rather
        # than in a mail client, so a link leaves the frame instead of
        # loading the whole app inside it.
        "link_target": link_target,
        "user": user,
        "colours": COLOURS,
        "tone_colours": TONE_COLOURS,
        "base_url": root,
        "unsubscribe": unsubscribe_url(user.id, root),
        "preferences": preferences_url(user.id, root),
        "explain": explain,
        "tone_for_urgency": tone_for_urgency,
        "today": dt.datetime.now(zone),
    }


def _render(name: str, context: dict) -> str:
    return templates.env.get_template(f"email/{name}").render(**context)


def digest_subject(pairs: list[tuple[Match, Article]], when: dt.datetime) -> str:
    """A subject line that says something before the message is opened.

    "Your daily digest" tells a reader nothing and teaches them to ignore it.
    The top story and a count tell them whether to open it now or later.
    """
    if not pairs:
        return f"MarketGrind — {when:%d %b}"

    lead = pairs[0][1]
    headline = lead.display_title.strip()
    if len(headline) > 70:
        headline = headline[:69].rsplit(" ", 1)[0] + "…"

    others = len(pairs) - 1
    if others <= 0:
        return headline
    return f"{headline} (+{others} more)"


def render_digest(
    user: User,
    pairs: list[tuple[Match | None, Article]],
    findings: list | None = None,
    *,
    when: dt.datetime | None = None,
    link_target: str | None = None,
) -> tuple[str, str, str, str]:
    """Returns (subject, html, text, unsubscribe_url).

    `findings` are what the companies this reader watches said about
    themselves on their own channels since the last digest -- read by a
    model from their posts, never confirmed by anyone, and the templates say
    so. They come after the news, because a newspaper's report of a price
    rise outranks a competitor's own announcement of a sale.

    `when` is the moment the issue is dated: now for a message about to go,
    the original send time when a past issue is read again on the site. The
    greeting and the masthead date follow it, so an issue from Tuesday does
    not say good morning on Thursday.
    """
    when = (when or dt.datetime.now(dt.UTC)).astimezone(zone_for(user))
    context = _context(user, link_target=link_target)
    findings = list(findings or [])

    high = [(m, a) for m, a in pairs if a.effective_urgency and a.effective_urgency.value == "high"]
    rest = [(m, a) for m, a in pairs if (m, a) not in high]

    if pairs:
        subject = digest_subject(pairs, when)
    else:
        subject = (
            f"{len(findings)} thing{'' if len(findings) == 1 else 's'} your "
            f"competitors announced -- {when.strftime('%d %b')}"
        )

    context.update(
        {
            "pairs": pairs,
            "high": high,
            "rest": rest,
            "findings": findings,
            "when": when,
            "subject": subject,
        }
    )

    return (
        context["subject"],
        _render("digest.html", context),
        _render("digest.txt", context),
        context["unsubscribe"],
    )


def render_immediate(
    user: User, match: Match, article: Article
) -> tuple[str, str, str, str]:
    context = _context(user)
    headline = article.display_title.strip()
    subject = headline if len(headline) <= 80 else headline[:79].rsplit(" ", 1)[0] + "…"

    context.update(
        {
            "match": match,
            "article": article,
            "subject": subject,
            "when": dt.datetime.now(zone_for(user)),
        }
    )

    return (
        subject,
        _render("immediate.html", context),
        _render("immediate.txt", context),
        context["unsubscribe"],
    )
