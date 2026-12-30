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
"$ADB" logcat -c
"$ADB" shell am start -W -n "$PKG/.SuperTuxKartActivity"
# Leave the app while it is starting, which must not end it
"$ADB" shell input keyevent KEYCODE_HOME; sleep 2
"$ADB" shell am start -n "$PKG/.SuperTuxKartActivity"
for i in $(seq 40); do
    sleep 6
    "$ADB" shell pidof "$PKG" > /dev/null || stop "the process ended after $((i * 6)) s"
    if "$ADB" shell "ls /sdcard/Android/data/$PKG/files/supertuxkart-mobile/.extracted /data/data/$PKG/files/supertuxkart-mobile/.extracted" 2>/dev/null | grep -q extracted; then
        echo "Data unpacked after $((i * 6)) s"; break
    fi
done
[ "$i" -lt 40 ] || { shot timeout; stop "the data was not unpacked"; }
sleep 60; shot menu
for step in 1 2 3; do   # BACK closes the first dialogs, then Enter / D-pad
    "$ADB" shell input keyevent KEYCODE_DPAD_CENTER; sleep 8
done
shot menu2
"$ADB" shell pidof "$PKG" > /dev/null || stop "the process ended in the menu"
"$ADB" logcat -d -b crash | tail -5
"$ADB" logcat -d | grep -iE "OpenGL|renderer:|fatal|Extracti" | tail -15
echo "SMOKE OK"
