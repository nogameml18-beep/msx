#!/usr/bin/env bash
set -euo pipefail
# Emulator only: tests must never send requests to production. The Activity
# is driven via the package-private debug fixture transport; also block
# guest network to avoid real requests if the test seam regresses.
adb shell svc wifi disable || true
adb shell svc data disable || true
adb shell input keyevent 82 || true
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
# Clear only this test's synthetic screenshot files before executing the fixture.
for screen in home films categories details series live sports player search profile settings premiumlogin startupintro; do
  adb shell rm -f "/data/local/tmp/wv-native-ui-$screen.png"
done
case "${WV_TEST_SUITE:-all}" in
  journey) extra=(-Pandroid.testInstrumentationRunnerArguments.class=online.whovision.tv.nativeapp.NativeUiSmokeTest); screens=(profile home films categories details series live sports settings search premiumlogin startupintro);;
  player) extra=(-Pandroid.testInstrumentationRunnerArguments.class=online.whovision.tv.nativeapp.NativePlayerSmokeTest,online.whovision.tv.nativeapp.NativeAlternateLiveEngineSmokeTest); screens=(player);;
  all) extra=(); screens=(home films categories details series live sports player search premiumlogin startupintro);;
  *) exit 2;;
esac
set +e
# Use the same checksum-pinned Gradle wrapper as the APK/test build.
./android-tv/android/gradlew -p android-native --no-daemon --stacktrace -Pandroid.testInstrumentationRunnerArguments.wvExpectedShape="${WV_TEST_SHAPE:-phone}" "${extra[@]}" :app:connectedDebugAndroidTest
result=$?
set -e
mkdir -p android-native/app/build/native-ui-screenshots
missing=0
for screen in "${screens[@]}"; do
  destination="android-native/app/build/native-ui-screenshots/$screen.png"
  if ! adb pull "/data/local/tmp/wv-native-ui-$screen.png" "$destination" >/dev/null 2>&1 || ! python3 -c 'import sys; assert open(sys.argv[1],"rb").read(8)==b"\x89PNG\r\n\x1a\n"' "$destination"; then
    rm -f "$destination"
    missing=$((missing+1))
  fi
  adb shell rm -f "/data/local/tmp/wv-native-ui-$screen.png" || true
done
if [[ "$result" -eq 0 && "$missing" -ne 0 ]]; then
  echo "Native UI test passed, but $missing expected PNG captures are missing."
  exit 3
fi
exit "$result"

