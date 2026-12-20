#!/usr/bin/env bash
# Run in android-tv/android. Never turn on shell tracing: env contains passwords.
set -euo pipefail
names=(ANDROID_KEYSTORE_BASE64 ANDROID_KEYSTORE_PASSWORD ANDROID_KEY_ALIAS ANDROID_KEY_PASSWORD)
present=0
for name in "${names[@]}"; do
    if [[ -n "${!name:-}" ]]; then present=$((present + 1)); fi
done
if (( present == 0 )); then
    echo 'Stable signing not configured; only the test APK will be uploaded.'
    exit 0
fi
if (( present != ${#names[@]} )); then
    echo 'Stable signing must have all four Android signing secrets.' >&2
    exit 1
fi

umask 077
signing_dir=$(mktemp -d "${RUNNER_TEMP:-${TMPDIR:-/tmp}}/whovision-signing.XXXXXX")
trap 'rm -rf -- "$signing_dir"' EXIT
export ANDROID_KEYSTORE_PATH="$signing_dir/app.keystore"
printf '%s' "$ANDROID_KEYSTORE_BASE64" | base64 --decode > "$ANDROID_KEYSTORE_PATH"
unset ANDROID_KEYSTORE_BASE64
bash "$(dirname -- "${BASH_SOURCE[0]}")/gradle-ci.sh" :app:assembleRelease
if [[ -n "${WV_SIGNER_SHA_OUT:-}" ]]; then
    # Verify output against the configured alias without printing keystore details.
    keytool -exportcert -keystore "$ANDROID_KEYSTORE_PATH" -alias "$ANDROID_KEY_ALIAS"         -storepass:env ANDROID_KEYSTORE_PASSWORD -file "$signing_dir/cert.der" >/dev/null 2>&1
    sha256sum "$signing_dir/cert.der" | cut -d' ' -f1 > "$WV_SIGNER_SHA_OUT"
fi
