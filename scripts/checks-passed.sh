#!/usr/bin/env bash
# Prints the current commit when it is pushed and every check on it passed; stops otherwise.
set -euo pipefail
cd "$(dirname "$0")/.."
stop() { echo "Stopped: $1" >&2; exit 1; }
[ -z "$(git status --porcelain)" ] || stop "there are uncommitted changes"
git fetch -q origin
sha=$(git rev-parse HEAD)
[ "$sha" = "$(git rev-parse origin/main)" ] || stop "main isn't pushed to origin"
repo=$(git remote get-url origin | sed -E 's#.*github.com[:/]##; s#\.git$##')
runs=$(gh run list --repo "$repo" --commit "$sha" --json workflowName,status,conclusion \
  -q '.[] | select(.workflowName != "Deploy") | .status + " " + .conclusion')
[ -n "$runs" ] || stop "no checks ran on this commit"
if grep -qvx "completed success" <<< "$runs"; then stop "a check failed or is still running"; fi
# The evaluation skips commits that don't touch the scoring, so its newest result still counts
last=$(gh run list --repo "$repo" --workflow Evaluation --branch main -L 1 --json conclusion -q '.[0].conclusion')
[ "$last" = "success" ] || stop "the newest evaluation didn't pass"
echo "$sha"
