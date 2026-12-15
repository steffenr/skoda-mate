#!/usr/bin/env bash
# Before a release: did every user-visible change since the last tag reach the docs and the site?
#
#   scripts/check_docs_coverage.sh [BASE_REF]    (default: the latest tag)
#
# Fails (exit 1) when
#   - there are feat/fix commits but README.md and docs/ did not change at all, or
#   - some but not all of site/i18n/*.json changed (a card must exist in every language).
# Warns (exit 0) when feat commits exist but site/ did not change; a feature may not belong on the
# landing page, but someone should have decided that.
# It is a heuristic: it cannot tell that the *right* sentence was written. The docs-site-updater
# agent (.claude/agents/) does that part; AGENTS.md lists what belongs where.
set -euo pipefail

base="${1:-$(git describe --tags --abbrev=0)}"
range="$base..HEAD"

subjects="$(git log --no-merges --format='%s' "$range" | grep -E '^(feat|fix)(\(|!|:)' || true)"
changed="$(git diff --name-only "$range")"

if [ -z "$subjects" ]; then
  echo "No feat/fix commits since $base: nothing to check."
  exit 0
fi

echo "feat/fix commits since $base:"
echo "$subjects" | sed 's/^/  /'
echo

status=0

if ! echo "$changed" | grep -qE '^(README\.md|docs/)'; then
  echo "FAIL: README.md and docs/ are unchanged since $base."
  status=1
fi

if echo "$subjects" | grep -qE '^feat' && ! echo "$changed" | grep -q '^site/'; then
  echo "WARN: feat commits, but site/ is unchanged. Decide whether the landing page should mention them."
fi

total="$(ls site/i18n/*.json | wc -l | tr -d ' ')"
touched="$(echo "$changed" | grep -cE '^site/i18n/[a-z]{2}\.json$' || true)"
if [ "$touched" -ne 0 ] && [ "$touched" -ne "$total" ]; then
  echo "FAIL: $touched of $total site/i18n files changed; every language needs the same keys."
  status=1
fi

[ "$status" -eq 0 ] && echo "OK: docs and site changed alongside the code."
exit "$status"
