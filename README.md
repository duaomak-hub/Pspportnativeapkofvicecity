# SuperTuxKart Mobile (arm64, single APK)

Builds `dist/SuperTuxKart-Mobile-arm64.apk`: 8 tracks, 8 karts, playable
offline by touch or gamepad.

## Build on a Linux PC

```bash
sudo apt-get install -y git curl unzip xz-utils cmake make autoconf automake \
    flex bison openjdk-17-jdk ffmpeg pngquant optipng python3 python3-pil

export ANDROID_HOME="$HOME/Android/Sdk"
"$ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager" --install \
    "platform-tools" "platforms;android-35" "build-tools;35.0.0" \
    "cmake;3.22.1" "ndk;28.1.13356709"

scripts/setup.sh              # download, patch, dependencies, game data
scripts/build.sh --install    # gradlew assembleRelease, apksigner, size, adb
```

`setup.sh` downloads about 810 MB and needs about 10 GB of free space.

## Build without a PC

Put these files into a GitHub repository, open **Actions > Build APK > Run
workflow** and download the APK from the finished run. Installing an update over
an older version needs the same key: store it in the secrets `KEYSTORE_BASE64`
and `KEYSTORE_PASS` (alias `stk`).

## Files

| File | Purpose |
| --- | --- |
| `scripts/setup.sh` | Pinned downloads, patch, arm64 libraries, game data |
| `scripts/prepare_mobile_assets.py` | Selects and shrinks assets, repairs Grand Prix files |
| `scripts/build.sh` | Builds, signs, checks contents and size, installs |
| `patches/stk-mobile.patch` | Changes to the engine (C++) |
| `app/CMakeLists.txt` | Native build: `-Os`, ThinLTO, arm64 only |
| `app/build.gradle.kts` | R8, no splits, compression rules |

## Changes to the engine

* Touch controls hide when a gamepad is used, and return on a touch or when the
  gamepad disconnects. Resting triggers and stick drift don't count as use.
* Button to toggle auto-acceleration during the race.
* Gamepad defaults: stick steers, RT/R2 gas, LT/L2 brake (both analog over the
  whole range), A/Cross drift, B/Circle nitro, X/Square item, Y/Triangle look
  back, Start pause, Back/Select rescue. They can be changed in the options.
* The D-pad works in all menus, together with the stick.
* 60 FPS limit, 512 px shadows, no SSAO, bloom, glow, motion blur or DoF.
* Battle and Soccer are hidden, because opening them without an arena reads
  outside of an array.
* Fixed an endless loop when loading Ogg files that were encoded by ffmpeg.

## Good to know

* The engine can't read its data from inside the APK. It unpacks the data once,
  on the first start and offline. The installed game needs about 250 MB.
* `gpwin`, `gplose` and `tutorial` are included in addition to the 8 tracks,
  since the game starts them by itself.
* The colour emoji font (10 MB) is left out.
* Change `stkVersion` in `gradle.properties` for every release, otherwise the
  data is not unpacked again.

## Licence

The engine is GPL-3.0-or-later and the assets are mostly CC BY-SA. If you share
the APK, also offer this project with its patch as the source code and keep the
credits. The assets include `MOBILE_CHANGES.txt`, which states what was changed.
