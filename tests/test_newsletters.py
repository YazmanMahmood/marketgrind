"""The Newsletters page: the digest as it stands, and past issues read again.

What is decided here and nowhere else:

* the next issue on screen is composed by the sender's own function, so the
  preview and the email cannot disagree;
* "next at" is the reader's hour in the product's timezone, today or
  tomorrow, and absent when nothing will go;
* a past issue is dated the day it went, survives a pruned match row, and
  says it is a rebuild;
* every link an email carries points at a page the frontend actually serves.
"""

from __future__ import annotations

import datetime as dt
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.alerts import send as send_module
from app.alerts.render import explain, render_digest
from app.models.content import Article
from app.models.enums import (
    AnalysisStatus,
    Category,
    DeliveryStatus,
    EventType,
    Language,
    MatchReason,
    NotificationChannel,
    NotificationKind,
    Sentiment,
    SourceMethod,
    SourceStatus,
    Topic,
    TranslationStatus,
    Urgency,
)
from app.models.matching import Match, Notification
from app.models.source import Source
from app.models.user import User
from app.users import newsletters

NOW = dt.datetime.now(dt.UTC)
ROOT = Path(__file__).resolve().parents[1]
WEB_APP = ROOT / "web" / "app"
EMAIL_TEMPLATES = ROOT / "app" / "templates" / "email"


def _source() -> Source:
    return Source(
        id=1, slug="brecorder-com", name="Business Recorder", domain="brecorder.com",
        tier="2", tier_rank=20, category=Category.ECONOMY, language=Language.ENGLISH,
        method=SourceMethod.RSS, enabled=True, credibility=90, fetch_interval_minutes=30,
        timeout_seconds=30, max_retries=2, polite_delay_seconds=3, status=SourceStatus.OK,
        consecutive_failures=0,
    )


def _article(article_id: int = 42, urgency: Urgency = Urgency.HIGH, hours_ago: int = 2) -> Article:
    title = f"Story {article_id}"
    article = Article(
        id=article_id, source_id=1, url=f"https://www.brecorder.com/news/{article_id}",
        url_canonical=f"https://www.brecorder.com/news/{article_id}", url_hash=f"h{article_id}",
        title=title, title_key=title.lower(), published_at=NOW - dt.timedelta(hours=hours_ago),
        fetched_at=NOW, original_language=Language.ENGLISH,
        translation_status=TranslationStatus.NOT_NEEDED, analysis_status=AnalysisStatus.DONE,
        analysis_attempts=1, relevant=True, pakistan_relevant=True, topic=Topic.FUEL,
        category=Category.ENERGY, event_type=EventType.PRICE_CHANGE, urgency=urgency,
        sentiment=Sentiment.NEGATIVE, summary="A summary of ours.", overridden_by_admin=False,
    )
    article.source = _source()
    article.facts = []
    return article


def _match(article_id: int = 42) -> Match:
    return Match(
        id=article_id, user_id=7, article_id=article_id, reason=MatchReason.TOPIC,
        matched_value="fuel", matched_at=NOW,
    )


def _finding(headline: str = "Opened a second line at Pezu"):
    return SimpleNamespace(
        company=SimpleNamespace(name="Lucky Cement"), headline=headline,
        kind=SimpleNamespace(value="expansion"),
        verification=SimpleNamespace(value="reported"), evidence="",
        post=SimpleNamespace(
            url="https://www.instagram.com/p/C9abcDEF12/",
            profile=SimpleNamespace(platform=SimpleNamespace(value="instagram")),
        ),
    )


@pytest.fixture
def user() -> User:
    return User(
        id=7, email="owner@hussaintraders.pk", full_name="Imran Hussain",
        password_hash="x", digest_hour=8, digest_enabled=True,
    )


# -- the schedule ------------------------------------------------------------


def _local(hour: int, minute: int = 0) -> dt.datetime:
    from app.config import get_settings

    return dt.datetime(2026, 12, 9, hour, minute, tzinfo=get_settings().tz)


def test_the_next_issue_is_today_when_the_hour_is_still_ahead(user: User) -> None:
    assert newsletters.next_send_at(user, now=_local(6, 30)) == _local(8)


def test_the_next_issue_is_tomorrow_once_the_hour_has_passed(user: User) -> None:
    at = newsletters.next_send_at(user, now=_local(8, 0))
    assert at == _local(8) + dt.timedelta(days=1), "exactly on the hour counts as gone"


def test_the_hour_is_read_in_the_products_timezone_not_utc(user: User) -> None:
    """A reader who chose 8 means 8 where they are. The sender compares in
    that timezone; a page that compared in UTC would be five hours out
    and nobody would report it -- they would just stop opening the email."""
    at = newsletters.next_send_at(user, now=_local(6))
    assert at is not None
    assert at.hour == 8
    assert at.utcoffset() != dt.timedelta(0)


def test_no_time_is_promised_when_nothing_will_go(user: User) -> None:
    user.digest_enabled = False
    assert newsletters.next_send_at(user, now=_local(6)) is None

    user.digest_enabled = True
    user.email_suppressed_at = NOW
    user.email_suppressed_reason = "bounced"
    assert newsletters.next_send_at(user, now=_local(6)) is None
    schedule = newsletters.schedule_for(user, now=_local(6))
    assert schedule.suppressed and schedule.suppressed_reason == "bounced"
    assert schedule.enabled, "the setting is still on; the address is what stops it"


# -- the next issue ----------------------------------------------------------


def test_the_preview_is_composed_by_the_senders_own_function(
    monkeypatch: pytest.MonkeyPatch, user: User
) -> None:
    """One decision, two readers of it. If the page had its own query it
    would one day show an article the send then dropped."""
    pairs = [(_match(1), _article(1, Urgency.HIGH)), (_match(2), _article(2, Urgency.LOW))]
    calls: list = []

    def compose(db, who):
        calls.append(who)
        return pairs, [_finding()]

    monkeypatch.setattr(send_module, "compose_digest", compose)
    issue = newsletters.next_issue(object(), user)

    assert calls == [user]
    assert issue is not None
    assert (issue.item_count, issue.urgent_count, issue.finding_count) == (2, 1, 1)
    assert issue.subject.startswith("Story 1")
    assert "Story 2" in issue.html
    assert issue.window_days == send_module.DIGEST_WINDOW.days


def test_the_sender_uses_the_same_composition(monkeypatch: pytest.MonkeyPatch, user: User) -> None:
    """The other half of the promise: the send path goes through
    `compose_digest` too, so patching it reaches both."""
    rendered: list = []

    monkeypatch.setattr(send_module, "compose_digest", lambda db, who: ([], []))
    monkeypatch.setattr(
        send_module, "render_digest", lambda *a, **k: rendered.append(a) or ("", "", "", "")
    )
    stats = send_module.SendStats()
    send_module.send_digest_to(object(), user, provider=None, stats=stats)

    assert stats.skipped_nothing_to_say == 1
    assert rendered == [], "nothing to say, nothing rendered"


def test_nothing_to_say_is_no_issue_not_an_empty_one(
    monkeypatch: pytest.MonkeyPatch, user: User
) -> None:
    monkeypatch.setattr(send_module, "compose_digest", lambda db, who: ([], []))
    assert newsletters.next_issue(object(), user) is None


def test_an_embedded_issue_opens_links_outside_the_frame(user: User) -> None:
    _, html, _, _ = render_digest(user, [(_match(), _article())], link_target="_top")
    assert '<base target="_top">' in html

    _, html, _, _ = render_digest(user, [(_match(), _article())])
    assert "<base " not in html, "a mail client gets no base tag"


# -- past issues -------------------------------------------------------------


class _Db:
    """Enough of a Session for `rebuild`: one notification, its items."""

    def __init__(self, row: Notification | None, named: list[tuple]) -> None:
        self.row = row
        self.named = named

    def scalar(self, _stmt):
        return self.row

    def execute(self, _stmt):
        return SimpleNamespace(all=lambda: list(self.named))


def _sent(sent_at: dt.datetime, kind: NotificationKind = NotificationKind.DIGEST) -> Notification:
    row = Notification(
        id=5, user_id=7, channel=NotificationChannel.EMAIL, kind=kind,
        subject="Story 1 (+1 more)", item_count=2, status=DeliveryStatus.SENT, sent_at=sent_at,
    )
    row.created_at = sent_at
    return row


def test_a_past_issue_is_dated_the_day_it_went(user: User) -> None:
    sent_at = dt.datetime(2026, 11, 3, 3, 0, tzinfo=dt.UTC)  # 08:00 in Karachi
    db = _Db(_sent(sent_at), [(1, _article(1), _match(1)), (2, _article(2), _match(2))])

    issue = newsletters.rebuild(db, user, 5)

    assert issue is not None
    assert "03 Nov 2026" in issue.html
    assert "Good morning" in issue.html, "08:00 local, whatever time it is read"
    assert issue.note == newsletters.REBUILT_NOTE
    assert issue.missing == 0


def test_a_pruned_match_does_not_remove_the_article_from_the_issue(user: User) -> None:
    """`prune-matches` deletes match rows. The article was sent; the issue
    must still show it, with a reason line that claims only what is known."""
    db = _Db(_sent(NOW), [(1, _article(1), None)])

    issue = newsletters.rebuild(db, user, 5)

    assert issue is not None
    assert "Story 1" in issue.html
    assert explain(None) in issue.html
    assert "you follow" not in issue.html


def test_a_deleted_article_is_counted_not_invented(user: User) -> None:
    db = _Db(_sent(NOW), [(1, _article(1), _match(1)), (2, None, None)])

    issue = newsletters.rebuild(db, user, 5)

    assert issue is not None
    assert issue.missing == 1
    assert "Story 1" in issue.html


def test_an_issue_whose_every_article_is_gone_renders_nothing(user: User) -> None:
    issue = newsletters.rebuild(_Db(_sent(NOW), [(1, None, None)]), user, 5)
    assert issue is not None
    assert issue.html == ""
    assert issue.missing == 1


def test_somebody_elses_issue_is_not_found(user: User) -> None:
    """The filter is in the query; the fake answers None the way the real
    one would for a row that fails `user_id == user.id`."""
    assert newsletters.rebuild(_Db(None, []), user, 5) is None


def test_a_rebuilt_issue_carries_no_competitor_section(user: User) -> None:
    issue = newsletters.rebuild(_Db(_sent(NOW), [(1, _article(1), _match(1))]), user, 5)
    assert issue is not None
    assert "What your competitors said" not in issue.html
    assert "competitors said" in issue.note


# -- the links in every email ------------------------------------------------


def _template_paths() -> set[str]:
    paths: set[str] = set()
    for template in EMAIL_TEMPLATES.glob("*"):
        text = template.read_text(encoding="utf-8")
        # A segment is a word or a Jinja expression such as {{ article.id }}.
        for path in re.findall(r"\{\{ base_url \}\}((?:/[\w-]+|/\{\{[^}]+\}\})+)", text):
            paths.add(re.sub(r"\{\{[^}]+\}\}", "1", path))
    return paths


def test_the_templates_link_somewhere() -> None:
    """The guard on the test below."""
    assert _template_paths() >= {"/feed/1", "/overview"}


@pytest.mark.parametrize("path", sorted(_template_paths()))
def test_every_link_in_an_email_lands_on_a_page_the_frontend_serves(path: str) -> None:
    """Emails linked to `/alerts/{id}` and `/dashboard` -- the Jinja routes --
    for a week after those routes were deleted, and the whole suite stayed
    green. Every link a reader can click from their inbox is checked here
    against the Next app directory, the way `nav.test.tsx` checks the nav."""
    segments = path.strip("/").split("/")
    candidate = WEB_APP / "(app)" / segments[0]
    if len(segments) == 2:
        candidate = candidate / "[id]"
    assert (candidate / "page.tsx").exists(), path


def test_the_old_jinja_paths_are_gone_from_every_email() -> None:
    for template in EMAIL_TEMPLATES.glob("*"):
        text = template.read_text(encoding="utf-8")
        assert "/alerts/{{" not in text, template.name
        assert "/dashboard" not in text, template.name


# -- the API shape -----------------------------------------------------------


def test_the_issue_list_leaves_out_immediate_alerts() -> None:
    """They are on the Alerts page. A one-article alert is not a newsletter,
    and a page that listed both would be the Alerts page again."""
    assert NotificationKind.IMMEDIATE not in newsletters.ISSUE_KINDS
    assert NotificationKind.DIGEST in newsletters.ISSUE_KINDS


def test_the_schema_promises_no_more_than_the_record_holds() -> None:
    """Open and click tracking are columns with no writer (Phase 11 never
    landed); a page that showed them would show nulls forever."""
    from app.api.v1 import schemas

    fields = set(schemas.IssueOut.model_fields) | set(schemas.NextIssueOut.model_fields)
    for forbidden in ("opened", "clicked", "score", "estimate"):
        assert not any(forbidden in name for name in fields), forbidden
