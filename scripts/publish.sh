#!/usr/bin/env bash
# Copies main from the private repository to the public one, only after every check passed.
# Needs GH_TOKEN and the remotes `origin` (private) and `public`.
set -euo pipefail
cd "$(dirname "$0")/.."
stop() { echo "Not published: $1" >&2; exit 1; }

sha=$(scripts/checks-passed.sh)

if git log --format='%ae%n%ce' | grep -qv 'noreply'; then stop "a commit shows a private email address"; fi
# The private list exists only on the owner's machine; without it nothing can be compared
[ -f evals/local/golden.json ] || stop "evals/local/golden.json is missing"
names=$(sed -nE 's#.*"repo": "[^/]+/([^"]+)".*#\1#p' evals/local/golden.json)
history=$(mktemp); trap 'rm -f "$history"' EXIT
git log -p --format='%B' > "$history"
if grep -qFf <(printf '%s\n' "$names") "$history"; then stop "the name of a private repository is in the history"; fi

git push public "$sha:refs/heads/main"
echo "Published $sha"
