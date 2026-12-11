#!/usr/bin/env bash
# Gives a released version its fixed tag (relay-v1.0.1, extension-v1.2) on
# the commit being built, unless that version is already tagged: a version
# keeps the tag of the commit it was first released from. Used by
# .github/workflows/build.yml; these tags don't start a build.
#
#   packaging/tag_version.sh <tag>
set -euo pipefail

tag=$1
if git ls-remote --exit-code --tags origin "refs/tags/$tag" >/dev/null; then
    echo "$tag already exists; left where it is."
else
    git push origin "${GITHUB_SHA:-HEAD}:refs/tags/$tag"
    echo "Tagged $tag."
fi
