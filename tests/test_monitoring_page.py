"""The Monitoring Settings page: the six matching rules as one reader's.

What is decided here: the rules are listed in the matcher's own order,
each shows the terms the matcher actually compares, the counts come from
the stored reasons, and the keywords box stores what will be matched
rather than what was typed.
"""

from __future__ import annotations

import datetime as dt
from types import SimpleNamespace

import pytest

from app.alerts import matching
from app.models.enums import MatchReason
from app.models.user import BusinessProfile, User
from app.users import monitoring

NOW = dt.datetime.now(dt.UTC)


@pytest.fixture
def user() -> User:
    person = User(id=7, email="owner@hussaintraders.pk", full_name="Imran", password_hash="x")
    person.profile = BusinessProfile(
        id=1, user_id=7, industry="construction", monitoring_keywords="cpec, ring road"
    )
    return person


def _interests(user: User):
    deps = SimpleNamespace(
        industry=SimpleNamespace(label="Construction", commodities=frozenset({"cement", "steel"})),
        commodities=frozenset({"cement", "steel", "diesel"}),
        keywords=frozenset({"cpec", "ring road"}),
    )
    return SimpleNamespace(
        user_id=user.id,
        topics={"fuel", "road_closure_protest"},
        cities={"lahore", "karachi"},
        companies={"lucky cement": "Lucky Cement", "luck": "Lucky Cement"},
        dependencies=deps,
    )


class _Db:
    def __init__(self, rows: list[tuple]) -> None:
        self.rows = rows
        self.added: list = []
        self.committed = False

    def execute(self, _stmt):
        return SimpleNamespace(all=lambda: list(self.rows))

    def add(self, row) -> None:
        self.added.append(row)

    def commit(self) -> None:
        self.committed = True


# -- the rules ---------------------------------------------------------------


def test_the_rules_come_in_the_matchers_order(monkeypatch: pytest.MonkeyPatch, user: User) -> None:
    """The first rule that fits an article is the reason stored, so the
    order is part of what a reader is told."""
    monkeypatch.setattr(monitoring, "load_interests", lambda db, who: _interests(who))
    page = monitoring.build(_Db([]), user)

    assert [rule.reason for rule in page.rules] == [
        "company", "dependency", "city", "industry", "keyword", "topic",
    ]


def test_each_rule_shows_the_terms_the_matcher_compares(
    monkeypatch: pytest.MonkeyPatch, user: User
) -> None:
    monkeypatch.setattr(monitoring, "load_interests", lambda db, who: _interests(who))
    rules = {rule.reason: rule for rule in monitoring.build(_Db([]), user).rules}

    assert rules["company"].terms == ["Lucky Cement"], "the typed name once, not every alias"
    assert rules["dependency"].terms == ["diesel"], "what they added themselves"
    assert rules["dependency"].default_terms == ["cement", "steel"], "and what the table adds"
    assert rules["city"].terms == ["Karachi", "Lahore"]
    assert rules["industry"].terms == ["Construction"]
    assert rules["keyword"].terms == ["cpec", "ring road"]
    assert rules["topic"].terms == ["fuel", "road closure protest"]
    assert all(rule.default_terms == [] for key, rule in rules.items() if key != "dependency")


def test_keywords_are_edited_here_and_everything_else_elsewhere(
    monkeypatch: pytest.MonkeyPatch, user: User
) -> None:
    monkeypatch.setattr(monitoring, "load_interests", lambda db, who: _interests(who))
    rules = {rule.reason: rule for rule in monitoring.build(_Db([]), user).rules}

    assert rules["keyword"].edit_at is None
    assert rules["company"].edit_at == "/competitors"
    assert all(rules[key].edit_at == "/settings" for key in ("dependency", "city", "industry", "topic"))


def test_counts_come_from_the_stored_reasons_and_the_loudest_values_lead(
    monkeypatch: pytest.MonkeyPatch, user: User
) -> None:
    monkeypatch.setattr(monitoring, "load_interests", lambda db, who: _interests(who))
    rows = [
        (MatchReason.TOPIC, "fuel", 6),
        (MatchReason.TOPIC, "exchange rate", 2),
        (MatchReason.COMPANY, "Lucky Cement", 3),
        *[(MatchReason.CITY, f"City {n}", 1) for n in range(7)],
    ]
    page = monitoring.build(_Db(rows), user, days=30)
    rules = {rule.reason: rule for rule in page.rules}

    assert page.total == 18
    assert rules["topic"].matched == 8
    assert [(hit.value, hit.count) for hit in rules["topic"].top] == [("fuel", 6), ("exchange rate", 2)]
    assert rules["company"].matched == 3
    assert rules["keyword"].matched == 0 and rules["keyword"].top == []
    assert len(rules["city"].top) == 5, "five loudest, not all seven"
    assert page.window_days == 30
    assert page.keywords_text == "cpec, ring road"


def test_a_reader_with_no_profile_still_gets_six_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fuel and the rupee reach everybody; the page must not 500 for
    somebody who skipped onboarding."""
    person = User(id=8, email="new@example.com", full_name="New", password_hash="x")
    interests = _interests(person)
    interests.dependencies = None
    monkeypatch.setattr(monitoring, "load_interests", lambda db, who: interests)

    page = monitoring.build(_Db([]), person)
    assert len(page.rules) == 6
    assert page.keywords_text == ""
    assert page.industry_label == ""


# -- the keywords box --------------------------------------------------------


def test_keywords_are_cleaned_the_way_the_matcher_reads_them() -> None:
    """The same splitter as `dependencies_for`, so what is stored is what
    is compared: lower-case, trailing punctuation gone, one per term."""
    kept = monitoring.normalise_keywords("Tender, TENDER; ab, CPEC corridor./ diesel.\nLahore ring road")
    assert kept == ["tender", "cpec corridor", "diesel", "lahore ring road"]


def test_a_term_too_short_to_ever_match_is_not_stored() -> None:
    """The matcher refuses anything under three characters. Storing it
    would be a promise the product cannot keep."""
    assert monitoring.normalise_keywords("ab, c, abc") == ["abc"]


def test_the_list_is_capped() -> None:
    many = ", ".join(f"term{n}" for n in range(100))
    assert len(monitoring.normalise_keywords(many)) == monitoring.MAX_KEYWORDS


def test_saving_stores_the_clean_list_not_the_typing(user: User) -> None:
    db = _Db([])
    kept = monitoring.save_keywords(db, user, "CPEC,  cpec, Ring Road.")

    assert kept == ["cpec", "ring road"]
    assert user.profile.monitoring_keywords == "cpec, ring road"
    assert db.committed


def test_clearing_the_box_clears_the_column(user: User) -> None:
    monitoring.save_keywords(_Db([]), user, "   ")
    assert user.profile.monitoring_keywords is None


def test_saving_without_a_profile_creates_one() -> None:
    person = User(id=8, email="new@example.com", full_name="New", password_hash="x")
    db = _Db([])

    kept = monitoring.save_keywords(db, person, "tender")

    assert kept == ["tender"]
    assert person.profile is not None
    assert person.profile.monitoring_keywords == "tender"
    assert db.added == [person.profile]


def test_what_is_stored_is_what_the_matcher_will_read(user: User) -> None:
    """The round trip: save, then read back through the matcher's own
    derivation. If the two splitters ever drift this is where it shows."""
    from app.business.industries import dependencies_for

    monitoring.save_keywords(_Db([]), user, "Tender notice, CPEC.")
    assert dependencies_for(user.profile).keywords == frozenset({"tender notice", "cpec"})


def test_the_schema_promises_nothing_the_rows_do_not_hold() -> None:
    from app.api.v1 import schemas

    names = set(schemas.MonitoringRuleOut.model_fields) | set(schemas.MonitoringOut.model_fields)
    assert not any("score" in name or "estimate" in name or "relevance" in name for name in names)


def test_the_matcher_still_reads_keywords_from_the_headline_only() -> None:
    """Documented behaviour the page's copy relies on."""
    import inspect

    source = inspect.getsource(matching._reason_for)
    assert "headline" in source and "display_title" in source
