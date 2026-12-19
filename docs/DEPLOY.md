# Deploying MarketGrind

The single runbook for a production deploy on the Docker Compose host.
Run every command from the repository root on that host. How the host
itself is set up on AWS is a separate guide (`docs/DEPLOY-AWS.md`); this
file is the same whatever runs the host.

All commands use the base file plus the production override:

```
DC="docker compose -f docker-compose.yml -f docker-compose.prod.yml"
```

The override matters. The base file mounts `./app` into the containers
and runs uvicorn with `--reload`, which suits a laptop. In production that
would put new code live the moment you `git pull`, before its migration
has run. With the override, containers run the code baked into their
image, so nothing changes until step 9 recreates them.

## Before you start

1. **Know the target.** Note the commit you are deploying and the one
   running now (`git rev-parse HEAD`). You need the second for a rollback.
2. **Disk space.** A backup is roughly the size of the database; check
   with `df -h .` and `$DC exec -T db du -sh /var/lib/postgresql/data`.
3. **Pick a quiet time.** The worker stops for the migration, a minute or
   two. Digests go out at each business's chosen hour; avoid the top of an
   hour if you can.

## Steps

1. **Fetch the code.**
   ```
   git fetch origin
   git pull --ff-only origin main
   ```

2. **Set the build-time variables in `.env`.** The frontend bakes these in
   when it is built, so they must be right before step 4. Both are named on
   the privacy page's list of processors:
   ```
   NEXT_PUBLIC_HOST_REGION=Frankfurt, Germany          # where servers and database are
   NEXT_PUBLIC_EMAIL_PROVIDER_REGION=Brevo (European Union)
   ```
   Use the real values for this installation. Also check that
   `NEXT_PUBLIC_SITE_URL` equals `APP_BASE_URL`. Left empty, the page says
   the operator has not stated them.

3. **Back up the database**, into a file whose name you keep, and check
   that exact file:
   ```
   mkdir -p backups
   F=backups/marketgrind-$(date +%Y%m%d-%H%M).dump
   $DC exec -T db pg_dump -U marketgrind -d marketgrind -Fc > "$F"
   ls -l "$F"                                        # not zero bytes
   $DC exec -T db pg_restore --list < "$F" | head    # a table of contents, not an error
   echo "$F"                                         # write it down for a rollback
   ```
   Use your `POSTGRES_USER` and `POSTGRES_DB` if they are not the default
   `marketgrind`. Copy the file off the host (S3 or similar) before going
   further.

4. **Build the new images while the old ones keep running.** Nothing is
   down yet.
   ```
   $DC build app worker web
   ```

5. **Stop the worker** so no scheduled job runs during the migration:
   ```
   $DC stop worker
   ```

6. **Migrate**, then confirm the head:
   ```
   $DC run --rm app alembic upgrade head
   $DC run --rm app alembic current      # f2a3b4c5d6e8 (head) for this release
   ```
   Every migration in this release is additive (new tables, and nullable
   or defaulted columns), so the old app keeps working against the new
   schema for the minute until step 9.

7. **Load the source list.** New rows this release: Find a Tender, and
   the new-market sources, which stay switched off.
   ```
   $DC run --rm app python -m app.cli sync-sources
   ```

8. **Note the time** (UTC). The checks in step 12 count from it:
   ```
   DEPLOYED_AT=$(date -u +%Y-%m-%dT%H:%M:%S+00:00); echo "$DEPLOYED_AT"
   ```

9. **Start the new containers.** App and web are recreated, the worker
   starts:
   ```
   $DC up -d app worker web
   $DC ps                                # app, worker and web become healthy
   ```

10. **Health check.** The API is published on the host's loopback
    (`127.0.0.1:${APP_PORT:-8000}` in `docker-compose.yml`), so from the
    host:
    ```
    curl -fsS http://127.0.0.1:8000/health
    ```
    The app image has no curl. If the port is not published on your host,
    check from inside the container instead:
    ```
    $DC exec -T app python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health').read().decode())"
    ```

11. **Re-queue analysis that failed after the Stage 1 deploy.** This release
    fixes the pipeline bug from commit 981ca0f. Dry run first. Pass the
    time 981ca0f went live with `--since` if you know it; the default is
    when it was committed.
    ```
    $DC run --rm app python -m app.cli requeue-failed-since --dry-run
    $DC run --rm app python -m app.cli requeue-failed-since
    ```

12. **Run the post-deploy checklist**, now and again after a collection
    cycle:
    ```
    scripts/deploy-check.sh "$DEPLOYED_AT"
    ```

## Post-deploy checklist

`scripts/deploy-check.sh` runs all of these through docker compose and
prints PASS, FAIL or WAIT per line. It changes nothing.

| Check | Passes when |
|---|---|
| API health | `/health` says `healthy` |
| The Prices page loads | the frontend serves `/costs/prices`, and `/api/v1/facts` answers 200 for a real reader |
| A new priced article is analysed | at least one article with a price figure finishes analysis after the deploy. WAIT for up to two hours: collection runs every 15 minutes and analysis every 5, but a source has to publish a figure first |
| The worker heartbeat is fresh | the heartbeat file is under three minutes old |
| No new incidents | no incident opened since the deploy is still open |
| The requeue count dropped to zero | `requeue-failed-since --dry-run` would find nothing |

Run it right after step 11, where the article line will say WAIT, then
again after about half an hour. Exit code 0 is all clear, 3 is still
waiting, and 1 means look now.

## Rolling back

**A rollback loses data written after the backup.** Restoring the dump
puts the whole database back to its state at step 3. Every article
collected, alert sent, sign-up, team change, note and price watch since
then is gone, and emails already sent cannot be unsent.

**Fix forward instead** whenever the problem is in code and the data is
sound: a page erroring, a job failing, a wrong label. Commit the fix, or
`git revert` the bad commit, and run steps 1 and 4 to 12 again. The
migrations in this release only add, so the previous code also runs
against the new schema. You can redeploy the previous commit's images
**without** restoring the database.

**Restore the backup only** when the data itself is damaged, for example
a migration or command that wrote wrong values or deleted rows:
```
$DC stop app worker web
git checkout <previous commit>
$DC build app worker web
$DC exec -T db pg_restore -U marketgrind -d marketgrind --clean --if-exists < "$F"
$DC up -d app worker web
curl -fsS http://127.0.0.1:8000/health
```
`$F` is the file from step 3. Tell readers if their recent changes were
lost.

## This release (December 2026)

- Migrations to `f2a3b4c5d6e8`, all additive.
- New build arguments for `web` (step 2).
- `docker-compose.prod.yml` is new: use it from this deploy on.
- Step 11 runs once, for this release only.
