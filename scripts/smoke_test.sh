#!/usr/bin/env bash
# Installs an APK on a running emulator or device, starts it and checks that the
# data is unpacked and that the game is still running afterwards.
set -uo pipefail
APK="$1"
PKG=org.supertuxkart.stk_mobile
ADB="${ANDROID_HOME:?}/platform-tools/adb"

shot() {   # Small pictures are written to the log, too
    "$ADB" exec-out screencap -p > "$1.png"
    convert "$1.png" -resize 640x -quality 45 "$1.jpg"
    echo "SHOT $1 $(base64 -w0 "$1.jpg")"
}
stop() { "$ADB" logcat -d -b crash | tail -60; "$ADB" logcat -d | grep -E " (SDL|SuperTuxKart|DEBUG|AndroidRuntime|libc) *:|supertuxkart" | tail -40; echo "SMOKE FAILED: $*"; exit 1; }

echo "ABIs: $("$ADB" shell getprop ro.product.cpu.abilist)"
"$ADB" install "$APK" || stop install
"$ADB" shell settings put secure immersive_mode_confirmations confirmed
"$ADB" logcat -c
"$ADB" shell am start -W -n "$PKG/.SuperTuxKartActivity"
# Leave the app while it is starting, which must not end it
"$ADB" shell input keyevent KEYCODE_HOME; sleep 2
"$ADB" shell am start -n "$PKG/.SuperTuxKartActivity"
alive() { "$ADB" shell pidof "$PKG" > /dev/null || stop "the process ended: $*"; }
for i in $(seq 25); do sleep 6; alive "while unpacking, $((i * 6)) s"; done
shot 1_first_start

SIZE="$("$ADB" exec-out screencap -p | identify -format '%w %h' -)"
read -r W H <<<"$SIZE"
echo "Screen: $W x $H"
tap() {   # name x% y% seconds
    "$ADB" shell input tap $((W * $2 / 100)) $((H * $3 / 100))
    sleep "$4"; alive "$1"; shot "$1"
}
tap 2_apply 50 77 12
tap 3_internet_no 36 75 10
tap 4_tutorial_no 40 69 10
tap 5_singleplayer 17 65 15
tap 6_kart 93 86 12
tap 7_mode 14 70 12
tap 8_track 38 49 12
tap 9_start 84 87 75
# Hold the upper part of the steering wheel to accelerate
"$ADB" shell input swipe $((W * 12 / 100)) $((H * 58 / 100)) $((W * 12 / 100)) $((H * 58 / 100)) 12000 &
sleep 9; shot 10_driving; wait
alive "while driving"
"$ADB" logcat -d -b crash | grep -A25 "$PKG" | head -40
echo "SMOKE OK"
