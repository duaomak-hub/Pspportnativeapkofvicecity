plugins {
    id("com.android.application")
}

val stkVersion = providers.gradleProperty("stkVersion").get()
val stkVersionCode = providers.gradleProperty("stkVersionCode").get().toInt()
val stkCode = rootProject.file("third_party/stk-code")

android {
    // The JNI code looks up the activity by this name, see CMakeLists.txt.
    // It is not org.supertuxkart.stk, so that it can be installed next to the
    // official app, which has a different signature.
    namespace = "org.supertuxkart.stk_mobile"
    compileSdk = 35
    ndkVersion = "28.1.13356709"

    defaultConfig {
        applicationId = "org.supertuxkart.stk_mobile"
        minSdk = 21
        targetSdk = 35
        versionCode = stkVersionCode
        versionName = stkVersion

        ndk {
            abiFilters += "arm64-v8a"
        }
        externalNativeBuild {
            cmake {
                arguments += listOf(
                    "-DANDROID_STL=c++_static",
                    "-DSTK_CODE_DIR=${stkCode.absolutePath}",
                    "-DSTK_VERSION=$stkVersion",
                )
                targets += listOf("SDL2", "main")
            }
        }
    }

    externalNativeBuild {
        cmake {
            path = file("CMakeLists.txt")
            version = "3.22.1"
        }
    }

    sourceSets {
        getByName("main") {
            // SDLActivity, SDLControllerManager etc. of the bundled SDL2
            java.srcDir(stkCode.resolve(
                "lib/sdl2/android-project/app/src/main/java"))
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro",
            )
            externalNativeBuild {
                cmake {
                    arguments += "-DCMAKE_BUILD_TYPE=Release"
                }
            }
            // Signed with apksigner in scripts/build.sh
        }
    }

    // One APK that contains everything
    splits {
        abi { isEnable = false }
        density { isEnable = false }
    }
    bundle {
        abi { enableSplit = false }
        density { enableSplit = false }
        language { enableSplit = false }
    }

    androidResources {
        // These formats are compressed already. Everything else (models,
        // fonts, translations) has to stay compressed, it saves over 30 MB.
        noCompress += listOf("png", "jpg", "ogg")
    }

    packaging {
        jniLibs {
            // Compressed in the APK. SuperTuxKartActivity also opens
            // libmain.so by its path, which needs extracted libraries.
            useLegacyPackaging = true
        }
        resources {
            excludes += setOf("META-INF/LICENSE*", "META-INF/NOTICE*")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_1_8
        targetCompatibility = JavaVersion.VERSION_1_8
    }

    lint {
        checkReleaseBuilds = false
    }
}

dependencies {
    // Used by SuperTuxKartActivity to look up online servers
    implementation("org.minidns:minidns-hla:0.3.3")
}

// Fail early instead of building an app that can't start
val checkStkFiles = tasks.register("checkStkFiles") {
    val version = file("src/main/assets/data/supertuxkart.$stkVersion")
    val list = file("src/main/assets/files.txt")
    val lib = stkCode.resolve("android/deps-arm64-v8a/openal/libopenal.a")
    doLast {
        check(lib.isFile) { "Native libraries are missing, run scripts/setup.sh" }
        check(version.isFile && list.isFile) {
            "Assets for version $stkVersion are missing, run scripts/setup.sh"
        }
    }
}
tasks.named("preBuild") { dependsOn(checkStkFiles) }
