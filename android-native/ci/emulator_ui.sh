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
    adb shell wm size 1920x1080
    adb shell wm density 240
    ;;
  *) exit 2;;
esac
adb shell wm size
adb shell wm density
adb shell getprop ro.build.version.sdk
set +e
./android-tv/android/gradlew -p android-native --no-daemon --stacktrace :app:connectedDebugAndroidTest
result=$?
set -e
mkdir -p android-native/app/build/native-ui-screenshots
for screen in home films categories details series live sports; do
  destination="android-native/app/build/native-ui-screenshots/$screen.png"
  if ! adb exec-out run-as online.whovision.tv.nativepreview cat "cache/wv-ui-$screen.png" > "$destination" 2>/dev/null || [[ ! -s "$destination" ]]; then
    rm -f "$destination"
  fi
done
exit "$result"
