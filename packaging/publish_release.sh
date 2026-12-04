#!/usr/bin/env bash
set -eu
repo=uoY-leeqA/Instant-transimision
version=${1:?version required, for example 1.3.0}
artifacts=${2:?absolute artifact directory required}
name="Instant-Transmission-${version}"
files=(
  "$artifacts/$name-Source.zip"
  "$artifacts/$name-macOS-Apple-Silicon.dmg"
  "$artifacts/$name-macOS-Intel.dmg"
  "$artifacts/$name-Windows.exe"
)
for file in "${files[@]}"; do
  test -s "$file"
done
test -z "$(git status --porcelain)"
tag="v$version"
branch=$(git branch --show-current)
test -n "$branch"
git -c credential.helper= -c 'credential.helper=!gh auth git-credential' push origin "HEAD:$branch"
commit=$(git rev-parse HEAD)
gh release create "$tag" "${files[@]}" --repo "$repo" --target "$commit" --draft --title "Instant Transmission $version" --generate-notes
gh release edit "$tag" --repo "$repo" --draft=false --latest
