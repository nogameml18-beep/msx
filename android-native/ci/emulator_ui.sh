#!/usr/bin/env bash
set -euo pipefail
# Emulator only: tests must never send requests to production. The Activity
# is driven via the package-private debug fixture transport; also block
# guest network to avoid real requests if the test seam regresses.
adb shell svc wifi disable || true
adb shell svc data disable || true
adb shell input keyevent 82 || true
# The fresh emulator's OS-level, first-use immersive education window can
# obscure screenshots/accessibility while the tested player enters PiP.
# Seed the same setting Android writes after the user taps "Got it".
# This configures ONLY the disposable CI emulator, not the app or its users.
adb shell settings put secure immersive_mode_confirmations confirmed
adb shell settings get secure immersive_mode_confirmations | tr -d '\r' | grep -qx confirmed
case "${WV_TEST_SHAPE:-phone}" in
  phone)
    adb shell wm size 720x1280
    adb shell wm density 320
    ;;
  tablet)
    adb shell wm size 1280x800
    adb shell wm density 160
    ;;
  tv)
    # Android TV system image, not merely an oversized phone.
    # tv_1080p AVD supplies landscape physical screen and D-pad hardware.
    adb shell wm size reset
    adb shell wm density 240
    adb shell settings put system accelerometer_rotation 0 || true
    adb shell settings put system user_rotation 0 || true
    adb shell pm list features | grep -q android.software.leanback
    ;;
  *) exit 2;;
esac
adb shell wm size
adb shell wm density
adb shell getprop ro.build.version.sdk
# On the phone journey, install the exact previously published APK but never
# launch it; guest network already disabled. Only synthetic fixtures run in
# the new app. Coexistence is checked again after instrumentation.
if [[ -n "${WV_LEGACY_PREVIEW_APK:-}" ]]; then
  adb install "$WV_LEGACY_PREVIEW_APK"
  adb shell pm path online.whovision.tv.nativepreview4 | grep -q '^package:'
  adb shell dumpsys package online.whovision.tv.nativepreview4 | grep 'versionCode=31' > /tmp/wv-preview4-before
fi
# Clear only this test's synthetic screenshot files before executing the fixture.
for screen in home films categories details series live livefullscreen livezoom livepip livepipmenu livereturn sports player search profile settings premiumlogin startupintro; do
  adb shell rm -f "/data/local/tmp/wv-native-ui-$screen.png"
done
case "${WV_TEST_SUITE:-all}" in
  journey) extra=(-Pandroid.testInstrumentationRunnerArguments.class=online.whovision.tv.nativeapp.NativeUiSmokeTest); screens=(profile home films categories details series live livefullscreen livezoom livereturn sports settings search premiumlogin startupintro);;
  player) extra=(-Pandroid.testInstrumentationRunnerArguments.class=online.whovision.tv.nativeapp.NativePlayerSmokeTest,online.whovision.tv.nativeapp.NativeAlternateLiveEngineSmokeTest); screens=(player);;
  all) extra=(); screens=(home films categories details series live livefullscreen livezoom livereturn sports player search premiumlogin startupintro);;
  *) exit 2;;
esac
set +e
# Use the same checksum-pinned Gradle wrapper as the APK/test build.
./android-tv/android/gradlew -p android-native --no-daemon --stacktrace -Pandroid.testInstrumentationRunnerArguments.wvExpectedShape="${WV_TEST_SHAPE:-phone}" "${extra[@]}" :app:connectedDebugAndroidTest
result=$?
set -e
mkdir -p android-native/app/build/native-ui-screenshots
missing=0
# Capture the actual fixture screenshots before reinstallation: on the
# emulator the package-manager churn can disconnect ADB after otherwise
# successful instrumentation. A bounded wait only handles transient transport.
timeout 15s adb wait-for-device || true
for screen in "${screens[@]}"; do
  destination="android-native/app/build/native-ui-screenshots/$screen.png"
  rm -f "$destination"
  if ! timeout 12s adb pull "/data/local/tmp/wv-native-ui-$screen.png" "$destination" >/dev/null 2>&1; then
    timeout 10s adb wait-for-device || true
    timeout 12s adb pull "/data/local/tmp/wv-native-ui-$screen.png" "$destination" >/dev/null 2>&1 || true
  fi
  if ! python3 -c 'import sys; assert open(sys.argv[1],"rb").read(8)==b"\x89PNG\r\n\x1a\n"' "$destination"; then
    rm -f "$destination"
    missing=$((missing+1))
  fi
  adb shell rm -f "/data/local/tmp/wv-native-ui-$screen.png" || true
done
for screen in livepip livepipmenu; do
  if adb shell test -f "/data/local/tmp/wv-native-ui-$screen.png"; then
    timeout 12s adb pull "/data/local/tmp/wv-native-ui-$screen.png" "android-native/app/build/native-ui-screenshots/$screen.png" >/dev/null || true
    adb shell rm -f "/data/local/tmp/wv-native-ui-$screen.png" || true
  fi
done
if [[ "$result" -eq 0 && "$missing" -ne 0 ]]; then
  echo "Native UI test passed, but $missing expected PNG captures are missing."
  exit 3
fi
if [[ -n "${WV_LEGACY_PREVIEW_APK:-}" && "$result" -eq 0 ]]; then
  # Gradle may uninstall the app under test after instrumentation. Install the
  # byte-identical CI build again, then verify BOTH independently installed identities.
  adb install -r android-native/app/build/outputs/apk/debug/app-debug.apk
  adb shell pm path online.whovision.tv.nativepreview4 | grep -q '^package:'
  adb shell pm path online.whovision.tv.nativepreview5 | grep -q '^package:'
  adb shell dumpsys package online.whovision.tv.nativepreview4 | grep 'versionCode=31' > /tmp/wv-preview4-after
  diff -u /tmp/wv-preview4-before /tmp/wv-preview4-after
  expected_code=$(sed -nE 's/^[[:space:]]*versionCode[[:space:]]+([0-9]+)[[:space:]]*$/\1/p' android-native/app/build.gradle)
  [[ "$expected_code" =~ ^[0-9]+$ ]]
  adb shell dumpsys package online.whovision.tv.nativepreview5 | grep -E "versionCode=${expected_code}([[:space:]]|$)"
  echo "SIDE_BY_SIDE_APPROVED old=nativepreview4:31 new=nativepreview5:${expected_code}"
fi
exit "$result"

