#!/usr/bin/env bash
# Before a release: did every user-visible change since the last tag reach the docs and the site?
#
#   scripts/check_docs_coverage.sh [BASE_REF]    (default: the latest tag)
#
# Fails (exit 1) when
#   - there are feat/fix commits but README.md, docs/ and docs-site/ did not change at all.
# Warns (exit 0) when feat commits exist but docs-site/ did not change. The README holds only a pitch and a quick start, so a
# feature's explanation belongs in docs-site/.
# It is a heuristic: it cannot tell that the *right* sentence was written. The docs-site-updater
# agent (.claude/agents/) does that part; docs/knowledge/contributing.md lists what belongs where.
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

if ! echo "$changed" | grep -qE '^(README\.md|docs/|docs-site/)'; then
  echo "FAIL: README.md, docs/ and docs-site/ are unchanged since $base."
  status=1
fi

if echo "$subjects" | grep -qE '^feat' && ! echo "$changed" | grep -q '^docs-site/'; then
  echo "WARN: feat commits, but docs-site/ is unchanged. The user guide explains features; the README does not."
fi

[ "$status" -eq 0 ] && echo "OK: docs changed alongside the code."
exit "$status"
