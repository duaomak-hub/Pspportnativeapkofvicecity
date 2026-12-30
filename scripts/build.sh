#!/usr/bin/env bash
# Builds, signs and checks dist/SuperTuxKart-Mobile-arm64.apk
#
#   scripts/build.sh            build
#   scripts/build.sh --install  build and install with adb
#
# To use your own key set KEYSTORE, KEYSTORE_PASS and optionally KEY_ALIAS.
# Otherwise a key is created in keystore/. Keep it: updates of the installed app
# have to be signed with the same key.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APK="$ROOT/dist/SuperTuxKart-Mobile-arm64.apk"
LIMIT=100000000
cd "$ROOT"

die() { echo "build.sh: error: $*" >&2; exit 1; }

SDK="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-}}"
[ -n "$SDK" ] || die "ANDROID_HOME is not set"
export ANDROID_HOME="$SDK"
TOOLS="$(find "$SDK/build-tools" -mindepth 1 -maxdepth 1 -type d | sort -V | tail -n 1)"
[ -x "$TOOLS/apksigner" ] || die "build-tools are missing: sdkmanager \"build-tools;35.0.0\""

sh ./gradlew --no-daemon :app:assembleRelease

if [ -z "${KEYSTORE:-}" ]; then
    KEYSTORE="$ROOT/keystore/release.jks"
    if [ ! -f "$KEYSTORE" ]; then
        mkdir -p "$ROOT/keystore"
        chmod 700 "$ROOT/keystore"
        (umask 077; python3 -c 'import secrets; print(secrets.token_urlsafe(24))' \
            > "$ROOT/keystore/password.txt")
        keytool -genkeypair -keystore "$KEYSTORE" -alias stk -keyalg RSA \
            -keysize 3072 -validity 10000 -dname "CN=SuperTuxKart Mobile" \
            -storetype PKCS12 -storepass:file "$ROOT/keystore/password.txt"
        echo "Created $KEYSTORE, keep a backup of the keystore directory"
    fi
    KEYSTORE_PASS="$(cat "$ROOT/keystore/password.txt")"
fi
export KEYSTORE_PASS="${KEYSTORE_PASS:?KEYSTORE_PASS is not set}"

mkdir -p "$ROOT/dist"
"$TOOLS/zipalign" -f -p 4 \
    "$ROOT/app/build/outputs/apk/release/app-release-unsigned.apk" "$APK.tmp"
"$TOOLS/apksigner" sign --ks "$KEYSTORE" --ks-key-alias "${KEY_ALIAS:-stk}" \
    --ks-pass env:KEYSTORE_PASS --out "$APK" "$APK.tmp"
rm -f "$APK.tmp"

echo "Checking $APK"
"$TOOLS/apksigner" verify "$APK"
CONTENTS="$(unzip -Z1 "$APK")"
for file in classes.dex lib/arm64-v8a/libmain.so lib/arm64-v8a/libSDL2.so \
            assets/files.txt assets/has_assets.txt \
            assets/data/tracks/hacienda/track.xml assets/data/karts/tux/kart.xml; do
    grep -qxF "$file" <<<"$CONTENTS" || die "$file is missing in the APK"
done
! grep -E '^lib/' <<<"$CONTENTS" | grep -qv '^lib/arm64-v8a/' || \
    die "the APK has libraries for other architectures"
SIZE="$(wc -c < "$APK" | tr -d ' ')"
[ "$SIZE" -lt "$LIMIT" ] || die "the APK has $SIZE bytes, the limit is $LIMIT"
echo "OK: $APK, $((SIZE / 1000000)) MB"

if [ "${1:-}" = "--install" ]; then
    "$SDK/platform-tools/adb" install -r "$APK"
    "$SDK/platform-tools/adb" shell am start \
        -n org.supertuxkart.stk_mobile/.SuperTuxKartActivity
fi
