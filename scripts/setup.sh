#!/usr/bin/env bash
# Downloads SuperTuxKart, its assets and the native dependencies, applies the
# mobile patch, builds the arm64 dependencies and prepares the game data.
# It can be run again after an error, finished steps are skipped.
#
# Needs: ANDROID_HOME with NDK 28.1.13356709, git curl unzip tar xz cmake make
#        python3 (with Pillow) ffmpeg pngquant optipng
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TP="$ROOT/third_party"
CODE="$TP/stk-code"
ASSETS="$TP/stk-assets"
APP="$ROOT/app/src/main"
NDK_VERSION="28.1.13356709"
PACKAGE="org.supertuxkart.stk_mobile"

# The patch, the assets and the dependencies were tested in this combination
STK_COMMIT="edc2278e2a02d5de7706a350239f95182783fce0"
STK_REPO="https://github.com/supertuxkart/stk-code.git"
# There is no public stk-assets repository on GitHub. This archive is the one
# that the stk-code CI uses. The development version is in Subversion:
#   svn checkout https://svn.code.sf.net/p/supertuxkart/code/stk-assets
ASSETS_URL="https://github.com/supertuxkart/stk-assets-mobile/releases/download/git/stk-assets-full.zip"
ASSETS_SHA="1799c72e40e777a4090b5392ad76678cf9bf1fb2666a752a55e8c312e434ab2b"
# SDL2, OpenAL, Freetype, Harfbuzz, libpng, libjpeg, zlib, Ogg, Vorbis, Curl,
# mbedTLS, shaderc and astc-encoder
DEPS_URL="https://github.com/supertuxkart/dependencies/releases/download/preview/dependencies-android-src.tar.xz"
DEPS_SHA="f87a54743eebd1d776a490a5b9b978706e48820fa28bb501f29a2b2788a9c279"

die() { echo "setup.sh: error: $*" >&2; exit 1; }
step() { printf '\n==> %s\n' "$*"; }

for tool in git curl unzip tar xz cmake make python3 ffmpeg pngquant optipng; do
    command -v "$tool" >/dev/null || die "$tool is not installed"
done
python3 -c 'import PIL' 2>/dev/null || die "Pillow is missing: pip install Pillow"
SDK="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-}}"
[ -n "$SDK" ] || die "ANDROID_HOME is not set"
[ -d "$SDK/ndk/$NDK_VERSION" ] || \
    die "NDK is missing: sdkmanager \"ndk;$NDK_VERSION\""
VERSION="$(sed -n 's/^stkVersion=//p' "$ROOT/gradle.properties")"

mkdir -p "$TP/download"

fetch() {   # url file sha256
    if ! echo "$3  $2" | sha256sum --check --status 2>/dev/null; then
        curl --fail --location --retry 3 --output "$2" "$1"
        echo "$3  $2" | sha256sum --check --status || die \
"$(basename "$2") was changed upstream since this project was tested.
Check the new file and update the checksum in setup.sh to use it."
    fi
}

if [ ! -f "$TP/.code-ready" ]; then
    step "Downloading stk-code"
    rm -rf "$CODE"
    git init --quiet "$CODE"
    git -C "$CODE" fetch --quiet --depth 1 "$STK_REPO" "$STK_COMMIT"
    git -C "$CODE" -c advice.detachedHead=false checkout --quiet FETCH_HEAD
    git -C "$CODE" apply "$ROOT/patches/stk-mobile.patch"

    step "Downloading the native dependencies"
    fetch "$DEPS_URL" "$TP/download/dependencies-android-src.tar.xz" "$DEPS_SHA"
    tar -xf "$TP/download/dependencies-android-src.tar.xz" -C "$CODE/lib"

    # SDL2 can load a custom Vulkan driver (Mesa) with libadrenotools. Its
    # sources are incomplete in the archive, and the driver would add 11 MB.
    # The system driver is used instead.
    file="$CODE/lib/sdl2/src/video/android/SDL_androidvulkan.c"
    sed -i 's/^#ifdef __aarch64__$/#ifdef STK_CUSTOM_VULKAN_DRIVER/' "$file"
    [ "$(grep -c '^#ifdef STK_CUSTOM_VULKAN_DRIVER$' "$file")" = 2 ] || \
        die "unexpected contents of $file"

    # make_deps.sh doesn't disable the optional libraries of newer Curl versions
    sed -i 's/-DCURL_USE_LIBSSH=OFF/-DCURL_USE_LIBSSH=OFF -DCURL_USE_LIBPSL=OFF -DUSE_LIBIDN2=OFF -DCURL_BROTLI=OFF -DCURL_ZSTD=OFF/' \
        "$CODE/android/make_deps.sh"
    grep -q CURL_USE_LIBPSL=OFF "$CODE/android/make_deps.sh" || \
        die "unexpected contents of make_deps.sh"

    # Installing glslang can't be configured together with the static
    # SPIRV-Tools, and this line enables it by mistake
    file="$CODE/lib/shaderc/third_party/CMakeLists.txt"
    sed -i 's/set(GLSLANG_ENABLE_INSTALL .*)$/set(GLSLANG_ENABLE_INSTALL OFF)/' "$file"
    grep -q 'set(GLSLANG_ENABLE_INSTALL OFF)' "$file" || \
        die "unexpected contents of $file"
    touch "$TP/.code-ready"
fi

if [ ! -f "$TP/.assets-ready" ]; then
    step "Downloading stk-assets (690 MB)"
    fetch "$ASSETS_URL" "$TP/download/stk-assets-full.zip" "$ASSETS_SHA"
    rm -rf "$ASSETS"
    mkdir -p "$ASSETS"
    unzip -q "$TP/download/stk-assets-full.zip" -d "$ASSETS"
    touch "$TP/.assets-ready"
fi

step "Building the arm64 dependencies"
DEPS="$CODE/android/deps-arm64-v8a"
mkdir -p "$DEPS"
# Not needed, see above. The sources of shaderc are complete already.
touch "$DEPS/libadrenotools.stamp" "$DEPS/mesa.stamp" "$DEPS/shaderc-deps.stamp"
(
    export NDK_PATH="$SDK/ndk" STK_NDK_VERSION="$NDK_VERSION" COMPILE_ARCH=aarch64
    bash "$CODE/android/make_deps.sh"
)
# make_deps.sh exits with success after an error, so check the results
for lib in openal/libopenal.a libogg/libogg.a libvorbis/lib/libvorbis.a \
           libvorbis/lib/libvorbisfile.a curl/lib/libcurl.a \
           mbedtls/library/libmbedtls.a mbedtls/library/libmbedcrypto.a \
           mbedtls/library/libmbedx509.a libjpeg/libjpeg.a zlib/libz.a \
           libpng/libpng.a freetype/build/libfreetype.a \
           harfbuzz/build/libharfbuzz.a libsquish/libsquish.a \
           shaderc/libshaderc/libshaderc_combined.a \
           astc-encoder/Source/libastcenc.a; do
    [ -f "$DEPS/$lib" ] || die "$lib was not built, see the messages above"
done

step "Copying Java sources and icons"
JAVA="$APP/java/${PACKAGE//.//}"
rm -rf "$APP/java"
mkdir -p "$JAVA" "$APP/res/drawable" "$APP/res/drawable-nodpi"
for name in SuperTuxKartActivity STKEditText STKInputConnection; do
    # Same replacement as in make.sh
    sed -E "s/^(package|import) org\.supertuxkart\.stk_dbg/\1 $PACKAGE/" \
        "$CODE/android/src/main/java/$name.java" > "$JAVA/$name.java"
    ! grep -q stk_dbg "$JAVA/$name.java" || die "package name in $name.java"
done
cp "$CODE/android/icon.png" "$CODE/android/banner.png" "$APP/res/drawable/"
cp "$CODE/android/icon_adaptive_fg.png" "$APP/res/drawable-nodpi/icon_fg.png"

step "Preparing the game data"
python3 "$ROOT/scripts/prepare_mobile_assets.py" --code "$CODE" \
    --assets "$ASSETS" --out "$APP/assets" --version "$VERSION"

step "Ready, now run scripts/build.sh"
