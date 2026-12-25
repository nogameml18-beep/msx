#!/usr/bin/env python3
"""Fail closed before publishing an already signed native preview APK.

No signing, secret access, network, upload, release, or production changes.
Run against the exact debug APK that passed the approved emulator tests.
"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import BadZipFile, ZipFile

PREVIEW_PACKAGE = "online.whovision.tv.nativepreview4"
# Public certificate fingerprint of the persistent native preview signer.
PREVIEW_CERT = "f32c97a0669b896175f49f03c4cd4af51ddf79cb52d2f64ed3ae78ccdccc4acf"
PREVIEW5_PACKAGE = "online.whovision.tv.nativepreview5"
# Public certificate pinned after protected signing-vault storage and encrypted backup.
# Absence or mismatch MUST block distribution. CI debug signing is not release.
PREVIEW5_CERT = "04f1566246490a8a5146c606679f1cb8ea7c688473f1ccab814641ec66d923f0"

def expected_certificate(package):
    certificate = {PREVIEW_PACKAGE: PREVIEW_CERT, PREVIEW5_PACKAGE: PREVIEW5_CERT}.get(package)
    require(certificate is not None and re.fullmatch(r"[0-9a-f]{64}", certificate),
            "Permanent certificate not configured for this preview package")
    return certificate

MAX_APK_BYTES = 100 * 1024 * 1024
ANDROID = "{http://schemas.android.com/apk/res/android}"
SIGNATURE_ENTRY = re.compile(r"META-INF/(?:MANIFEST\.MF|[^/]+\.(?:SF|RSA|DSA|EC)|SIG-[^/]+)", re.I)


class ReleaseError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise ReleaseError(message)


def artifact_sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def check_signature(output, package=PREVIEW_PACKAGE):
    certificate = expected_certificate(package)
    for scheme in ("v1", "v2", "v3"):
        matches = re.findall(r"^Verified using " + scheme + r" scheme \([^\n]*\): (true|false)\s*$", output, re.M)
        require(matches == ["true"], f"Required APK signature scheme failed: {scheme}")
    signers = re.findall(r"^Number of signers: (\d+)\s*$", output, re.M)
    require(signers == ["1"], "Expected exactly one APK signer")
    certs = re.findall(r"^Signer #\d+ certificate SHA-256 digest: ([a-fA-F0-9]{64})\s*$", output, re.M)
    require(len(certs) == 1 and certs[0].lower() == certificate,
            "APK signature differs from the installed native preview certificate")


def check_manifest(xml, expected_code, expected_name, installed_code, package=PREVIEW_PACKAGE):
    root = ET.fromstring(xml)
    require(root.tag == "manifest" and root.get("package") == package,
            "Not the isolated native preview package")
    require(expected_code > installed_code >= 0, "Candidate version must be newer than current OTA")
    require(root.get(ANDROID + "versionCode") == str(expected_code), "Unexpected APK versionCode")
    require(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", expected_name) is not None,
            "Invalid expected preview version")
    require(root.get(ANDROID + "versionName") == f"{expected_name}-native-preview-debug",
            "Unexpected APK versionName")
    sdk = root.find("uses-sdk")
    require(sdk is not None and sdk.get(ANDROID + "minSdkVersion") == "22",
            "Legacy Android TV compatibility requires minSdk 22")


def payload(path):
    result = {}
    with ZipFile(path) as archive:
        names = set()
        for entry in archive.infolist():
            require(entry.filename not in names, "Duplicate ZIP entry")
            names.add(entry.filename)
            if entry.is_dir() or SIGNATURE_ENTRY.fullmatch(entry.filename):
                continue
            digest = hashlib.sha256()
            with archive.open(entry) as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(block)
            result[entry.filename] = digest.hexdigest()
    require("AndroidManifest.xml" in result and "classes.dex" in result, "APK payload incomplete")
    return result


def compare_payload(tested, candidate):
    require(payload(tested) == payload(candidate),
            "Signed APK contents differ from the exact tested build")


def run_tool(*args):
    process = subprocess.run(args, capture_output=True, text=True, timeout=180, check=False)
    require(process.returncode == 0, f"{Path(args[0]).name} verification failed")
    return process.stdout


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--package", choices=[PREVIEW_PACKAGE, PREVIEW5_PACKAGE], default=PREVIEW_PACKAGE)
    p.add_argument("--apk", type=Path, required=True)
    p.add_argument("--tested-apk", type=Path, required=True)
    p.add_argument("--version-code", type=int, required=True)
    p.add_argument("--version-name", required=True)
    p.add_argument("--current-ota-code", type=int, required=True)
    p.add_argument("--apksigner", default="apksigner")
    p.add_argument("--apkanalyzer", default="apkanalyzer")
    args = p.parse_args()
    try:
        certificate = expected_certificate(args.package)
        for apk in (args.apk, args.tested_apk):
            require(apk.is_file() and 1000 < apk.stat().st_size < MAX_APK_BYTES,
                    "Missing APK or APK exceeds preview size limit")
        signed_hash = artifact_sha256(args.apk)
        tested_hash = artifact_sha256(args.tested_apk)
        check_signature(run_tool(args.apksigner, "verify", "--verbose", "--print-certs",
                                 "--min-sdk-version", "22", str(args.apk)), args.package)
        for apk in (args.apk, args.tested_apk):
            check_manifest(run_tool(args.apkanalyzer, "manifest", "print", str(apk)),
                           args.version_code, args.version_name, args.current_ota_code, args.package)
        compare_payload(args.tested_apk, args.apk)
        require(signed_hash == artifact_sha256(args.apk) and tested_hash == artifact_sha256(args.tested_apk),
                "APK changed during verification")
    except (ReleaseError, OSError, ET.ParseError, BadZipFile, subprocess.SubprocessError) as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 1
    print(json.dumps({"packageName": args.package, "versionCode": args.version_code,
                      "versionName": args.version_name, "sha256": signed_hash,
                      "testedSha256": tested_hash, "certificateSha256": certificate,
                      "sizeBytes": args.apk.stat().st_size}, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
