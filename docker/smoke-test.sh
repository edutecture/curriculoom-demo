#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
PORT="${SMOKE_PORT:-8000}"
BASE="http://127.0.0.1:${PORT}"
read -r -a COMPOSE_CMD <<<"${COMPOSE:-docker compose}"
CHECKS="R04 R05 R06 R07 R12"

say() { printf '%s\n' "smoke: $*"; }
die() { printf '%s\n' "smoke: FAIL: $*" >&2; exit 1; }

leftover="$(find data -mindepth 1 ! -name .gitignore -print -quit 2>/dev/null || true)"
[ -z "$leftover" ] || die "data/ is not empty ($leftover). Use a fresh checkout."

WORK="$(mktemp -d)"
port_file="$WORK/port.yml"
noseed_file="$WORK/no-seed.yml"
if [ "$PORT" = 8000 ]; then
  printf 'services: {}\n' >"$port_file"
else
  printf 'services:\n  curriculoom:\n    ports: !override ["127.0.0.1:%s:8000"]\n' "$PORT" >"$port_file"
fi
printf 'services:\n  curriculoom:\n    environment:\n      CURRICULOOM_DEMO_SEED: "0"\n' >"$noseed_file"

compose() { "${COMPOSE_CMD[@]}" -f docker-compose.yml -f "$port_file" "$@"; }

cleanup() {
  status=$?
  if [ "$status" -ne 0 ]; then
    compose ps --all || true
    compose logs --no-color || true
  fi
  compose down --volumes --remove-orphans >/dev/null 2>&1 || true
  rm -f "$port_file" "$noseed_file"
  rmdir "$WORK" 2>/dev/null || true
  exit "$status"
}
trap cleanup EXIT

wait_healthy() {
  for attempt in $(seq 1 60); do
    if curl -fsS "$BASE/healthz" >/dev/null 2>&1; then
      say "healthy after $attempt attempt(s)"
      return 0
    fi
    sleep 2
  done
  die "the app did not answer $BASE/healthz within 120 s"
}

snapshot_ids() {
  curl -fsS "$BASE/dumps" \
    | grep -oE '/dumps/[0-9]{8}T[0-9]{6}Z__[a-z]+-[0-9]+[A-Za-z0-9_-]*' \
    | sed 's|^/dumps/||' | sort -u || true
}

say "building the image"
compose build

say "starting without demo seeding"
compose -f "$noseed_file" up --detach
wait_healthy
[ -z "$(snapshot_ids)" ] || die "the archive is not empty before the first snapshot"

curl -fsS -o /dev/null "$BASE/snapshot/new"
location="$(curl -sS -o /dev/null -w '%{redirect_url}' \
  --data 'programme_id=1000&academic_year=2025-2026&label=final' "$BASE/snapshot/create")"
case "$location" in
  */jobs/*) say "job page: $location" ;;
  *) die "POST /snapshot/create did not start a job (redirected to '$location')" ;;
esac

dump=""
for _ in $(seq 1 60); do
  page="$(curl -fsS "$location")"
  case "$page" in
    *'chip fail'*)
      die "the snapshot job failed: $(printf '%s' "$page" | grep -o 'FAILED:[^<]*' | head -n 1)" ;;
    *'chip pass">done'*)
      dump="$(printf '%s' "$page" \
        | grep -oE '/dumps/[0-9]{8}T[0-9]{6}Z__[a-z]+-1000[A-Za-z0-9_-]*' \
        | head -n 1 | sed 's|^/dumps/||' || true)"
      break ;;
  esac
  sleep 1
done
[ -n "$dump" ] || die "the job did not finish with a snapshot"
say "snapshot: $dump"

[ "$(snapshot_ids)" = "$dump" ] || die "the Dumps page does not list exactly $dump"
for f in manifest.json model.json validation.json; do
  [ -s "data/dumps/$dump/$f" ] || die "data/dumps/$dump/$f is missing on the host"
done
curl -fsS -o /dev/null "$BASE/dumps/$dump"
page="$(curl -fsS "$BASE/dumps/$dump/validation")"
for check in $CHECKS; do
  case "$page" in *"$check"*) ;; *) die "the validation page does not show $check" ;; esac
done

say "restarting the README way (demo seeding on)"
compose down
compose up --detach
wait_healthy
ids="$(snapshot_ids)"
count="$(printf '%s\n' "$ids" | grep -c . || true)"
[ "$count" = 4 ] || die "expected 4 snapshots after seeding (2 programmes x 2 years), found $count"
case "$ids" in *programme-1000*) ;; *) die "programme 1000 was not seeded" ;; esac
case "$ids" in *programme-2000*) ;; *) die "programme 2000 was not seeded" ;; esac
case "$ids" in *"$dump"*) ;; *) die "the first snapshot disappeared" ;; esac
[ "$(find data/dumps -mindepth 1 -maxdepth 1 -type d | wc -l)" = 4 ] \
  || die "data/dumps on the host does not hold 4 snapshots"

say "PASS"
