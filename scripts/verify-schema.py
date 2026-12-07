"""Run every migration against a real PostgreSQL, then check the ORM agrees.

    python scripts/verify-schema.py

**Why this exists.** The test suite deliberately has no database. It compiles
every statement against the PostgreSQL dialect, which catches the SQL a
stub session cannot -- but a statement that compiles is not a schema that
builds, and a schema that builds is not one the ORM agrees with.

Two bugs got past a green suite for exactly that reason:

  * `stories.lead_article_id` was declared with `use_alter` inside an
    `op.create_table`, which Alembic silently discards. For thirteen
    revisions the column advertised ON DELETE SET NULL and the table had no
    foreign key at all.
  * `op.drop_constraint("ck_company_developments_development_kind", ...)`
    runs the metadata naming convention over a name that already carries it,
    producing `ck_company_developments_ck_company_developments_develop_0c41`.
    That one was caught by rendering the migration offline, but only because
    somebody thought to look.

Neither is the kind of mistake a reviewer reliably spots. Both are the kind
a database answers in a second.

**What it does.** Starts a throwaway container, migrates it from empty to
head, round-trips the newest revision down and up again, and asks Alembic's
autogenerate whether the ORM and the result differ. Then it destroys the
container. Nothing it touches outlives the run.

Requires Docker. If Docker is not available, `scripts/local-db.cmd` starts a
local cluster and this will use an existing DATABASE_URL instead -- but only
one pointing at localhost, because the comparison writes nothing and the
migrations most certainly do.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
import uuid

CONTAINER = f"mg-verify-{uuid.uuid4().hex[:8]}"
IMAGE = "postgres:17-alpine"
PORT = 55433
URL = f"postgresql+psycopg://mg:throwaway@127.0.0.1:{PORT}/mg"

#: Hosts a migration may be run against by this script. The guard is the
#: point: this is a destructive, schema-rewriting run, and the cost of
#: pointing it at a staging database by leaving an environment variable set
#: is not one worth risking for the convenience of not checking.
LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")


def run(*args: str, **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, **kwargs)


def docker_available() -> bool:
    try:
        return run("docker", "version").returncode == 0
    except FileNotFoundError:
        return False


def start_container() -> None:
    print(f"starting {IMAGE} as {CONTAINER} on :{PORT}")
    result = run(
        "docker", "run", "-d", "--rm", "--name", CONTAINER,
        "-e", "POSTGRES_PASSWORD=throwaway",
        "-e", "POSTGRES_USER=mg",
        "-e", "POSTGRES_DB=mg",
        "-p", f"{PORT}:5432",
        IMAGE,
    )
    if result.returncode != 0:
        sys.exit(f"could not start the container:\n{result.stderr}")

    for _ in range(60):
        if run("docker", "exec", CONTAINER, "pg_isready", "-U", "mg", "-d", "mg").returncode == 0:
            print("  ready")
            return
        time.sleep(1)
    stop_container()
    sys.exit("the container never became ready")


def stop_container() -> None:
    run("docker", "rm", "-f", CONTAINER)


def alembic(*args: str, url: str) -> None:
    env = {**os.environ, "DATABASE_URL": url, "PYTHONIOENCODING": "utf-8"}
    result = subprocess.run(
        [sys.executable, "-X", "utf8", "-m", "alembic", *args],
        env=env, capture_output=True, text=True,
    )
    if result.returncode != 0:
        print(result.stdout)
        print(result.stderr)
        raise SystemExit(f"alembic {' '.join(args)} failed")
    # Alembic logs the revisions it ran to stderr.
    for line in result.stderr.splitlines():
        if "Running" in line:
            print("  " + line.split("alembic.runtime.migration] ")[-1])


def compare(url: str) -> list:
    """Alembic's autogenerate diff between the ORM and the live schema."""
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from sqlalchemy import create_engine

    import app.models  # noqa: F401  -- registers every table on the metadata
    from app.db import Base

    engine = create_engine(url)
    with engine.connect() as connection:
        context = MigrationContext.configure(
            connection,
            opts={"compare_type": True, "compare_server_default": False},
        )
        return compare_metadata(context, Base.metadata)


def main() -> int:
    sys.path.insert(0, os.getcwd())

    existing = os.environ.get("DATABASE_URL", "")
    owned = False

    if existing:
        if not any(host in existing for host in LOCAL_HOSTS):
            sys.exit(
                "DATABASE_URL does not point at localhost. This script runs "
                "migrations, which rewrite a schema; refusing to touch it."
            )
        url = existing
        print(f"using the DATABASE_URL already set ({url.split('@')[-1]})")
    elif docker_available():
        url = URL
        owned = True
        start_container()
    else:
        sys.exit(
            "no DATABASE_URL and no Docker. Start one with "
            "scripts\\local-db start, or install Docker."
        )

    try:
        print("\nmigrating from empty to head")
        alembic("upgrade", "head", url=url)

        print("\nround-tripping the newest revision")
        alembic("downgrade", "-1", url=url)
        alembic("upgrade", "head", url=url)

        print("\ncomparing the ORM against the result")
        diff = compare(url)
        if diff:
            print(f"\n{len(diff)} DIFFERENCE(S):\n")
            for item in diff:
                print(f"  {item}")
            print(
                "\nThe ORM and the migrations disagree. Either a migration is "
                "missing a change the models already declare, or a model is "
                "missing one the migrations made."
            )
            return 1
    finally:
        if owned:
            print(f"\nremoving {CONTAINER}")
            stop_container()

    print("\nCLEAN: every migration ran, and the ORM agrees with the result.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
