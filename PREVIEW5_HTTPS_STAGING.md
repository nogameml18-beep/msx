# Private release staging

This operator route is optional and disabled by default. Only a Railway operator may authorize a specific verified APK by setting its metadata and a fresh release-specific random token hash. No device session, MAC, password or reseller credit authorizes this route. It cannot alter the current OTA offer.

Verify the signed APK locally with the Android SDK (apksigner verify --verbose --print-certs and aapt dump badging), checking the package online.whovision.tv.nativepreview5, desired version and permanent certificate pinned from the previously signed installation. Record its exact SHA-256 and size; never infer trust from the candidate itself.

1. Generate a fresh token using at least 32 random bytes, e.g. secrets.token_urlsafe(32), and separately compute its SHA-256. Hold the token only in an approved private release runner, never in logs, URLs, repository files or messages.
2. With authorization, configure the Railway environment as follows. Use the existing permanent WV_PREVIEW5_OTA_SIGNER_SHA256 (from established signing enrollment), and the existing WV_PREVIEW5_OTA_ROOT if set (default /data/private-preview5). The directory must be private, mode 0700, with enough free space. The staging receiver can create the final directory under the mounted volume.

| Staging variable | Value |
| --- | --- |
| WV_PREVIEW5_STAGE_ENABLED | 1 |
| WV_PREVIEW5_STAGE_VERSION_CODE | verified next APK code |
| WV_PREVIEW5_STAGE_VERSION_NAME | verified APK name |
| WV_PREVIEW5_STAGE_SHA256 | verified APK hash |
| WV_PREVIEW5_STAGE_SIZE_BYTES | verified byte count (max 256 MiB) |
| WV_PREVIEW5_STAGE_EXPIRES_UNIX | Unix UTC timestamp, future and no more than one hour from now |
| WV_PREVIEW5_STAGE_TOKEN_SHA256 | SHA-256 of the one-release secret |

3. Send a POST to https://tv.whovision.online/api/operator/android/native-preview5/stage with Authorization: Bearer [private token], Content-Type: application/octet-stream and exact Content-Length, and X-WV-Stage-Offset (start 0; increment 16 MiB per request). Each body is exactly 16 MiB except the final shorter body. Send raw APK bytes, no HTTP chunked transfer, no redirects, no query, no multipart. The protected release runner should keep the bearer in process memory, never print the request or shell-trace it. The response has staged/created and received byte count; continue sequentially until staged=true. A repeat with the same secret is read-only verification of the same existing pinned artifact.
4. After receiving staged=true (201 or verified idempotent 200), disable/remove the staging flag and token hash; rotate for every future release. Separately approve updating all current WV_PREVIEW5_OTA version, name, SHA-256 and size settings together while preserving the permanent signer and exact authorized installation allowlist. Set WV_PREVIEW5_OTA_ENABLED=1 only if approved. Staging is not release activation. No previous APK is overwritten; disabling OTA stops offers but cannot downgrade already upgraded devices.
5. Check an allowed code36 installation offers code37 and downloads privately with session proof. An unauthorized device must get no file. Confirm same session, MAC, catalog and no subsequent update after install.

Staging additionally enforces the permanent preview5 certificate fingerprint established at enrollment; an expired or overlong authorization does not accept requests. Expiry and configuration are rechecked before final publication. The route checks hash and size against an independent pin already verified using trusted SDK tooling upstream, and never executes/parses an incoming APK. The installed client independently verifies the signer. No public static asset route is created. Do not expose broad credentials or reuse a token across versions.
