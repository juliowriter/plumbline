#!/usr/bin/env bash
# Copies main from the private repository to the public one, only after every check passed.
# Needs GH_TOKEN and the remotes `origin` (private) and `public`.
set -euo pipefail
cd "$(dirname "$0")/.."
stop() { echo "Not published: $1" >&2; exit 1; }

[ -z "$(git status --porcelain)" ] || stop "there are uncommitted changes"
git fetch -q origin
sha=$(git rev-parse HEAD)
[ "$sha" = "$(git rev-parse origin/main)" ] || stop "main isn't pushed to origin"

repo=$(git remote get-url origin | sed -E 's#.*github.com[:/]##; s#\.git$##')
runs=$(gh run list --repo "$repo" --commit "$sha" --json status,conclusion -q '.[] | .status + " " + .conclusion')
[ -n "$runs" ] || stop "no checks ran on this commit"
if grep -qvx "completed success" <<<"$runs"; then stop "a check failed or is still running"; fi
# The evaluation skips commits that don't touch the scoring, so its newest result still counts
last=$(gh run list --repo "$repo" --workflow Evaluation --branch main -L 1 --json conclusion -q '.[0].conclusion')
[ "$last" = "success" ] || stop "the newest evaluation didn't pass"

if git log --format='%ae%n%ce' | grep -qv 'noreply'; then stop "a commit shows a private email address"; fi
# The private list exists only on the owner's machine; without it nothing can be compared
[ -f evals/local/golden.json ] || stop "evals/local/golden.json is missing"
names=$(sed -nE 's#.*"repo": "[^/]+/([^"]+)".*#\1#p' evals/local/golden.json)
history=$(mktemp); trap 'rm -f "$history"' EXIT
git log -p --format='%B' > "$history"
if grep -qFf <(printf '%s\n' "$names") "$history"; then stop "the name of a private repository is in the history"; fi

git push public "$sha:refs/heads/main"
echo "Published $sha"
