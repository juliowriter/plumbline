#!/usr/bin/env bash
# Deploys the release this file belongs to: back up, smoke-test, switch, check, roll back.
# Runs on the server through the `plumbline-deploy` document, which sets the variables below.
set -euo pipefail
: "${IMAGE:?}" "${BUCKET:?}" "${QUEUE_URL:?}" "${DOMAIN:?}" "${AWS_REGION:?}"
root=/opt/plumbline
release=$(cd "$(dirname "$0")" && pwd)
exec 9> "$root/lock"
flock -n 9 || { echo "Another deploy is running" >&2; exit 1; }
previous=$(readlink -f "$root/current" 2> /dev/null || true)
[ "$previous" = "$release" ] && previous=""

echo "==> Settings"
umask 077
printf 'BUCKET=%s\nAWS_REGION=%s\nexport AWS_REGION\n' "$BUCKET" "$AWS_REGION" > "$release/settings"
{
  printf 'IMAGE=%s\nBUCKET=%s\nQUEUE_URL=%s\nDOMAIN=%s\n' "$IMAGE" "$BUCKET" "$QUEUE_URL" "$DOMAIN"
  aws secretsmanager get-secret-value --secret-id plumbline --query SecretString --output text |
    python3 -c 'import json, sys; [print(f"{k}={v}") for k, v in json.load(sys.stdin).items()]'
} > "$release/.env"
# Compose prefers exported variables to .env, so going back would start the new image again
export -n IMAGE BUCKET QUEUE_URL DOMAIN
cd "$release"

healthy() { docker compose exec -T api python -c \
  "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/healthz', timeout=3)" 2> /dev/null; }
sql() { docker compose exec -T db psql -U plumbline -qtA -c "$1"; }

echo "==> Database"
docker compose up -d --wait db
if [ "$(sql "SELECT to_regclass('public.runs') IS NOT NULL")" = "t" ]; then
  if [ -n "$previous" ]; then bash "$previous/backup.sh"; fi
else
  last=$(aws s3api list-objects-v2 --bucket "$BUCKET" --prefix backups/ \
    --query 'sort_by(Contents || `[]`, &LastModified)[-1].Key' --output text)
  if [ "$last" != "None" ]; then
    echo "==> Restoring $last"
    aws s3 cp --only-show-errors "s3://$BUCKET/$last" - |
      docker compose exec -T db pg_restore -U plumbline -d plumbline --no-owner --exit-on-error
  fi
fi

echo "==> Smoke test, with the live version still running"
smoke() {
  docker compose run -d --rm --no-deps --name plumbline-smoke api > /dev/null
  for _ in $(seq 30); do
    sleep 1
    if docker exec plumbline-smoke python -c \
      "import urllib.request as u; b='http://127.0.0.1:8000'; u.urlopen(b+'/healthz'); assert b'Plumbline' in u.urlopen(b+'/').read()" \
      2> /dev/null; then return 0; fi
  done
  return 1
}
docker rm -f plumbline-smoke > /dev/null 2>&1 || true
if ! smoke; then
  docker rm -f plumbline-smoke > /dev/null 2>&1 || true
  echo "!! The new version failed its smoke test; the live one was not touched" >&2
  exit 1
fi
docker rm -f plumbline-smoke > /dev/null

switch() {
  cd "$1"
  docker compose up -d --remove-orphans --wait --wait-timeout 300 || return 1
  sleep 8 # long enough for a worker that can't start to fail
  healthy || return 1
  local worker
  worker=$(docker compose ps -q worker)
  [ "$(docker inspect -f '{{.State.Status}} {{.RestartCount}}' "$worker")" = "running 0" ]
}

echo "==> Switching"
if switch "$release"; then
  ln -sfn "$release" "$root/current"
  echo "==> Deploy OK"
  # Keep this release and the one before it
  find "$root/releases" -mindepth 1 -maxdepth 1 -type d ! -path "$release" \
    ! -path "${previous:-$release}" -exec rm -rf {} +
  docker image prune -af --filter "until=168h" > /dev/null
  exit 0
fi

if [ -z "$previous" ]; then
  echo "!! The first deploy is not healthy and there is nothing to go back to" >&2
  exit 1
fi
echo "!! The new version is not healthy; rolling back" >&2
if switch "$previous"; then echo "!! The previous version is live again" >&2
else echo "!! Rolling back failed too; the site needs attention" >&2; fi
exit 1
