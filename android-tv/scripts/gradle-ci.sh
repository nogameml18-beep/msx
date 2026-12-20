#!/usr/bin/env bash
# Run from the Android Gradle project directory. Do not trace this script:
# release builds inherit signing credentials.
set -euo pipefail
umask 077
log=$(mktemp "${RUNNER_TEMP:-${TMPDIR:-/tmp}}/whovision-gradle.XXXXXX")
trap 'rm -f -- "$log"' EXIT

central_host='repo\.maven\.apache\.org'
if [[ "${WV_CI_USE_GOOGLE_CENTRAL_MIRROR:-}" == true ]]; then
    central_host='maven-central\.storage-download\.googleapis\.com'
fi

for attempt in 1 2 3; do
    if ./gradlew --no-daemon --console=plain "$@" 2>&1 | tee "$log"; then
        exit 0
    else
        status=${PIPESTATUS[0]}
    fi
    # If streaming the log failed, fail the build too.
    if (( status == 0 )); then exit 1; fi
    # The Gradle HTTP error does not expose Retry-After. Wait a bounded,
    # jittered 15–20s / 30–35s, and never switch dependency repositories.
    if (( attempt == 3 )) || ! grep -Eq "Could not (GET|HEAD) 'https://${central_host}/maven2/[^']+'. Received status code 429 from server:" "$log"; then
        exit "$status"
    fi
    delay=$((attempt * 15 + RANDOM % 6))
    echo "Maven Central returned HTTP 429; retrying Gradle in ${delay}s (attempt $((attempt + 1))/3)." >&2
    sleep "$delay"
done
