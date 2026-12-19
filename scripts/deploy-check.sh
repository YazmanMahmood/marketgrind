#!/usr/bin/env bash
# Post-deploy checklist for production, through docker compose.
#
#   scripts/deploy-check.sh 2026-12-19T10:00:00+00:00
#
# The argument is when the deploy finished, in UTC. Run it from the repo
# root on the production host. Prints one line per check:
#
#   PASS  the check holds
#   FAIL  it does not; look before going further
#   WAIT  not yet, and not late (a priced article needs a source to publish
#         one; that check fails only two hours after the deploy)
#
# Exit code: 1 if anything failed, 3 if something is waiting, else 0.
# Read-only: nothing here changes production.
#
# COMPOSE overrides the compose command, e.g. for a host without the
# production override: COMPOSE="docker compose" scripts/deploy-check.sh ...

set -u

since="${1:-}"
if [ -z "$since" ]; then
  echo "usage: scripts/deploy-check.sh <deploy finished at, ISO 8601 UTC>" >&2
  exit 2
fi

COMPOSE="${COMPOSE:-docker compose -f docker-compose.yml -f docker-compose.prod.yml}"
failed=0
waiting=0

line() {  # status name detail
  printf '%-4s  %-38s %s\n' "$1" "$2" "$3"
  case "$1" in
    FAIL) failed=1 ;;
    WAIT) waiting=1 ;;
  esac
}

# 1. The API answers its health check, from inside the container (the slim
#    image has no curl, so Python makes the request).
if health=$($COMPOSE exec -T app python -c "import json,urllib.request; print(json.load(urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=10)).get('status'))" 2>&1); then
  if [ "$health" = "healthy" ]; then line PASS "API health" "status healthy"; else line FAIL "API health" "status ${health}"; fi
else
  line FAIL "API health" "no answer: $(echo "$health" | tail -1)"
fi

# 2. The frontend serves pages, Prices among them.
if $COMPOSE exec -T web wget -q -O /dev/null http://127.0.0.1:3000/costs/prices >/dev/null 2>&1; then
  line PASS "web serves the Prices page" "200 from /costs/prices"
else
  line FAIL "web serves the Prices page" "no 200 from /costs/prices"
fi

# 3. The worker's heartbeat file is under three minutes old.
if age=$($COMPOSE exec -T worker python -c "import os,time; p='/tmp/marketgrind-worker-heartbeat'; print(int(time.time()-os.path.getmtime(p)) if os.path.exists(p) else -1)" 2>&1); then
  if [ "$age" -ge 0 ] 2>/dev/null && [ "$age" -lt 180 ]; then
    line PASS "worker heartbeat is fresh" "${age}s old"
  elif [ "$age" = "-1" ]; then
    line FAIL "worker heartbeat is fresh" "no heartbeat file yet"
  else
    line FAIL "worker heartbeat is fresh" "${age}s old (stale over 180s)"
  fi
else
  line FAIL "worker heartbeat is fresh" "worker not running: $(echo "$age" | tail -1)"
fi

# 4-7. The checks that read the database, inside the app container:
#      the Prices API, a new priced article analysed, no new open
#      incidents, and nothing left to requeue.
out=$($COMPOSE exec -T app python -m app.deploy_check --since "$since" 2>&1)
code=$?
echo "$out" | grep -E '^(PASS|FAIL|WAIT) ' || line FAIL "database checks" "$(echo "$out" | tail -1)"
case $code in
  0) ;;
  3) waiting=1 ;;
  *) failed=1 ;;
esac

if [ $failed -ne 0 ]; then exit 1; fi
if [ $waiting -ne 0 ]; then exit 3; fi
exit 0
