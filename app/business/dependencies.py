"""A business's own dependency list, and the prices behind each one.

Two jobs, kept in one file because they are two halves of one screen.

**The list.** Seeded from the industry catalogue the first time it is asked
for, then owned by the business: they keep, remove and add. `ensure` does the
seeding and is safe to call repeatedly -- it never re-adds something somebody
removed, because a removed row stays as `enabled = False` rather than being
deleted.

**The prices.** Every figure the pipeline has ever read out of an article is
in `extracted_facts`, with the unit it was quoted in, the date it took effect
and the article it came from. That is already a historical record; it had
simply never been queried as one. `history` reads it as a series.

The rule that governs the second half: **nothing is drawn that was not
measured.** There is no interpolation between known points, no carrying a
price forward to fill a gap, and no synthetic series. Where we hold nothing,
`history` returns an empty series and says what it was looking for -- the
interface then says "no observations yet", which is the truth and is more
useful than a flat line.

Two things follow from that rule and are easy to get wrong:

**Demo rows are not observations.** `seed-demo` writes obviously fake figures
so the interface can be looked at before a collection run has happened. They
are excluded here. The first version of this module was not, and a Lahore
builder's cement chart was a single invented point -- which looks exactly
like a real one on a chart, and is the failure the whole module exists to
avoid.

**A day holds one price, and the better-evidenced reading wins it.** Several
outlets report the same revision, which is one price rather than five points.
Where they disagree, publication time is the wrong tie-break: a story about
the petrol price *differential* rising to Rs55 was published after the story
giving the pump price as Rs311, and overwrote it, turning the next day into a
469% rise. `_rank` picks on corroboration and on whether the model recorded
the date the price took effect, which is what distinguishes a price level
from a figure that merely shares its unit.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.business import catalogue
from app.business.catalogue import Dependency
from app.logging import get_logger
from app.sources import DEMO_MARKER
from app.models.content import Article, ExtractedFact
from app.models.user import BusinessDependency, User

log = get_logger("dependencies")

#: The ranges the detail view offers. Days, and the label the client shows.
RANGES: dict[str, int] = {"7d": 7, "30d": 30, "3m": 90, "6m": 182, "1y": 365}
DEFAULT_RANGE = "3m"


def _slugify(text: str) -> str:
    cleaned = "".join(ch if ch.isalnum() else "_" for ch in (text or "").strip().lower())
    return "_".join(part for part in cleaned.split("_") if part)[:80]


# -- the list ----------------------------------------------------------------


def ensure(db: Session, user: User) -> list[BusinessDependency]:
    """This user's dependency rows, seeding from the catalogue if there are none.

    Seeding happens once. After that the list is theirs: a catalogue entry
    added later does not appear in an existing list, which is deliberate --
    silently adding to somebody's list is the same failure as silently
    removing from it.

    What they told us at sign-up is folded in as well. Somebody who wrote
    "cement, steel rebar, sand" gets those marked as coming from their own
    profile rather than from our guess about their industry.
    """
    existing = list(
        db.scalars(
            select(BusinessDependency).where(BusinessDependency.user_id == user.id)
        )
    )
    if existing:
        return existing

    profile = user.profile
    industry = profile.industry if profile else None
    rows: list[BusinessDependency] = []
    seen: set[str] = set()

    for item in catalogue.for_industry(industry, profile.country if profile else None):
        if item.slug in seen:
            continue
        seen.add(item.slug)
        rows.append(
            BusinessDependency(
                user_id=user.id, slug=item.slug, label=item.label,
                category=item.category, unit=item.unit or None, source="industry",
            )
        )

    # Their own words. Matched against the catalogue so "steel rebar" lands on
    # the steel entry rather than creating a near-duplicate beside it.
    own = f"{(profile.main_materials if profile else '') or ''}"
    for term in (part.strip() for part in own.replace("\n", ",").split(",")):
        term = term.strip(" .")
        if len(term) < 3:
            continue
        matched = catalogue.match_fact(term)
        slug = matched.slug if matched else _slugify(term)
        if not slug or slug in seen:
            continue
        seen.add(slug)
        rows.append(
            BusinessDependency(
                user_id=user.id, slug=slug,
                label=matched.label if matched else term.title(),
                category=matched.category if matched else catalogue.MATERIAL,
                unit=(matched.unit if matched else None) or None,
                source="profile",
            )
        )

    for row in rows:
        db.add(row)
    db.commit()
    log.info("dependencies seeded", extra={"user_id": user.id, "count": len(rows)})
    return rows


def sync_profile(db: Session, user: User) -> int:
    """Fold the profile's industry and materials into an existing list.

    `ensure` seeds once and then leaves the list alone, which is right for
    a list the reader has edited and wrong for the one case that always
    happens: the list is seeded the moment the overview is first opened,
    which is *before* onboarding has asked what industry they are in or
    what they buy. A textile mill that typed "cotton, yarn, dyes, gas" then
    had a dependency list of diesel, petrol and the dollar, and the page
    said four of eight had price history while the four things it actually
    buys were not on it at all.

    Adds what is missing; never removes, never re-enables a row the reader
    dismissed. Returns how many rows were added.
    """
    profile = user.profile
    if profile is None:
        return 0

    existing = {
        row.slug: row
        for row in db.scalars(
            select(BusinessDependency).where(BusinessDependency.user_id == user.id)
        )
    }
    if not existing:
        # Nothing seeded yet: the first open of the overview will do it,
        # with the profile as it stands now.
        return 0

    added = 0
    for item in catalogue.for_industry(profile.industry, profile.country):
        if item.slug in existing:
            continue
        row = BusinessDependency(
            user_id=user.id, slug=item.slug, label=item.label,
            category=item.category, unit=item.unit or None, source="industry",
        )
        db.add(row)
        existing[item.slug] = row
        added += 1

    own = profile.main_materials or ""
    for term in (part.strip(" .") for part in own.replace("\n", ",").split(",")):
        if len(term) < 3:
            continue
        matched = catalogue.match_fact(term)
        slug = matched.slug if matched else _slugify(term)
        if not slug or slug in existing:
            continue
        row = BusinessDependency(
            user_id=user.id, slug=slug,
            label=matched.label if matched else term.title()[:120],
            category=matched.category if matched else catalogue.MATERIAL,
            unit=(matched.unit if matched else None) or None,
            source="profile",
        )
        db.add(row)
        existing[slug] = row
        added += 1

    if added:
        db.commit()
        log.info("dependencies synced from profile", extra={"user_id": user.id, "count": added})
    return added


def add(db: Session, user: User, label: str) -> BusinessDependency | None:
    """Add a dependency the user typed.

    Matched against the catalogue first, so typing "sariya" revives the steel
    entry rather than creating a second one the price lookup knows nothing
    about. A dismissed row is re-enabled rather than duplicated.
    """
    label = (label or "").strip()
    if len(label) < 2:
        return None

    matched = catalogue.match_fact(label)
    slug = matched.slug if matched else _slugify(label)
    if not slug:
        return None

    row = db.scalars(
        select(BusinessDependency).where(
            BusinessDependency.user_id == user.id, BusinessDependency.slug == slug
        )
    ).first()

    if row is not None:
        row.enabled = True
        db.commit()
        return row

    row = BusinessDependency(
        user_id=user.id, slug=slug,
        label=matched.label if matched else label.title()[:120],
        category=matched.category if matched else catalogue.MATERIAL,
        unit=(matched.unit if matched else None) or None,
        source="user",
    )
    db.add(row)
    db.commit()
    return row


def set_enabled(db: Session, user: User, slug: str, enabled: bool) -> bool:
    """Keep or dismiss one dependency. Dismissed rows are kept, not deleted."""
    row = db.scalars(
        select(BusinessDependency).where(
            BusinessDependency.user_id == user.id, BusinessDependency.slug == slug
        )
    ).first()
    if row is None:
        return False
    row.enabled = enabled
    db.commit()
    return True


def active_terms(db: Session, user: User) -> set[str]:
    """Everything this business's enabled dependencies are called.

    Used by matching, so an article naming "sariya" reaches a builder who
    kept the steel dependency. Falls back to the catalogue's own aliases for
    any row that came from it.
    """
    terms: set[str] = set()
    for row in ensure(db, user):
        if not row.enabled:
            continue
        entry = catalogue.get(row.slug)
        if entry is not None:
            terms |= entry.match_terms
        terms.add(row.label.lower())
        terms.add(row.slug.replace("_", " "))
    return {term for term in terms if term}


# -- the prices --------------------------------------------------------------


@dataclass
class Observation:
    """One price we read out of one article."""

    date: dt.date
    value: float
    unit: str | None = None
    article_id: int | None = None
    source_name: str = ""
    evidence: str | None = None
    #: How many articles printed this same figure for this day. One is normal
    #: and not a weakness; several is a reason to prefer it over a rival
    #: reading of the same day.
    corroborations: int = 1


@dataclass
class History:
    """A dependency's price over time, and where each point came from.

    `points` may be empty, and that is a normal answer rather than a failure:
    it means no article we have collected has printed a price for this thing.
    The interface says so. It does not draw a line.
    """

    slug: str
    label: str
    unit: str | None = None
    category: str = catalogue.MATERIAL
    range_key: str = DEFAULT_RANGE
    points: list[Observation] = field(default_factory=list)
    #: What we searched for, shown when there is nothing, so a reader can see
    #: we looked for "sariya" as well as "steel".
    searched_terms: list[str] = field(default_factory=list)

    @property
    def latest(self) -> Observation | None:
        return self.points[-1] if self.points else None

    @property
    def previous(self) -> Observation | None:
        return self.points[-2] if len(self.points) >= 2 else None

    @property
    def change(self) -> float | None:
        """Fractional change from the previous observation to the latest.

        Between the last two *recorded* prices, not over the window. A reader
        asking "what did cement do" means the last move, and a window figure
        would quietly compare against whatever happened to fall at its edge.
        """
        if self.latest is None or self.previous is None or not self.previous.value:
            return None
        return (self.latest.value - self.previous.value) / self.previous.value

    @property
    def window_change(self) -> float | None:
        """Fractional change across the whole window, when it has two ends."""
        if len(self.points) < 2 or not self.points[0].value:
            return None
        return (self.points[-1].value - self.points[0].value) / self.points[0].value

    @property
    def direction(self) -> str:
        change = self.change
        if change is None or abs(change) < 0.0001:
            return "unchanged"
        return "up" if change > 0 else "down"

    @property
    def has_data(self) -> bool:
        return bool(self.points)

    @property
    def plottable(self) -> bool:
        """Two points make a line. One makes a dot pretending to be a trend."""
        return len(self.points) >= 2


def _rank(fact: ExtractedFact, repeats: dict[float, int]) -> tuple[int, int, int]:
    """How much to trust one reading of a day's price, against its rivals.

    In order: how many articles printed the same figure, whether the model
    recorded the date it took effect, and whether the article stated the price
    before as well as after. All three distinguish a reported price *level*
    from a figure that merely shares its unit -- a levy, a differential, a
    margin -- which is the mistake that put Rs55 on a petrol chart.
    """
    return (
        repeats.get(float(fact.new_value), 1),
        1 if fact.effective_date else 0,
        1 if fact.previous_value is not None else 0,
    )


def markets_of(user: User | None) -> tuple[str, ...] | None:
    """The markets whose prices this reader should see, or None for all.

    A Lahore reader's diesel chart must not carry a Riyadh figure: same
    commodity key, different currency, different market. None means no
    reader -- the admin ledger -- and no filter.
    """
    if user is None or user.profile is None:
        return None
    return user.profile.market_codes or None


def _series(
    db: Session, range_key: str, markets: tuple[str, ...] | None = None
) -> dict[str, list[Observation]]:
    """Every dependency's price series over the window, in one query.

    Built for all slugs at once rather than per dependency, because the grid
    needs thirty-one of them and thirty-one round trips to draw one screen is
    how a page gets slow without anybody noticing. `history` takes its slug
    out of the same result. `markets` keeps the series to the reader's own
    markets' sources; None is every market.
    """
    from app.models.source import Source

    days = RANGES.get(range_key, RANGES[DEFAULT_RANGE])
    since = dt.datetime.now(dt.UTC) - dt.timedelta(days=days)

    conditions = [
        ExtractedFact.new_value.is_not(None),
        ExtractedFact.commodity.is_not(None),
        Article.published_at >= since,
        Article.url.notlike(f"%{DEMO_MARKER}%"),
    ]
    query = select(ExtractedFact, Article).join(Article, Article.id == ExtractedFact.article_id)
    if markets:
        query = query.join(Source, Source.id == Article.source_id)
        conditions.append(Source.country.in_(list(markets)))
    rows = db.execute(query.where(*conditions).order_by(Article.published_at)).all()

    # slug -> day -> the readings offered for that day.
    candidates: dict[str, dict[dt.date, list[tuple[ExtractedFact, Article]]]] = {}
    for fact, article in rows:
        when = fact.effective_date or (
            article.published_at.date() if article.published_at else None
        )
        if when is None:
            continue
        for hit in catalogue.match_all(fact.commodity):
            candidates.setdefault(hit.slug, {}).setdefault(when, []).append((fact, article))

    out: dict[str, list[Observation]] = {}
    for slug, by_day in candidates.items():
        points: list[Observation] = []
        for when in sorted(by_day):
            same_day = by_day[when]
            repeats: dict[float, int] = {}
            for fact, _ in same_day:
                repeats[float(fact.new_value)] = repeats.get(float(fact.new_value), 0) + 1
            fact, article = max(same_day, key=lambda pair: _rank(pair[0], repeats))
            points.append(
                Observation(
                    date=when,
                    value=float(fact.new_value),
                    unit=(fact.unit or "").replace("_", " ") or None,
                    article_id=article.id,
                    source_name=article.source.name if article.source else "",
                    evidence=fact.evidence,
                    corroborations=repeats[float(fact.new_value)],
                )
            )
        out[slug] = points
    return out


def _build(slug: str, points: list[Observation], range_key: str,
           label: str = "", unit: str = "") -> History:
    """Wrap one slug's points with everything the view needs to describe it."""
    entry = catalogue.get(slug)
    out = History(
        slug=slug,
        label=label or (entry.label if entry else slug.replace("_", " ").title()),
        unit=unit or (entry.unit if entry else None) or None,
        category=entry.category if entry else catalogue.MATERIAL,
        range_key=range_key if range_key in RANGES else DEFAULT_RANGE,
        searched_terms=sorted(entry.match_terms) if entry else [slug.replace("_", " ")],
        points=points,
    )
    # The unit a publication actually used beats the one we expected.
    if out.points and out.points[-1].unit:
        out.unit = out.points[-1].unit
    return out


def history(
    db: Session,
    slug: str,
    range_key: str = DEFAULT_RANGE,
    label: str = "",
    unit: str = "",
    markets: tuple[str, ...] | None = None,
) -> History:
    """Every price we hold for one dependency, oldest first.

    Matching is on the catalogue's aliases, because the model records what the
    article wrote. A builder opening "Steel and rebar" should see the figure
    from a story that said "sariya" -- and only from their own markets.
    """
    series = _series(db, range_key, markets)
    return _build(slug, series.get(slug, []), range_key, label, unit)


def summarise(
    db: Session, user: User, range_key: str = DEFAULT_RANGE
) -> dict[str, History]:
    """One `History` per dependency on this user's list, in a single query.

    What the grid is drawn from. Every row gets an entry, including the ones
    with no points -- a dependency we hold no price for is still a dependency,
    and the card says so rather than vanishing.
    """
    series = _series(db, range_key, markets_of(user))
    return {
        row.slug: _build(row.slug, series.get(row.slug, []), range_key, row.label, row.unit or "")
        for row in ensure(db, user)
    }
