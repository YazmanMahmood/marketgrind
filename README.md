# MarketGrind

**What it is:** a service that watches Pakistani news and official sources and
tells a Pakistani business what happened today that affects *its* costs,
supply and operations — fuel prices, the rupee, SBP and FBR decisions, import
duties, strikes, road closures — plus news about the competitors it tracks.
Alerts arrive by email, and there is a web dashboard.

**Who it is for:** construction firms, manufacturers, importers and dealers,
traders and similar small and medium businesses. Pakistan only.

**Status: Phase 8 — the Business Impact Estimator.** A reader now gets a
range in rupees for what a piece of news costs *their* business, worked out in
ordinary Python from the figures in the article and their own cost profile,
with the assumptions shown and an honest refusal whenever something needed is
missing. That sits on top of everything from the earlier phases — registration,
onboarding, the dashboard, alerts, tracked companies, settings — and 500 tests
pass. Collection works against real Pakistani sources: 55 candidate domains
were visited, 15 have a working feed and none disallows us in `robots.txt`.
Analysis has now run against live Pakistani articles: a real Business
Recorder fuel revision was collected, read, and turned into a cost range for a
real profile. What that first live run exposed is written up under
[What the first live run changed](#what-the-first-live-run-changed) — including
the one gap that still blocks the product at scale.
See [Build phases](#build-phases).

---

## Table of contents

- [Setup](#setup)
- [Running it](#running-it)
- [How it is put together](#how-it-is-put-together)
- [What each file does](#what-each-file-does)
- [The Business Impact Estimator](#the-business-impact-estimator)
- [What the first live run changed](#what-the-first-live-run-changed)
- [Fetching the article](#fetching-the-article)
- [Competitor intelligence](#competitor-intelligence)
- [The social intelligence engine](#the-social-intelligence-engine)
- [Markets and currencies](#markets-and-currencies)
- [The intelligence layer](#the-intelligence-layer)
- [The admin portal](#the-admin-portal)
- [The design system](#the-design-system)
- [Alerts and email](#alerts-and-email)
- [The application](#the-application)
- [Configuration](#configuration)
- [External services and their limits](#external-services-and-their-limits)
- [Rules this project follows](#rules-this-project-follows)
- [Build phases](#build-phases)

---

## Setup

You need **Docker Desktop**. That is the only requirement — Python, PostgreSQL
and everything else live inside the containers.

```bash
cp .env.example .env
```

Then open `.env` and fill in two things to start with:

| Setting | What to put |
|---|---|
| `POSTGRES_PASSWORD` | Any password you like. It is local to your machine. Put the same value inside `DATABASE_URL`. |
| `SECRET_KEY` | Run `python -c "import secrets; print(secrets.token_urlsafe(48))"` and paste the result. |

`GROQ_API_KEY`, `EMAIL_API_KEY` and `ADMIN_ALERT_EMAIL` can stay empty until
Phase 3 and Phase 6 need them.

> **`.env` is never committed.** It is in `.gitignore`, and it was put there
> before the first commit. Only `.env.example` — which has no real values — is
> in the repository.

## Running it

For a production deploy, follow [docs/DEPLOY.md](docs/DEPLOY.md); the commands below are for development.

```bash
docker compose up --build                            # start everything
docker compose run --rm app alembic upgrade head     # create the tables
```

Then open <http://localhost:8000/health> — you should see
`{"status": "healthy", ...}`.

Useful commands:

```bash
docker compose logs -f worker    # watch the scheduler
docker compose ps                # is everything healthy?
docker compose down              # stop
docker compose down -v           # stop AND erase the database
```

To run the tests:

```bash
docker compose run --rm app pytest   # the Python suite
cd web && npm test                   # the frontend suite
```

Two suites, because there are two languages and they guard different things.
`pytest` covers everything decided on the server: what is collected, what an
estimate is allowed to claim, what the API will and will not return. `npm
test` covers what is decided in the browser — how a figure is written, what a
page does with an error, and whether a form loses work.

The split is worth knowing when you move a rule. "A publisher's text never
leaves this application" belongs in `pytest`, because the frontend cannot
show what it is not given. "A range is never collapsed to a midpoint" needs
both: the backend refuses to publish a midpoint, and the formatter must not
invent one at the last moment.

### Running it without Docker

Docker is the supported path and the one production mirrors. On a machine
where it is not available, the application runs directly against a local
PostgreSQL — the official Windows binaries unzipped rather than installed, so
it needs no administrator rights and no service.

The cluster lives at `%USERPROFILE%\marketgrind-db`, deliberately outside the
repository: nothing in it can be committed, and `git clean` cannot wipe it.

```bat
scripts\local-db start            :: also: stop, status, psql
.venv\Scripts\python -m alembic upgrade head
.venv\Scripts\python -m uvicorn app.main:app --port 8000
.venv\Scripts\python -m app.worker            :: in a second terminal
cd web && npm run dev                         :: in a third: http://localhost:3000
```

Then <http://127.0.0.1:8000/health> should say `"status": "healthy"`.

The worker is not optional. It is the process that collects, analyses,
matches, estimates and emails on a timer; with only the API running, every
page stays exactly as it was when the worker last ran, and a new account's
feed is the only thing that ever fills in. Set `APP_BASE_URL` to the
frontend's origin (`http://localhost:3000` here) so that the links in emails
land on pages that exist.

Nothing in the application knows which of these it is talking to. The whole
of the difference is `DATABASE_URL` in `.env`, which is also how this is
pointed at a managed database later:

```
DATABASE_URL=postgresql+psycopg://marketgrind:...@127.0.0.1:5432/marketgrind
```

To see the interface with something in it, write the clearly-marked demo data
and work the pipeline through by hand:

```bat
.venv\Scripts\python -m app.cli seed-demo
.venv\Scripts\python -m app.cli match
.venv\Scripts\python -m app.cli estimate
```

The competitor work is behind its own commands, because each one reaches the
network or spends money on a model and neither should happen on a page load:

```bat
.venv\Scripts\python -m app.cli newsrooms --dry-run
.venv\Scripts\python -m app.cli social
.venv\Scripts\python -m app.cli social-analyse
```

Before trusting a schema change, run every migration against a real
PostgreSQL and check the ORM agrees with the result. The test suite has no
database by design, so nothing else does this:

```bat
.venv\Scripts\python scripts\verify-schema.py
```

## How it is put together

Three containers, nothing more:

```
                  +--------------+
   your browser --+     app      |  the website and the /health endpoint
                  |  (FastAPI)   |
                  +------+-------+
                         |
                  +------v-------+
                  |      db      |  PostgreSQL - the single source of truth
                  | (PostgreSQL) |
                  +------^-------+
                         |
   Pakistani sources --> |
   Groq               -> |
                  +------+-------+
                  |    worker    |  the scheduler: collects, analyses, emails
                  | (APScheduler)|
                  +--------------+
```

**app** serves the pages and the API. It never fetches from the internet and
never calls Groq — it only reads and writes the database. That keeps a slow
news site from ever making the website slow.

**worker** does all the work on a timer: fetch sources, clean and de-duplicate,
detect language, call Groq for analysis, match articles to users, send emails.
If it dies, the website stays up and simply shows older data.

**db** holds everything, including the monitoring tables that the admin portal
reads. There is no mock data anywhere in monitoring: every number on the admin
pages comes from a row that a real run wrote.

Both app and worker are built from the **same Docker image** with different
start commands, so there is only one set of dependencies to maintain.

### The data pipeline (built in Phases 2, 3 and 6)

```
collect -> clean & de-duplicate -> fetch the article body -> detect language
   -> translate if needed -> analyse with Groq -> match to users -> alert
```

The important architectural rule, which the Business Impact Estimator depends
on: **the language model never invents a number.** Groq's only job is to read
an article and pull out facts — "petrol, up, 9.5, PKR per litre, effective
2026-12-01". The actual "this may cost you between X and Y per month"
calculation is done by ordinary Python arithmetic in one documented file, from
those facts plus the business's own profile. If a needed fact is missing, the
product says *"impact can't be estimated"* rather than guessing.

That rule is enforced in code, not only in the prompt. Every figure the model
reports is checked against the article it came from before it is stored
(`app/analysis/verify.py`): the numbers in the article text are extracted, and
a figure that is not among them is discarded. A model that helpfully works out
`253.50 − 251.50 = 2` and reports the 2 loses the 2 and keeps the two prices —
and `app/impact/` does that subtraction in Python, which is where it belonged.
`tests/test_fact_verification.py` is what makes this a constraint rather than
a hope.

## What each file does

| Path | What it is |
|---|---|
| `app/config.py` | Every setting in the system, read from environment variables and validated at startup. Nothing else reads `os.environ`. |
| `app/logging.py` | Structured logging. One JSON object per line in production, readable lines locally. Scrubs secrets from log output as a last line of defence. |
| `app/db.py` | The database engine, session handling and the `Base` class every table inherits from. |
| `app/models/` | The 38 tables, grouped by subject. `content.py` holds the rule that an article row has no column for the publisher's text. |
| `app/sources/` | Collection. `http.py` is the only thing in the codebase that reaches the internet; `discovery.py` proves a feed before it is ever written to `sources.yaml`; `extract.py` fetches the article behind each headline, on a budget, because a feed gives a link and never the text. `gdelt.py` turns each watched company and each launched market's industries into a saved search over GDELT's news index, registered as ordinary sources. |
| `app/analysis/charter.py` | The one system prompt every model call begins with, version-controlled. Each service appends its own task; none restates the rules. |
| `app/analysis/implications.py` | "Why it matters to you": one short reading per story per segment (industry, type, country — the only three things the model is told), shared by every reader in the segment, generated on Groq only for stories that reached somebody at medium or high urgency. No figure in it is the model's own: a sentence carrying a number not among the stored facts is dropped, and money comes only from the impact estimator. Labelled "our reading, not a fact" wherever it is shown; a story with nothing useful to say shows nothing. |
| `app/analysis/` | Language detection, the keyword pre-filter, the Groq wrapper, translation, and `verify.py` — which throws away any figure the model reports that is not in the article. |
| `config/sources.yaml` | The source list. Generated by verification; every `feed_url` in it was fetched and parsed, never guessed. |
| `app/main.py` | The web application and the `/health` endpoint. |
| `app/worker.py` | The scheduler. Runs the heartbeat, collection every `COLLECT_INTERVAL_MINUTES` (15 by default; each source also has its own `fetch_interval_minutes`, and feeds are fetched conditionally so an unchanged one costs a 304), body extraction, analysis, matching and cost estimates every 5, competitor developments every 15, and once a day the pass over what each watched company publishes about itself (`app/competitors/passes.py`: homepage, PSX listing, press feed, social accounts, notices). |
| `app/competitors/listings.py` | A listed competitor's own announcements. Matches a watched company to its PSX symbol from the exchange's directory of eligible scrips (no model involved) and registers its data-portal page as a `psx` source; `PsxSource` in `app/sources/handlers.py` reads the dated announcements table. |
| `app/analysis/rules.py` | Figures read by rule from formulaic reports, model or no model: today the Karachi Cotton Association spot rate, with the sentence it was printed in. Runs before every analysis batch. |
| `app/cli.py` | The command line: `verify-sources`, `sync-sources`, `collect`, `extract`, `analyse`, `match`, `estimate`, `send`, `review`, `create-admin`, `seed-demo`, `newsrooms`, `social`, `social-analyse`, `test-groq`, `test-gemini`, `llm-status`, `test-email`, `preview-email`. |
| `app/admin/` | The admin portal. `stats.py` holds every query behind it, so no page works anything out in a template. |
| `app/web/` | Shared web plumbing: passwords and signed sessions (standard library only), request dependencies, Jinja filters. |
| `app/templates/` | The admin portal, the two pages emails link to, and the email bodies. Jinja2. |
| `app/design/tokens.py` | Every colour, and what each one means. The one source of truth for the stylesheet *and* the emails. |
| `app/alerts/` | Matching articles to users, and getting the result to them: `matching.py`, `send.py`, `render.py`, `tokens.py`. |
| `app/email/` | Delivery behind one swappable interface: console, Resend, Brevo. |
| `app/countries.py` | The markets we can serve, and what each implies: currency, symbol, minor units, timezone, languages, and whether large numbers are grouped in lakh and crore or in thousands and millions. Pakistan is the only one launched. |
| `app/competitors/` | Competitor intelligence. `verification.py` checks every watched company's website weekly (still answering, still theirs, or moved) and records when the corpus last named it; three unreachable weeks or 180 quiet days are flagged on the page, never acted on. `discovery.py` proposes names as questions — from our own articles first, then (with a search key) from the web via `search.py`, where the model may only pick companies that appear in the results and each is accepted only once its own homepage names it, and only as a last resort from the model's recall, labelled unverified and never given a website; `timeline.py` records what articles said companies did, and drops any claim whose quoted sentence is not in the article; `newsroom.py` finds a competitor's own press feed and registers it as an ordinary source. |
| `app/social/` | The social intelligence engine. `discovery.py` finds accounts and proves they are the company's own; `platforms.py` holds the per-platform answer to what may lawfully be collected; `youtube.py` collects through the official API and `browser.py` reads LinkedIn only when the owner switches it on; `analyse.py` reads the collected posts; `search.py` asks Google through Gemini and stores nothing. |
| `app/business/` | The industry table: what each trade buys, which topics move its costs, and which of the model's labels are its own sector. |
| `app/users/` | The customer-facing pages: `feed.py` holds the queries, `routes.py` the pages. |
| `app/impact/` | The Business Impact Estimator. `formulas.py` is the arithmetic and touches nothing else; `coefficients.py` holds the tunable dials; `profile.py` turns a business into the numbers the formulas need; `engine.py` is the only file here that sees the database; `ledger.py` assembles a whole period for the impact page. |
| `app/api/v1/` | The JSON API the Next.js frontend talks to. `schemas.py` is the contract, `serialise.py` renders already-assembled data and works nothing out, `router.py` holds the routes. Cookie session plus `X-CSRF-Token`; no bearer token ever reaches JavaScript. |
| `web/` | The Next.js application: App Router, TypeScript, Tailwind, Radix, TanStack Query, ECharts. Served on the same origin as the API, which is why there is no CORS anywhere in this repository. |
| `app/web/sessions.py` | Sessions, in the database, so signing out actually signs you out. |
| `app/web/forms.py` | Reading a urlencoded form body without `python-multipart`. |
| `app/static/css/marketgrind.css` | The design system: tokens, components, light and dark, right-to-left. 23 KB, no JavaScript. |
| `alembic/` | Database migrations. Each change to the schema is a numbered file here. |
| `Dockerfile` | How the image is built. Two stages so build tools do not ship to production. |
| `docker-compose.yml` | The three services, their health checks and how they connect. |
| `tests/` | The test suite. `test_sql.py` compiles every query against the PostgreSQL dialect and `test_imports.py` imports every module, because both of those were things a green suite had failed to notice. |
| `scripts/local-db.cmd` | Start, stop or open the local PostgreSQL used when Docker is not available. |
| `scripts/verify-schema.py` | Runs every migration against a throwaway PostgreSQL and asks Alembic whether the ORM agrees with the result. The suite has no database by design, and a statement that compiles is not a schema that builds. |
| `.env.example` | The template for your `.env`, with every setting explained. |


## The Business Impact Estimator

The feature the rest of the system exists to serve, and the one with the most
ways to go wrong. "Petrol is up Rs2" is a headline anybody can read. "That is
roughly Rs 6,200 to Rs 9,600 a month on your costs" is the thing a business
owner actually wants — and it is also the thing that does real damage if it is
confidently wrong.

So the whole design is built around a single line: **the model never produces
a number here.** Groq reads the article and reports facts, each one checked
back against the article text before it is stored. From there it is ordinary
arithmetic in `app/impact/formulas.py`, from those facts plus the reader's own
cost profile.

The shape of every formula is the same:

```
  the change the article reports
     x  the share of your costs it can reach
     x  how much of it actually lands        -> a range, never a single number
```

Six topics have a formula: fuel, the exchange rate, the SBP policy rate,
import duty, FBR tax rates and commodity prices. Everything else — a SECP
circular, a protest, a port closure — gets no money figure at all, because
there is no honest way to produce one. That list lives in
`enums.IMPACT_QUANTIFIABLE`, and a test fails if it drifts from the formulas
actually implemented.

**Why it is always a range.** The middle term in that formula is a
coefficient: the share of a transport bill that really moves with the pump
price, the share of a rupee move that reaches you this quarter. Nobody knows
those exactly. Each is stored as a low and a high, and the gap between them is
the honest width of the answer. A single figure would be a claim about this
business that we are in no position to make.

**Those coefficients are editable.** They live in `impact_coefficients` and an
admin can retune one at `/admin/coefficients` without a deployment, because
the person who finds out a number is wrong will be an operator six months from
now, not whoever wrote the formulas. Editing one changes what happens next and
cannot rewrite what a user was already told: every `impact_estimates` row
keeps a copy of the values it was made with.

**When it cannot answer, it says which question to answer.** Not "your
profile is incomplete" — that tells a reader nothing. "We need to know roughly
what share of your costs goes on fuel and transport. Add it in settings and
this will fill itself in", with a link that goes there. The reasons are stored
and counted, and the admin page ranks them: a reason that dominates the list
is either a formula being too strict or a question nobody is answering, and
both are fixable once they are visible.

A few decisions worth knowing:

- **A revenue band collapses to its geometric midpoint, not its range.**
  Somebody who said "5 to 25 million a month" has given a five-fold span.
  Multiplying that by a coefficient span produces "between Rs 9,000 and
  Rs 400,000", which is arithmetically defensible and useless. The assumption
  is stated on the card instead, with an invitation to give an exact figure.
- **Nothing the shipped coefficients produce claims high confidence.** The
  narrowest dial is fuel at 0.45–0.70. HIGH becomes reachable only once
  somebody has tuned a dial from real figures, which is what makes the badge
  mean something when it appears.
- **The dashboard lists estimates; it never adds them up.** Two papers
  reporting the same OGRA revision are two alerts, not two costs.
- **"Nothing changed" is an answer.** The State Bank holding the rate costs
  the reader exactly zero, and saying so confidently beats refusing to speak.
- **Interest rate decisions need a borrowings figure and will not guess one.**
  A cost mix says what a business spends, not what it owes. Nothing else in
  the schema stands in for it, so the card asks for it rather than inventing
  it.

The estimate appears on each alert page and, in one line, on the dashboard. It
is deliberately **not** in the alert emails yet: the email templates carry
their colours inline for the clients that strip stylesheets, and putting a
range in them is a piece of design work rather than a line of arithmetic.

`tests/test_impact.py` is what makes any of this believable. The arithmetic
tests work the expected figure out by hand, in the test, from the numbers in
the test — a test that called the same function to produce its expected value
would pass whatever the formula did.

## What the first live run changed

The analysis layer was built in Phase 3 and tested against recorded responses.
Recorded responses prove the parsing. They do not prove the key, the model id,
the rate limits, or whether the pipeline hands the model anything worth
reading. The first run against a real key and real Pakistani articles found
four things, three of which are fixed.

**The configured model did not exist.** `GROQ_MODEL` was
`llama-3.3-70b-versatile`, inherited from `.env.example` and never checked.
The key could not use it. `test-groq` now lists what the key *can* use and
says which one is configured, because a 404 from a stale model id looks
exactly like a dead key.

**The health check made a working key look broken.** It asked for
`{"ok": true}` with a 32-token budget. gpt-oss is a reasoning model and spends
about ninety-six tokens thinking before it emits anything, so JSON mode got an
empty completion and rejected it. A budget sized to the answer rather than to
the model is a self-inflicted failure.

**The estimator refused the commonest headline it will ever see.** A Pakistani
paper writes a fuel revision as *"petrol up Rs2 to Rs313"* — the new price and
the step, never the old price. Rs 311 is nowhere in that sentence, so the model
cannot report it and `verify.py` would discard it if it tried. Formula
version 2 derives the base from the two numbers that *were* read, which is the
same arrangement the rest of the system already runs on: the model reads, the
arithmetic is ours. Confidence stays low for a derived base, which is honest —
it is one step further from the text than two stated prices.

**And the big one: RSS articles were stored headline-only.** `RssSource` read
the feed and never fetched the article page, so `article_content` was empty for
every RSS source — which is all fifteen working ones. Groq was reading
headlines. It handled them well: topic, urgency, relevance and summaries all
came back sensible, and *not one figure was ever extracted*, because the
figures live in the body. That is the failure worth remembering from this
project: it looked like success at every stage, and the only symptom was an
estimator that always said it could not estimate.

Fixed in [Fetching the article](#fetching-the-article) below.

## Fetching the article

An RSS feed hands over a title, a link and a date. It does not hand over the
article — and the article is where the numbers are. *"Petrol up Rs2 to Rs313"*
is the headline; *"Rs313 per litre with effect from 5 December"* is paragraph
two. For three phases the pipeline stored what the feed gave it, which is why
every summary read correctly and no estimate was ever possible.

`app/sources/extract.py` is the pass that closes that. It runs between
collection and analysis, every five minutes.

**Why a separate pass, not part of the feed handler.** Collection walks every
due source and has to finish promptly; a hundred and fifteen article fetches,
each behind a per-domain delay, would turn a thirty-second pass into a quarter
of an hour and hold every source up behind the slowest publisher. Separating it
also means a page is only fetched for an article that survived de-duplication
*and* the headline filter — so a cricket report costs a publisher nothing,
where fetching inside the handler would have paid for it before anyone read
the headline. On a real run, 50 of 118 headlines were skipped without a single
request.

**The budget is the point, not the throughput.** Every request goes through
`PoliteClient`, which identifies us, obeys `robots.txt` and spaces requests per
domain. On top of that the pass is capped twice: 60 articles per run, and 8 per
source, so one newspaper publishing forty stories in an hour cannot take the
whole budget and leave the regulators unfetched. The per-source cap counts
*fetches*, not successes, so a site serving errors cannot burn a run on
retries.

**Every article ends somewhere that explains itself.** `body_status` is `done`,
`empty` (paywall, or text rendered in JavaScript), `failed` (retried twice,
then left), `disallowed` (robots said no — never retried, nothing is broken),
`skipped` (the headline filter) or `pending`. Analysis holds back only on
`pending`: sending an article to the model while its body is on the way would
spend the call on a headline and mark the article done, so the text would
arrive with nothing left to do. An article the extractor has *given up* on is
analysed on its headline, exactly as before, because a thinner alert beats
none.

**The number to watch is on the admin pipeline page**, above the funnel: how
many recent articles we actually have the text of, and which publishers we
cannot read at all. A source sitting at zero is a paywall or a JavaScript-only
site — a decision for a person, not something worth retrying for ever.

```bash
python -m app.cli extract            # one pass, with the coverage breakdown
```

Of 114 collected articles, **109 have a readable body** — Business Recorder
30/30, The News 29/29, The Express Tribune 25/25, Daily Times 10/10. The five
that do not are Board of Investment and PBS landing pages that link to a PDF,
where the text is in the document rather than the page.

**A correction worth recording**, because the monitoring caused it. An earlier
version of the coverage panel counted every collected article as the
denominator, so The News International showed 7/30 and I reported that its
pages were paywalled or JavaScript-rendered. They are neither. Twenty-three of
those thirty were never requested — our own headline filter had skipped them,
correctly, as domestic politics. A number that mixes *"we chose not to ask"*
with *"we asked and failed"* cannot answer the only question that panel exists
for, and it produced a confident wrong answer about four publishers. It now
counts attempts.

## Competitor intelligence

Two rules make this feature honest, and both are enforced by the schema rather
than by anybody remembering them.

**A suggestion is a question.** The brief asks the model to propose
competitors and, two paragraphs later, forbids inventing them. The resolution
is not prompt wording: a proposed name is stored with `status = SUGGESTED`,
and in that state it is not counted in a watchlist, never matched against an
article, never compared and produces no timeline. It appears in exactly one
place — a list headed *"are these your competitors?"* with the model's reason
beside it and a button to say no. A dismissed name is kept as `REJECTED` so it
is never proposed again, because asking twice is how a feature teaches people
to ignore it.

The model is asked for a name, a sector and one line of reasoning. It is not
asked for revenue, market share, headcount, pricing or recent activity,
because it has no evidence for any of those and *a field invites an answer*.

**A claim needs a sentence.** `company_developments.article_id` is `NOT NULL`,
so a claim about what a company did cannot be written without the article that
said it. The quoted sentence is checked against the article text before
storing and is printed under the claim — the same guarantee `verify.py` gives
for figures, applied to claims about companies. `verification` separates what
an article *said* from the model's *reading* of it, and an assessment is
labelled as one wherever it appears.

Where there is nothing, the interface says *"Not recorded"* or *"Nothing
reported"*. There is no revenue, market-share or pricing column anywhere in
this feature, because we have no source for them — and a competitor profile
with invented detail is worse than an empty one: it is the kind of wrong
somebody acts on.

A worked example from the first live run. Asked for competitors for a
Faisalabad textile mill, the model proposed Nishat Mills, Interloop, Sapphire,
Chenab and Yunus — all real firms in the right city and trade. Asked for a
precast concrete maker, it also proposed "Pak Precast Ltd.", which we could
not verify exists. **That is the system working**: the name sat on the
competitors page as a question nobody had answered, asserted nothing, and
would have been dismissed in one click. Had it been written straight to a
watchlist, it would have looked exactly like the five real ones.

The developments it then found were read from real articles:

> **National Refinery** · regulatory · 4 Dec 2026
> National Refinery joined industry protest against new petrol pricing formula
> *"Pakistan's oil refineries have lodged a strong protest with the government
> over unilateral changes to the petrol pricing mechanism…"* — The Express Tribune

Asked about a market report that mentioned a watched company only as *"Maple
Leaf Cement and Fauji Cement contributed another 216-point drag"*, it returned
nothing — correctly. A share price moving is not something a company did.

## The social intelligence engine

Five platforms are named in the brief. **Four of them cannot lawfully be read,
and saying so is the feature.**

The engine is three steps, kept apart on purpose so that the second stalling
on a platform's terms does not stop the first.

**Discovery** reads a competitor's own website and records the accounts it
links there. Nothing is searched for by name: a handle that resembles a
company name is a guess, and a guess attributed to a competitor is worse than
nothing. `evidence_url` -- the page of theirs the link was found on -- is
required on every stored account, so "how do you know this is theirs?" always
has an answer a reader can open.

**Collection** reads the accounts a platform offers a lawful method for,
through that platform's own API -- today that is YouTube -- plus the two
guest readers the operator has switched on in writing (LinkedIn's browser
path, off by default; Instagram's instaloader path, on by default since 18
December 2026 as the interim for the Gemini search path, which needs a paid
tier). No login is ever bypassed or performed.

| Platform | Can we collect? | What it takes |
|---|---|---|
| YouTube | Yes | A free API key, open quota |
| Instagram | As a guest, while `INSTAGRAM_COLLECTION=true` | Nothing; against Instagram's terms, throttled per address, public accounts only. The sanctioned route (Business Discovery) is not built |
| Facebook | Only with Page Public Content Access | An App Review that is refused more often than granted |
| X | Pay per read | Paid from the first call |
| LinkedIn | Only if you switch it on | Its terms forbid it; `SOCIAL_BROWSER_COLLECTION=true` reads the public page in a headless browser anyway |

The limitations travel with the account all the way to the screen. From a
blank panel, "LinkedIn forbids this", "X would charge for this", "nobody has
made a YouTube key yet" and "a bug" are indistinguishable -- and exactly one
of those is something the reader can fix this afternoon.

**Search** (`app/social/search.py`) asks Google, through Gemini's Google
Search tool, for a company's public Instagram, Facebook and X posts -- the
permalink, the caption or snippet as indexed, and a date where the result
carried one. No platform is fetched, and a URL the model wrote without a
search source behind it is marked as the model's own. **Nothing it finds
is stored.** The Gemini API terms forbid storing, caching or analysing
grounded results and forbid building an index from the links; until 17
December 2026 a nightly job did exactly that, and it has been removed with
the rows it wrote (migration `e3f4a5b6c7d8`). What exists instead is **"Check latest posts"** on each
confirmed competitor: one grounded call (`GEMINI_GROUNDING_MODEL`,
gemini-3.5-flash-lite) when the reader presses the button, under a
per-reader and a global daily cap (`GROUNDED_CHECKS_PER_USER_PER_DAY`,
`GROUNDED_CHECKS_PER_DAY`). Search grounding on current Gemini models is a
paid-tier feature (5,000 searches a month included, then $14 per 1,000;
the free-tier model, gemini-2.5-flash, is closed to new keys as of 18
December 2026), so the Gemini project needs billing enabled; without it the
button says so instead of "try again tomorrow".
The answer -- each post's platform, text, link and date, labelled "found by
Google Search" or "model's own, unverified"; the model's summary, labelled
"AI summary of search results"; and Google's Search Suggestions block,
rendered as returned -- goes to that reader and nowhere else. A reached
limit says "try again tomorrow" rather than erroring. No click is tracked.

**Browser collection** (`app/social/browser.py`) is the one place this
product presents itself as a browser rather than as itself. It drives a
headless Chromium through [scrapling](https://github.com/D4Vinci/Scrapling)
and reads the posts a company's public LinkedIn page shows a guest: the
post's own id, its text, a day-level date and its reaction and comment
counts. It is off by default and stays off until the operator sets
`SOCIAL_BROWSER_COLLECTION=true`, because LinkedIn's terms forbid it and that
is a decision for a person, not a default. Each platform was rendered in the
same browser on 9 December 2026: Facebook shows a sign-in wall, Instagram
shows counts and no posts, X shows "0 posts". No scraper changes that, and
the platform table says so beside each one. Install the browser once with
`.venv\Scripts\scrapling install`.

**Instagram guest reading** (`app/social/instagram.py`) reads a public
profile's recent posts through instaloader: caption, permalink, date, like
and comment counts, a view count on videos. It is on by default because the
user chose it on 18 December 2026 as the interim while the Gemini search
path waits for a paid tier; `INSTAGRAM_COLLECTION=false` turns it off. It
never signs in (a test reads the module for any such call), reads one page
of posts per profile with a pause between profiles, and reports a private
account, a sign-in wall or a throttle on the account rather than retrying.
Checked the same day: a public company profile reads in four to nine
seconds; a private one answers "login required" and is recorded as private.

A competitor's own **newsroom** is collected too, as an ordinary source at
tier 5, credibility 65: believed about its own announcements, ranked below
every newspaper, because a company is first-party on what it did and not
neutral about its market. For a Pakistani firm an expansion reaches its own
press page long before it reaches anyone's feed.

**Engagement** is arithmetic, with no model anywhere near it. Collecting a
channel costs three quota units rather than two: one to resolve the handle,
one to read the uploads, one to read their view, like and comment counts.
Against a free daily allowance of 10,000 that is still not the constraint on
any realistic watchlist. Views, likes
and comments are already stored against each post, so what their audience
does with what they publish is a median away — and asking a model to
characterise a trend it could not check would be inventing a finding.

It is medians rather than averages throughout: one video that happened to
travel is not what a channel typically gets, and a mean lets it claim
otherwise. A missing metric is left out rather than counted as zero, and
every figure says how many posts it is drawn from. Fewer than four posts
produces no trend at all, and a move inside fifteen per cent reads as steady
— telling somebody their rival is gaining ground on the strength of nine per
cent is how a dashboard teaches its reader to ignore it.

**Analysis** is the one social step that goes to Gemini. It reads a
competitor's recent posts together -- a campaign is three uploads in a
fortnight, and a model shown each alone cannot see one -- but every finding
names the single post it came from, and the quoted words are checked against
*that* post before anything is stored. A finding whose evidence is not in its
post is dropped.

```
python -m app.cli social            # find accounts, collect what is allowed
python -m app.cli social-analyse    # read what was collected
```

`social-analyse` is a separate command because it spends money on a model,
and a step that does should be asked for rather than ridden along with.

**What a post is evidence of.** These are first-party and promotional. They
are good evidence that a company *said* something and weak evidence that it
is true, so even a `reported` finding means "they said this", and the
interface says so rather than asserting it.

---

## Markets and currencies

Pakistan is the only launched market. Saudi Arabia, the UAE and Qatar are
defined in `app/countries.py` -- currency, symbol, minor units, timezone,
languages -- so the schema, the formatters and the API can carry them today,
and `launched` is False for all three.

**Defined is not launched, and it is enforced rather than documented.** A test
reads `config/sources.yaml` and fails if a market marked launched has no
source in its domain, so flipping the flag without doing the collection work
breaks the build. A business in Dubai would otherwise get a working profile, a
working dependency list and an empty feed.

Two things about money are worth knowing, because both were bugs:

**Lakh and crore are not a property of the rupee.** They are the South Asian
numbering system. Swapping the symbol and printing "SR 1.2 crore" to a reader
in Riyadh would be worse than printing rupees, because it would look
deliberate. `Country.grouping` carries that, and one formatter serves both.

**A price belongs to the fact it was read from, not to the reader.** A dollar
price in a Pakistani article is a dollar price; putting "Rs" in front of it
turns a quotation into a new and wrong claim. A borrowing, by contrast, is the
reader's own figure and follows their profile. A test parses every module
under `app/` and fails on any string that spells out a currency symbol by
hand, because seven of them once survived a currency migration untouched --
no formatter was called, so nothing failed.

---

## The intelligence layer

Groq is used for six jobs, not one, and each has its own file, its own JSON
schema and its own validation. All of them begin with the same charter
(`app/analysis/charter.py`), version-controlled in one place: a system prompt
pasted into six services drifts into six different products.

| Service | File | What it may not do |
|---|---|---|
| Event classification and fact extraction | `analysis/pipeline.py` | Report a figure that is not in the article — `verify.py` drops it |
| Translation | `analysis/translate.py` | — |
| Competitor discovery | `competitors/discovery.py` | Say anything about a proposed company beyond name and sector |
| Development extraction | `competitors/timeline.py` | Claim an action without a sentence from the article |
| Business profiler | `business/profiler.py` | Change anything until a person reviews it |
| Assistant | `business/assistant.py` | Answer from anything but this user's own retrieved rows |

**The profiler reads a business back to itself.** It takes the registration
answers and produces a summary, dependencies, commodities, keywords, risks and
openings. The brief's rule is that this must be reviewed rather than assumed,
and that is structural: the output lands in `business_briefs` and nothing in
the system reads it. Matching reads `monitoring_keywords` and
`main_materials`, columns a person owns, and a brief's suggestions reach them
only when somebody ticks a box. **An unreviewed brief that is wrong costs the
reader nothing.**

It is also the one place a model is allowed to reason without a source,
because the claims are about the business the user has just described and the
user *is* the source. Risks and openings are labelled as our reading wherever
they appear.

**The assistant answers from retrieval, never from memory.** Every question
triggers a database read scoped to the asking user; the model gets those rows
and is told to answer from them alone. Section 11's tenant rule is enforced in
`retrieve()`, where every query carries `user_id` — not in the prompt, because
no wording stops a model using context it was handed. The way to keep one
company's data out of another's answer is never to put it in the request.

Three real answers from the first run, which is the whole argument for the
design:

> **"How are fuel prices affecting my business?"**
> *"The government raised petrol to Rs313/L (+Rs2) and cut diesel to Rs341/L
> (−Rs1) … Because fuel and transport account for 18% of your total costs …
> a net monthly saving of Rs2,444–Rs3,802"* — citing alerts [1][7][11], and
> quoting a figure the application calculated rather than one it produced.

> **"What is Lucky Cement's market share and annual revenue?"**
> *"Not stated in the source."* — confidence flagged low.

The second is the one that matters. A chat box is the easiest surface in this
product to break the rules on: it invites a general-knowledge answer, and a
general-knowledge answer about a Pakistani company's revenue looks exactly
like a real one.

## The admin portal

At `/admin`, behind a login. Create the first account from the command line:

```
python -m app.cli create-admin
```

The password is asked for interactively and never read from an argument,
because a command line ends up in shell history and in the process list.

| Page | What it answers |
|---|---|
| Overview | Is anything broken, and what has the system done today? |
| Health | Database, worker heartbeat, each scheduled job, open incidents, silent sources. Has a button that makes one real Groq call. |
| Sources | Every source with its status, last fetch and last error. Switch one off without editing a file or redeploying. |
| Pipeline | The funnel — collected, de-duplicated, pre-filtered, analysed, relevant — and recent runs. |
| Articles | Browse and filter everything collected; open one to see our summary, the figures kept and the sentence each came from. Correct the model where it is wrong. |
| Groq | Calls, success rate, 429s, unparsable replies, latency, tokens — and the verbatim reply for every failure, so the prompt can be fixed. |
| Translation | Urdu beside the English it produced. Urdu sources stay off until this has been read by a person. |
| Estimator | The coefficients the cost formulas multiply by, editable, each with what it means and where it came from — plus how many estimates were answered, and the reasons the rest were refused. |

Two things worth knowing about how it behaves:

**Corrections never overwrite the model.** An admin's judgement goes into its
own columns, so the *override rate* stays measurable — and that rate is the
cheapest honest proxy we have for how accurate the model is being. Every
correction also writes a row to `audit_log`: who, what, when, and what it was
before.

**Switching a source off sets `enabled_override`, not `enabled`.** The worker
reloads `config/sources.yaml` on every collection pass and overwrites each
configuration field from the file. Without a separate column, switching off a
misbehaving publisher would last fifteen minutes.

To see the pages with something in them before real collection has run:

```
python -m app.cli seed-demo          # obviously fake data
python -m app.cli seed-demo --purge  # remove it again
```

Everything that command writes is fake, and every demo article lives on
`demo.marketgrind.invalid` — a reserved domain that can never resolve, so demo
rows cannot be mistaken for collected ones.


## The design system

Run the app and open **`/style-guide`** (development only). Every component is
on that page in light and dark, which is how the Phase 7 pages get built —
from things that already exist, rather than invented and then styled by hand.

### Why this is hand-written CSS and not Tailwind

The brief specifies Tailwind, and the admin portal uses it: compiled ahead
of time from `app/templates/admin` into `app/static/css/admin.css` by
`npm run build:admin-css` in `web/`, with the Tailwind that `web/` already
has. (It used to arrive from the Play CDN and compile in the browser, which
needed `'unsafe-eval'` and two third-party hosts in the content-security
policy; the policy is `script-src 'self'` now, and `tests/test_admin.py`
fails when the stylesheet is older than the templates.) The customer-facing
pages are a different problem, and I made a different call — flagging it
here because it is a deviation.

The Play CDN shipped about 380 KB of JavaScript and then generated the
stylesheet in the browser on every page load, leaving the page unstyled until
it finished. The reader here is an SME owner in Pakistan, usually on a phone,
usually on a mobile connection, opening an alert to find out whether today's
fuel price change affects them. Compiling CSS in front of them is the wrong
trade, and at the time there was no Node in the repository to build it with.

The deciding reason is Phase 6. Alert emails must have their colours written
inline, because email clients strip stylesheets — so something has to hold
those values outside Tailwind regardless. That something is
`app/design/tokens.py`, and a test keeps the stylesheet in step with it.

The result is 23 KB of CSS, cached, with no JavaScript. If you would rather
have Tailwind on the public pages too, say so and I will convert it.

### Two decisions worth knowing

**Brand colour carries no meaning.** The teal is for the masthead, links and
the primary button, and nowhere else. Everything that tells a reader something
comes from the semantic scale, so the page can be read at a glance.

**Up is red.** For a business watching its costs, a price going up is bad
news — the opposite of a stock chart. That is decided once, in
`DIRECTION_TONE`, so no template decides it again. Urgency also carries a dot
as well as a colour, because roughly one man in twelve cannot reliably tell
our red from our green, and urgency is the one thing that must not be missed.

Right-to-left for Urdu is nearly free: the stylesheet uses logical properties
(`padding-inline`, `border-inline-start`) throughout rather than left and
right, and a test enforces that.


## Alerts and email

Four ways an article reaches somebody: a **topic** they follow, a **company**
they track, a **city** they are in, or a saved search (Phase 11). The reason
is stored with every match and shown in the email — *"sent because you track
Lucky Cement"* — because an alert a reader cannot account for is an alert they
resent, and the line is also how they work out which setting is making the
noise.

Two kinds of message:

- **Immediate** — one high-urgency article, emailed as soon as it is matched.
  A fuel price change takes effect at midnight; a reader who hears about it in
  tomorrow's digest has been told too late to act.
- **Digest** — everything else, once a day at the hour the user chose. The
  hour is compared in Asia/Karachi, not UTC: somebody who asks for 8 am means
  8 am where they are.

### Never twice

*Never tell the same user about the same article twice* is a unique constraint
on `notification_items (user_id, article_id)`, not a check in Python. The send
path writes the `notification` row and claims its articles **before** calling
the provider, so a retried job, a scheduler that fires twice, or two workers
during a deploy all produce the same result. An article that was already sent
simply drops out of the message being built.

### Choosing a provider

```
EMAIL_PROVIDER=console   # default: prints the message, sends nothing
EMAIL_PROVIDER=resend    # needs EMAIL_API_KEY
EMAIL_PROVIDER=brevo     # needs EMAIL_API_KEY
```

Both Resend and Brevo are implemented, so choosing between them is a line in
`.env` rather than a day's work — and neither costs anything until you set a
key. Both are called with `httpx`, which the project already has, rather than
each one's SDK.

`console` is the default on purpose: a development machine that is one typo
away from emailing a real customer will eventually do it.

```
python -m app.cli match                    # match analysed articles to users
python -m app.cli send --kind both         # send what is outstanding
python -m app.cli preview-email            # write samples to files to proof-read
python -m app.cli test-email you@company.pk
```

`test-email` sends a real message deliberately. The things that break — a
wrong key, an unverified sender domain, a DNS record nobody added — all look
fine until a message is actually accepted.

### Unsubscribing

Every message carries `List-Unsubscribe` headers and a link. The link is a
signed token, so it works for someone who is not logged in, on a device they
have never used, years later — and it **never expires**, deliberately. A dead
unsubscribe link is how a sender gets reported as spam instead.

A `GET` on that link never unsubscribes anybody; it shows a page with a
button. Mail scanners and corporate security products fetch every URL in a
message before the reader sees it, and if the `GET` acted, those readers would
be unsubscribed by their own spam filter.


## The application

Every page below is served by Next, which calls `/api/v1` for its data.

| Page | What it is for |
|---|---|
| `/login`, `/register` | Sign in, or create an account |
| `/onboarding` | Four short steps about the business, then competitor discovery |
| `/overview` | Today: what needs attention, what changed, what else happened |
| `/feed` | Everything, filterable by topic, urgency, unread and saved |
| `/feed/{id}` | One event: our summary, the figures with their evidence, why it reached you |
| `/competitors` | Who is being watched, what they announced, what they published |
| `/dependencies` | What the business buys, and what those things cost |
| `/impact` | What a change is estimated to cost, with the arithmetic shown |
| `/ask` | A question answered from what we have collected |
| `/settings` | Email timing, what you follow, your business, costs, password, devices |

The Python application still renders two pages, and deliberately: `/unsubscribe`
and `/settings/email` are reached from inside an email by somebody with no
session, on a device they have never used, where a signed token in the link is
the whole of the authentication. The admin portal is server-rendered too.

Three decisions worth knowing about:

**Onboarding is one page, not a wizard.** A five-step flow loses people, and
everything needed fits on one screen. Only the industry is required, three
sensible topics start ticked, and the page says — twice — that all of it can
be changed later. Fear of getting it wrong permanently is what stops people
finishing a form.

**Every alert says why it reached you.** *"You are seeing this because you
track Lucky Cement."* An alert a reader cannot account for is one they
resent, and the line doubles as the route to turning down whatever is noisy.

**Where a figure is missing, the page says so.** An alert with no extractable
number shows *"we cannot estimate the cost of this one: the article gives no
figure to work from"* rather than an empty panel or a guess.

### Sessions moved into the database

Phase 4 signed the whole session into a cookie, which was right for a portal
with two accounts. It has one property that does not survive real users: a
signed cookie cannot be revoked, so "sign out everywhere" cannot work and
deactivating an account leaves the person signed in.

The cookie now carries a *session id* and the `sessions` row is the
authority — the table has been in the schema since Phase 1 for exactly this.
The cookie is still signed, so a forged id never reaches a database lookup;
the row is still checked, so a stolen cookie dies the moment the session is
deleted. Changing a password now signs out every other device, and the
settings page lists them.

## Configuration

Every setting lives in `.env` and is documented inline in `.env.example`. The
ones worth knowing about:

- `ENVIRONMENT` — `development` is forgiving; `production` **refuses to start**
  if `SECRET_KEY`, `GROQ_API_KEY` or `ADMIN_ALERT_EMAIL` is missing, or if the
  email provider is still `console`. That is deliberate: the dangerous failure
  is a live server that silently delivers nothing.
- `TIMEZONE` — `Asia/Karachi`. The deployment's own clock: the admin portal
  and anything rendered for nobody in particular. Each business keeps its
  own timezone (set from its city at onboarding, changeable in settings),
  and its digest and every time in its emails are on that clock.
- `GEMINI_TIER` — `free` (the default) or `paid`. On Google's unpaid tier
  prompts and outputs may be used to improve its products and read by human
  reviewers, so while this says `free` every model task that carries a
  reader's own business data is answered by Groq, and Gemini sees only work
  whose prompt holds nothing of theirs. The admin LLM page and
  `python -m app.cli llm-status` show the routing task by task.
- `EMAIL_PROVIDER` — `console` writes the email to the log instead of sending
  it, so development cannot email a real person by accident.
- `USER_AGENT` — how we identify ourselves to every site we fetch. Put a real
  contact address in it before pointing this at live sources.
- `PER_DOMAIN_DELAY_SECONDS` — the minimum gap between two requests to the same
  website. Politeness, not speed.
- `COLLECT_INTERVAL_MINUTES` — how often the worker asks which sources are
  due (15). Each source carries its own `fetch_interval_minutes` in
  `config/sources.yaml`, from 5 to 1440, and is only fetched when that has
  elapsed; set a slow ministry page to 180 and it is read every three hours.
  Feeds are fetched conditionally: the `ETag` and `Last-Modified` a feed
  last answered are kept on the source row and sent back, so an unchanged
  feed answers 304 with no body. The admin sources page shows what share of
  the last day's fetches that was.

## External services and their limits

| Service | What we use it for | Cost | Limits |
|---|---|---|---|
| **Groq** | Reading articles and extracting facts; Urdu translation later | Free tier | **Measured, not guessed.** On the free tier with `openai/gpt-oss-120b` the binding limit is **8,000 tokens per minute**: a twelve-article pass hit a 429 on the eleventh. `GROQ_MODEL` must be an id the key can actually use — `python -m app.cli test-groq` lists them and checks the configured one, because a config file naming a retired model is the failure that looks like a broken key. Note that gpt-oss is a *reasoning* model: it spends tokens thinking before it emits anything, so a token budget sized to the answer returns nothing at all. Every call is recorded in `llm_call_log`, so the admin portal shows real usage and real 429 counts rather than estimates. |
| **Email provider** (Resend or Brevo) | Sending alerts and digests | Both have free tiers | **Not chosen yet.** The code talks to a small provider interface, so switching is a config change. |
| **Tavily web search** | Finding a small business's competitors, suppliers and customers on the web (optional; `TAVILY_API_KEY`) | Free plan: 1,000 credits a month, 1 per search | Terms read 17 Dec 2026: licensed for internal business use including integration into an application; no clause on retaining results; the acceptable-use policy forbids scraping the service itself. We store only our own derived record (name, verified homepage, the page that proved it), never the results. Budgeted in the database: `SEARCH_MONTHLY_CREDITS` for everyone, `SEARCH_MONTHLY_CREDITS_PER_USER` each; the admin LLM page shows the ledger and discovery says when it is spent. |
| **GDELT DOC 2.0** | Finding coverage of a watched company anywhere, and a market's industry topics in its own press | Free, no key | One request every five seconds, which the collector enforces, and `GDELT_MAX_QUERIES_PER_PASS` per pass. Rolling three-month index; we ask for three days per company and one day per topic set. Only headline, URL, domain, time and language come from GDELT; the article is read from the publisher. A hit from a domain in `sources.yaml` is filed under that source; any other domain is stored at credibility 30 under the search row and is never an immediate alert on its own. |
| **Pakistani news and government sites** | The actual content | Free | No API. We use RSS where it exists, polite HTML fetching where it does not, and PDF parsing for things like tender notices. `robots.txt` is respected and requests to the same domain are spaced out. |
| **Google Gemini** | The judgement tasks listed on the admin LLM page, and reading a competitor's public posts | Free tier | On the free tier Google may use prompts and outputs to improve its products, so any task carrying a reader's business data stays on Groq until `GEMINI_TIER=paid`. Search grounding is not on the free tier for the 3.x models. The key is sent in a header, never in the URL. |
| **YouTube Data API** | A competitor's public uploads | Free, 10,000 units a day | The official API; the one platform that permits this. |

No paid service is used anywhere in this project without being agreed first.

## Rules this project follows

These are not optional and they are built into the code, not just written down:

1. **We never show a full article.** Users see the headline, the source name,
   the date, a link, and *our own* summary. The extracted text is used
   internally for analysis and is never rendered.
2. **We identify ourselves honestly** with a real User-Agent and a contact
   address, respect `robots.txt`, and rate-limit per domain.
3. **Social media is read only where the owner has decided to.** YouTube
   uploads come through the official Data API, which permits it. A
   competitor's public LinkedIn company page is read in a headless browser
   only when `SOCIAL_BROWSER_COLLECTION=true`; LinkedIn's terms prohibit
   automated collection, and the owner of this installation has chosen to
   accept that risk by switching it on. Nothing is collected from Facebook,
   Instagram, X, TikTok, Reddit or Telegram, and Google Search results are
   never stored (the Gemini API terms forbid it).
4. **Secrets only come from the environment.** None are hardcoded, and the
   logger scrubs them if a third-party library ever echoes one.
5. **Impact figures are estimates, not advice.** Every impact card shows the
   assumptions behind it, a range rather than a single number, a confidence
   level, and the label *"Estimate based on your profile and public data, not
   financial advice."*
6. **Monitoring data is real.** Every figure in the admin portal comes from a
   recorded event. There are no mocked dashboards. A separate, clearly marked
   demo-data command exists for testing the interface before real data exists.

## Build phases

| | Phase | Status |
|---|---|---|
| 0 | Repository, Docker, config, logging, database connection, migrations | **Done** |
| 1 | Database schema, including monitoring tables and topic seed data | **Done** |
| 2 | Collector, `sources.yaml`, source verification report | **Done** |
| 3 | Language handling and Groq analysis | **Done** |
| 4 | Admin portal: health, sources, pipeline, translation, LLM quality | **Done** |
| 5 | Design system and base layout, light and dark | **Done** |
| 6 | Matching, alerts and email | **Done** |
| 7 | User pages and the dashboard | **Done** |
| 8 | Business Impact Estimator | **Done** |
| 9 | Incident detection, admin email alerts, log viewer | **Done.** `app/incidents.py` opens an incident for a source failing for a day, the day's model allowance spent, or a silent worker; clears it when the condition ends; emails `ADMIN_ALERT_EMAIL` once per incident |
| 10 | Test suite | **Done.** 1,070 tests |
| 11 | Saved searches, bookmarks, weekly email, team accounts | **Bookmarks done**; the rest not started |
| 12 | AWS deployment guide | |

Built since, against the development brief rather than the original phases:

| | Work | Status |
|---|---|---|
| A | Geography and currency: a country registry, currency-neutral columns and API | **Done** |
| B | All model calls routed through one layer, with caching, pacing and fallback | **Done** |
| C | Three more industries: vehicles, property, furniture | **Done** |
| D | Onboarding completed to the brief: country, objectives, suppliers | **Done** |
| E | Social engine: discovery, verification, collection (YouTube API; LinkedIn by browser when switched on), analysis, dashboard | **Done** |
| F | The impact estimator given its own endpoint and page | **Done** |
| G | Startup evaluation across the brief's nine dimensions | **Removed** -- built, then taken out of the product; `app/startup/`, `/api/v1/evaluate`, the `evaluate` command and the page are gone |
| H | Retire the Jinja frontend; port login, register and settings to Next | **Done** |

There is one customer frontend now. Next serves every page and calls
`/api/v1` for all of it; the Python application keeps the admin portal and the
two token-authenticated pages that emails link to. Next rewrites `/api/*` to
FastAPI on one origin, so there is no CORS and no bearer token in JavaScript.

The session cookie never changed through any of the port -- same name, same
signature, same `sessions` row -- which is why the admin portal still posts
forms to its own login beside a frontend that posts JSON to `/api/v1/auth`.
