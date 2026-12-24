#!/usr/bin/env bash
# Proves on the live server that broken versions don't stay live. Runs there, as root, through
# Session Manager. Give it the deploy.sh to test. The site restarts twice; nothing is lost.
set -uo pipefail
script=${1:?path of the deploy.sh to test}
cd /opt/plumbline || exit 1
good=$(readlink -f current)
for name in IMAGE BUCKET QUEUE_URL DOMAIN; do
  export "$name=$(sed -n "s/^$name=//p" "$good/.env")"
done
export AWS_REGION=us-east-2
image=$IMAGE
work=$(mktemp -d)
failed=0

state() {
  docker inspect -f '{{.Config.Image}} {{.State.Status}}' plumbline-api-1 plumbline-worker-1 | sort -u
  basename "$(readlink -f current)"
}
before=$(state)

try() { # name, file to break, expected message
  printf 'FROM %s\nUSER root\nRUN find /app/.venv -path "*plumbline/%s" -exec sh -c "echo raise SystemExit\\(1\\) > {}" \\;\nUSER plumbline\n' \
    "$image" "$2" > "$work/Dockerfile"
  docker build -q -t "broken:$1" "$work" > /dev/null || { failed=1; return; }
  mkdir -p "releases/$1"
  cp "$good"/{compose.yaml,Caddyfile,backup.sh} "releases/$1/"
  cp "$script" "releases/$1/deploy.sh"
  echo "== broken $1"
  if out=$(IMAGE="broken:$1" bash "releases/$1/deploy.sh" 2>&1); then failed=1; fi
  grep '!!' <<< "$out"
  grep -q "$3" <<< "$out" || failed=1
  [ "$(state)" = "$before" ] || { echo "The live version changed"; failed=1; }
  rm -rf "releases/$1"
  docker rmi -f "broken:$1" > /dev/null
}

try api web/app.py "the live one was not touched"
try worker worker.py "The previous version is live again"
rm -rf "$work"
state
[ "$failed" = 0 ] && echo "Rollback works" || { echo "ROLLBACK TEST FAILED"; exit 1; }
