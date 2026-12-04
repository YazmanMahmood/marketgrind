# MarketGrind

**What it is:** a service that watches Pakistani news and official sources and
tells a Pakistani business what happened today that affects *its* costs,
supply and operations — fuel prices, the rupee, SBP and FBR decisions, import
duties, strikes, road closures — plus news about the competitors it tracks.
Alerts arrive by email, and there is a web dashboard.

**Who it is for:** construction firms, manufacturers, importers and dealers,
traders and similar small and medium businesses. Pakistan only.

**Status: Phase 0 — the skeleton.** The repository, Docker setup,
configuration, logging, database connection and migration tooling exist and
the test suite passes. Nothing is collected or analysed yet; that starts in
Phase 2. See [Build phases](#build-phases) for what is done and what is not.

---

## Table of contents

- [Setup](#setup)
- [Running it](#running-it)
- [How it is put together](#how-it-is-put-together)
- [What each file does](#what-each-file-does)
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
docker compose run --rm app pytest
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
collect -> clean & de-duplicate -> detect language -> translate if needed
   -> analyse with Groq -> match to users -> alert
```

The important architectural rule, which the Business Impact Estimator depends
on: **the language model never invents a number.** Groq's only job is to read
an article and pull out facts — "petrol, up, 9.5, PKR per litre, effective
2026-12-01". The actual "this may cost you between X and Y per month"
calculation is done by ordinary Python arithmetic in one documented file, from
those facts plus the business's own profile. If a needed fact is missing, the
product says *"impact can't be estimated"* rather than guessing.

## What each file does

| Path | What it is |
|---|---|
| `app/config.py` | Every setting in the system, read from environment variables and validated at startup. Nothing else reads `os.environ`. |
| `app/logging.py` | Structured logging. One JSON object per line in production, readable lines locally. Scrubs secrets from log output as a last line of defence. |
| `app/db.py` | The database engine, session handling and the `Base` class every table inherits from. |
| `app/models/` | The tables. Empty until Phase 1. |
| `app/main.py` | The web application and the `/health` endpoint. |
| `app/worker.py` | The scheduler. Currently runs one job — the heartbeat that proves it is alive. |
| `alembic/` | Database migrations. Each change to the schema is a numbered file here. |
| `Dockerfile` | How the image is built. Two stages so build tools do not ship to production. |
| `docker-compose.yml` | The three services, their health checks and how they connect. |
| `tests/` | The test suite. |
| `.env.example` | The template for your `.env`, with every setting explained. |

## Configuration

Every setting lives in `.env` and is documented inline in `.env.example`. The
ones worth knowing about:

- `ENVIRONMENT` — `development` is forgiving; `production` **refuses to start**
  if `SECRET_KEY`, `GROQ_API_KEY` or `ADMIN_ALERT_EMAIL` is missing, or if the
  email provider is still `console`. That is deliberate: the dangerous failure
  is a live server that silently delivers nothing.
- `TIMEZONE` — `Asia/Karachi`. All scheduling and all displayed times are
  Pakistan time.
- `EMAIL_PROVIDER` — `console` writes the email to the log instead of sending
  it, so development cannot email a real person by accident.
- `USER_AGENT` — how we identify ourselves to every site we fetch. Put a real
  contact address in it before pointing this at live sources.
- `PER_DOMAIN_DELAY_SECONDS` — the minimum gap between two requests to the same
  website. Politeness, not speed.

## External services and their limits

| Service | What we use it for | Cost | Limits |
|---|---|---|---|
| **Groq** | Reading articles and extracting facts; Urdu translation later | Free tier | Rate-limited per minute and per day, and the limits differ per model. *To be confirmed against Groq's own published limits in Phase 3 — no figures are guessed here.* Every call is recorded in `llm_call_log`, so the admin portal shows real usage and real 429 counts rather than estimates. |
| **Email provider** (Resend or Brevo) | Sending alerts and digests | Both have free tiers | **Not chosen yet.** The code talks to a small provider interface, so switching is a config change. |
| **Pakistani news and government sites** | The actual content | Free | No API. We use RSS where it exists, polite HTML fetching where it does not, and PDF parsing for things like tender notices. `robots.txt` is respected and requests to the same domain are spaced out. |
| **Google News RSS** | Finding news about a specific tracked company | Free | Undocumented and rate-limited; treated as the least reliable source and isolated so it cannot take a collection run down. Phase 2 verifies whether it works at all before we rely on it. |

No paid service is used anywhere in this project without being agreed first.

## Rules this project follows

These are not optional and they are built into the code, not just written down:

1. **We never show a full article.** Users see the headline, the source name,
   the date, a link, and *our own* summary. The extracted text is used
   internally for analysis and is never rendered.
2. **We identify ourselves honestly** with a real User-Agent and a contact
   address, respect `robots.txt`, and rate-limit per domain.
3. **No social media collection.** No Facebook, X, Instagram, LinkedIn,
   TikTok, YouTube, Reddit or Telegram. The source layer is built so that a
   licensed or official API source could be added later without redesigning it.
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
| 1 | Database schema, including monitoring tables and topic seed data | Next |
| 2 | Collector, `sources.yaml`, source verification report | |
| 3 | Language handling and Groq analysis — *review point* | |
| 4 | Admin portal: health, sources, pipeline, translation, LLM quality | |
| 5 | Design system and base layout, light and dark | |
| 6 | Matching, alerts and email | |
| 7 | User pages and the dashboard | |
| 8 | Business Impact Estimator | |
| 9 | Incident detection, admin email alerts, log viewer | |
| 10 | Test suite | |
| 11 | Saved searches, bookmarks, weekly email, team accounts | |
| 12 | AWS deployment guide | |
