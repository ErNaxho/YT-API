#!/usr/bin/env bash
# Prints the commits since the previous release of one part of the project,
# as a Markdown list for the release notes. Used by .github/workflows/build.yml.
#
#   packaging/release_changes.sh <release tag> <path>...
#
# The release tags (relay, extension) move with every release, so git can't
# tell where the previous one was. Instead each release's notes end with
# "Built from commit <sha>", and the list starts there. Only commits touching
# the given paths are listed. Needs the gh CLI and full git history.
set -euo pipefail

tag=$1
shift

prev=$(gh release view "$tag" --json body -q .body 2>/dev/null \
       | grep -oE 'Built from commit [0-9a-f]{40}' | awk '{print $4}' || true)

if [ -n "$prev" ] && git cat-file -e "$prev^{commit}" 2>/dev/null; then
    log=$(git log --format='- %s' "$prev..HEAD" -- "$@")
    echo "${log:-- No changes to this part since the previous release.}"
else
    echo "- First release under the \"$tag\" tag."
fi
