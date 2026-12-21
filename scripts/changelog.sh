#!/usr/bin/env bash
# Writes CHANGELOG.md from the git history: one section per release tag (newest first) plus "Unreleased".
#
#   scripts/changelog.sh > CHANGELOG.md
#
# Sorting by commit subject (docs/knowledge/contributing.md, "Commits"):
#   feat                      -> Added
#   fix                       -> Fixed
#   refactor, perf            -> Changed
#   docs, test, i18n, chore, style, build, ci, release commits -> left out (they accompany a feat/fix)
# Older subjects without a type (before the convention) are sorted by their first word: "Add ..."/"Support ..." are
# Added, site/docs/readme housekeeping is left out, everything else is Changed.
# The file is generated: do not edit it by hand, write better commit subjects instead and run this again.
set -euo pipefail

repo="https://github.com/steffenr/skoda-mate"
tag_re='^v?[0-9]+\.[0-9]+\.[0-9]+$'

tags="$(git tag --sort=creatordate | grep -E "$tag_re" || true)"

# classify SUBJECT -> prints "Section<TAB>text", or nothing when the commit is left out.
classify() {
  local s="$1" type scope text
  if printf '%s' "$s" | grep -Eq '^(feat|fix|docs|test|i18n|chore|refactor|perf|style|build|ci)(\([^)]*\))?!?: '; then
    type="${s%%[(:!]*}"
    text="${s#*: }"
    scope=""
    case "$s" in *"("*")"*) scope="${s#*(}"; scope="${scope%%)*}" ;; esac
    [ -n "$scope" ] && text="**$scope:** $text"
    case "$type" in
      feat) printf 'Added\t%s\n' "$text" ;;
      fix) printf 'Fixed\t%s\n' "$text" ;;
      refactor|perf) printf 'Changed\t%s\n' "$text" ;;
    esac
    return
  fi
  case "$s" in
    Add\ GitHub*|Add\ the\ features*|Add\ Buy*|Site:*|Docs:*|[Uu]pdate\ *|Re-shoot*|Merge*) return ;;
    Add\ *|Support\ *) printf 'Added\t%s\n' "$s" ;;
    *) printf 'Changed\t%s\n' "$s" ;;
  esac
}

# section TITLE RANGE
section() {
  local title="$1" range="$2" added="" fixed="" changed="" line kind text
  while IFS= read -r subject; do
    [ -z "$subject" ] && continue
    line="$(classify "$subject")"
    [ -z "$line" ] && continue
    kind="${line%%$'\t'*}"; text="${line#*$'\t'}"
    case "$kind" in
      Added) added="$added- $text"$'\n' ;;
      Fixed) fixed="$fixed- $text"$'\n' ;;
      Changed) changed="$changed- $text"$'\n' ;;
    esac
  done < <(git log --no-merges --format='%s' $range)
  printf '## %s\n\n' "$title"
  if [ -z "$added$fixed$changed" ]; then
    printf 'Maintenance and documentation only.\n\n'
    return
  fi
  [ -n "$added" ] && printf '### Added\n\n%s\n' "$added"
  [ -n "$changed" ] && printf '### Changed\n\n%s\n' "$changed"
  [ -n "$fixed" ] && printf '### Fixed\n\n%s\n' "$fixed"
  return 0
}

printf '# Changelog\n\n'
printf 'Generated from the commit history by `scripts/changelog.sh`; see [AGENTS.md](AGENTS.md). Dependency bumps,\n'
printf 'documentation, tests and translations that accompany a change are not listed.\n\n'

last="$(printf '%s\n' "$tags" | tail -n 1)"
if [ -n "$last" ] && [ -n "$(git log --no-merges --format=%s "$last..HEAD" | grep -E '^(feat|fix|refactor|perf)' || true)" ]; then
  section "[Unreleased]" "$last..HEAD"
fi

prev=""
sorted=""
for t in $tags; do sorted="$t $sorted"; done   # newest first
set -- $sorted
while [ $# -gt 0 ]; do
  tag="$1"; shift
  prev="${1:-}"
  date="$(git log -1 --format=%cs "$tag")"
  if [ -n "$prev" ]; then range="$prev..$tag"; else range="$tag"; fi
  section "[${tag#v}] - $date" "$range"
done

# Link references.
set -- $sorted
[ -n "$last" ] && [ -n "$(git log --no-merges --format=%s "$last..HEAD" | grep -E '^(feat|fix|refactor|perf)' || true)" ] \
  && printf '[Unreleased]: %s/compare/%s...HEAD\n' "$repo" "$last"
while [ $# -gt 0 ]; do
  tag="$1"; shift
  if [ $# -gt 0 ]; then printf '[%s]: %s/compare/%s...%s\n' "${tag#v}" "$repo" "$1" "$tag"
  else printf '[%s]: %s/releases/tag/%s\n' "${tag#v}" "$repo" "$tag"; fi
done
