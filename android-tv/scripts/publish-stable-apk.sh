#!/usr/bin/env bash
# Entrypoint of the protected publish job. Never run with PR artifacts.
set -euo pipefail
[[ "$GITHUB_REF" == 'refs/heads/android-tv-apk-v1' ]]
[[ "$GITHUB_EVENT_NAME" == 'push' || "$GITHUB_EVENT_NAME" == 'workflow_dispatch' ]]
[[ "$GITHUB_SERVER_URL" == 'https://github.com' ]]
[[ "$GITHUB_REPOSITORY" =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]]
[[ "$GITHUB_SHA" =~ ^[0-9a-f]{40}$ ]]
cd "${1:?missing signed artifact directory}"
mapfile -t version < ota-version.txt
[[ ${#version[@]} == 2 && "${version[0]}" =~ ^[1-9][0-9]{0,8}$ && "${version[1]}" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]
code=${version[0]}
name=${version[1]}
tag="android-v${name}-b${code}"
asset='WhoVision-AndroidTV-stable.apk'
notes='Melhorias na atualização do aplicativo WhoVision Android.'
[[ -s WhoVision-AndroidTV.apk && -s apk-signing.txt ]]
[[ "$(cat apk-signing.txt)" =~ ^Signer\ certificate\ SHA-256:\ [0-9a-f]{64}$ ]]
grep -F "package: name='online.whovision.tv' versionCode='$code' versionName='$name'" apk-badging.txt >/dev/null
sha256sum --check --status WhoVision-AndroidTV.apk.sha256
cp -- WhoVision-AndroidTV.apk "$asset"
apk_sha=$(sha256sum "$asset" | cut -d' ' -f1)
repo="$GITHUB_REPOSITORY"
tag_path="repos/$repo/git/ref/tags/$tag"

# The published version/tag can be reused only for the same artifact and commit.
# Never replace APK bytes or publish a new manifest under an existing tag.
if gh release view "$tag" --repo "$repo" --json isDraft,assets > existing-release.json 2>/dev/null; then
    [[ "$(gh api "$tag_path" --jq '.object.sha')" == "$GITHUB_SHA" ]]
    jq -e --arg asset "$asset" '
        .isDraft == false and (.assets | map(.name) | sort) == ([$asset, "latest-android.json"] | sort)
    ' existing-release.json >/dev/null
    mkdir previous
    gh release download "$tag" --repo "$repo" --dir previous --pattern "$asset" --pattern latest-android.json
    cmp -s "$asset" "previous/$asset"
    jq -e --argjson code "$code" --arg name "$name" --arg sha "$apk_sha" '
        .versionCode == $code and .versionName == $name and .sha256 == $sha
    ' previous/latest-android.json >/dev/null
    echo "Release $tag already published with identical contents."
    exit 0
fi

# Do not promote older builds to latest if an older branch workflow reruns.
versions=$(gh release list --repo "$repo" --exclude-drafts --exclude-pre-releases --limit 100 --json tagName)
highest=$(jq -r '[.[].tagName | capture("^android-v[0-9.]+-b(?<code>[0-9]+)$").code | tonumber] | max // 0' <<< "$versions")
if (( code <= highest )); then
    echo 'Increase Android versionCode before publishing a new release.' >&2
    exit 1
fi

if ! tag_sha=$(gh api "$tag_path" --jq '.object.sha' 2>/dev/null); then
    tag_sha=$(gh api --method POST "repos/$repo/git/refs" -f ref="refs/tags/$tag" -f sha="$GITHUB_SHA" --jq '.object.sha')
fi
[[ "$tag_sha" == "$GITHUB_SHA" ]]
url="$GITHUB_SERVER_URL/$repo/releases/download/$tag/$asset"
jq -n --argjson versionCode "$code" --arg versionName "$name" --arg apkUrl "$url" \
    --arg sha256 "$apk_sha" --arg publishedAt "$(date -u +'%Y-%m-%dT%H:%M:%SZ')" --arg notes "$notes" \
    '$ARGS.named' > latest-android.json

# A draft keeps the latest URL pinned to the old complete release if upload fails.
gh release create "$tag" --repo "$repo" --verify-tag --draft --title "WhoVision Android $name ($code)" --notes "$notes" \
    "$asset" latest-android.json
gh release view "$tag" --repo "$repo" --json isDraft,assets |
    jq -e --arg asset "$asset" '
        .isDraft == true
        and (.assets | map(.name) | sort) == ([$asset, "latest-android.json"] | sort)
        and all(.assets[]; .size > 0)
    ' >/dev/null
gh release edit "$tag" --repo "$repo" --draft=false --latest
