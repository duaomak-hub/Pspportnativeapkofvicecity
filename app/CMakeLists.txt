# Native part of SuperTuxKart for Android (arm64-v8a).
#
# CMake version of stk-code/android/Android.mk, optimised for size. It builds
# libSDL2.so and libmain.so from the sources in STK_CODE_DIR. The libraries in
# android/deps-arm64-v8a are built by scripts/setup.sh.
cmake_minimum_required(VERSION 3.22)
project(SuperTuxKartMobile LANGUAGES C CXX ASM)

if(NOT ANDROID_ABI STREQUAL "arm64-v8a")
    message(FATAL_ERROR "Only arm64-v8a is supported, not ${ANDROID_ABI}")
endif()
if(NOT STK_VERSION)
    message(FATAL_ERROR "STK_VERSION is not set")
endif()

set(STK "${STK_CODE_DIR}")
set(LIB "${STK}/lib")
set(DEPS "${STK}/android/deps-arm64-v8a")
if(NOT EXISTS "${STK}/src/main.cpp")
    message(FATAL_ERROR "stk-code not found in '${STK}', run scripts/setup.sh")
endif()

# ------------------------------------------------------------------------------
# Size: -Os, link time optimisation and removal of unused sections. The Android
# Gradle plugin strips the symbols of the packaged libraries.
# ThinLTO has nearly the same result as full LTO but needs much less memory.

foreach(lang C CXX)
    set(CMAKE_${lang}_FLAGS_RELEASE "-Os -DNDEBUG")
    set(CMAKE_${lang}_FLAGS
        "${CMAKE_${lang}_FLAGS} -ffunction-sections -fdata-sections -w")
endforeach()
if(CMAKE_BUILD_TYPE STREQUAL "Release")
    add_compile_options($<$<COMPILE_LANGUAGE:C,CXX>:-flto=thin>)
    add_link_options(-flto=thin)
endif()
add_link_options(-Wl,--gc-sections -Wl,--icf=safe
                 -Wl,-z,max-page-size=16384 -Wl,--no-undefined)

# ------------------------------------------------------------------------------
# Libraries built by make_deps.sh

function(stk_prebuilt name path)
    if(NOT EXISTS "${DEPS}/${path}")
        message(FATAL_ERROR "${DEPS}/${path} is missing, run scripts/setup.sh")
    endif()
    add_library(${name} STATIC IMPORTED)
    set_target_properties(${name} PROPERTIES
        IMPORTED_LOCATION "${DEPS}/${path}")
endfunction()

stk_prebuilt(dep_openal      openal/libopenal.a)
stk_prebuilt(dep_ogg         libogg/libogg.a)
stk_prebuilt(dep_vorbis      libvorbis/lib/libvorbis.a)
stk_prebuilt(dep_vorbisfile  libvorbis/lib/libvorbisfile.a)
stk_prebuilt(dep_curl        curl/lib/libcurl.a)
stk_prebuilt(dep_mbedtls     mbedtls/library/libmbedtls.a)
stk_prebuilt(dep_mbedcrypto  mbedtls/library/libmbedcrypto.a)
stk_prebuilt(dep_mbedx509    mbedtls/library/libmbedx509.a)
stk_prebuilt(dep_jpeg        libjpeg/libjpeg.a)
stk_prebuilt(dep_zlib        zlib/libz.a)
stk_prebuilt(dep_png         libpng/libpng.a)
stk_prebuilt(dep_freetype    freetype/build/libfreetype.a)
stk_prebuilt(dep_harfbuzz    harfbuzz/build/libharfbuzz.a)
stk_prebuilt(dep_shaderc     shaderc/libshaderc/libshaderc_combined.a)
stk_prebuilt(dep_squish      libsquish/libsquish.a)
stk_prebuilt(dep_astcenc     astc-encoder/Source/libastcenc.a)

# ------------------------------------------------------------------------------
# Bundled libraries

# stk_library(name PATTERNS globs... INCLUDES dirs... DEFINES defs...)
function(stk_library name)
    cmake_parse_arguments(ARG "" "" "PATTERNS;INCLUDES;DEFINES;OPTIONS" ${ARGN})
    file(GLOB sources CONFIGURE_DEPENDS ${ARG_PATTERNS})
    if(NOT sources)
        message(FATAL_ERROR "No sources found for ${name}: ${ARG_PATTERNS}")
    endif()
    add_library(${name} STATIC ${sources})
    target_include_directories(${name} PRIVATE ${ARG_INCLUDES})
    target_compile_definitions(${name} PRIVATE ${ARG_DEFINES})
    target_compile_options(${name} PRIVATE ${ARG_OPTIONS})
endfunction()

stk_library(ifaddrs
    PATTERNS "${LIB}/ifaddrs/ifaddrs.c"
    INCLUDES "${LIB}/ifaddrs")

stk_library(angelscript
    PATTERNS "${LIB}/angelscript/source/*.cpp"
             "${LIB}/angelscript/source/as_callfunc_arm64_gcc.S"
    INCLUDES "${LIB}/angelscript/source")

stk_library(enet
    PATTERNS "${LIB}/enet/*.c"
    INCLUDES "${LIB}/enet/include"
    DEFINES HAS_SOCKLEN_T ENABLE_IPV6)

stk_library(bullet
    PATTERNS "${LIB}/bullet/src/*/*.cpp" "${LIB}/bullet/src/*/*/*.cpp"
    INCLUDES "${LIB}/bullet/src")

stk_library(graphics_utils
    PATTERNS "${LIB}/graphics_utils/mipmap/*.c"
    INCLUDES "${LIB}/graphics_utils/mipmap" "${LIB}/simd_wrapper"
    DEFINES STK_NO_VECTORIZE_HINTS)

stk_library(graphics_engine
    PATTERNS "${LIB}/graphics_engine/src/*.c" "${LIB}/graphics_engine/src/*.cpp"
    INCLUDES "${LIB}/graphics_engine/include" "${LIB}/graphics_utils"
             "${LIB}/sdl2/include" "${LIB}/bullet/src" "${LIB}/irrlicht/include"
             "${LIB}/shaderc/libshaderc/include" "${LIB}/libsquish"
             "${DEPS}/astc-encoder/Source"
    DEFINES ENABLE_LIBASTCENC)

stk_library(mcpp
    PATTERNS "${LIB}/mcpp/*.c"
    INCLUDES "${LIB}/mcpp"
    DEFINES MCPP_LIB HAVE_CONFIG_H
    # It has its own stpcpy, which link time optimisation removes by mistake
    OPTIONS -fno-lto)

stk_library(sheenbidi
    PATTERNS "${LIB}/sheenbidi/Source/*.c"
    INCLUDES "${LIB}/sheenbidi/Headers")

stk_library(tinygettext
    PATTERNS "${LIB}/tinygettext/src/*.cpp"
    INCLUDES "${LIB}/tinygettext/include"
    DEFINES DISABLE_ICONV)

stk_library(irrlicht
    PATTERNS "${LIB}/irrlicht/source/Irrlicht/*.cpp"
    INCLUDES "${LIB}/irrlicht/source/Irrlicht" "${LIB}/irrlicht/include"
             "${STK}/src" "${DEPS}/libjpeg" "${DEPS}/libjpeg/src"
             "${DEPS}/libpng" "${DEPS}/zlib" "${LIB}/sdl2/include"
             "${LIB}/graphics_engine/include"
    DEFINES MOBILE_STK
    OPTIONS $<$<COMPILE_LANGUAGE:CXX>:-std=gnu++11>)

# ------------------------------------------------------------------------------
# SDL2: window, touch, sensors, and gamepads (InputDevice through
# SDLControllerManager.java, mapped to SDL_GameController)

set(SDL "${LIB}/sdl2/src")
file(GLOB sdl_sources CONFIGURE_DEPENDS
    ${SDL}/*.c
    ${SDL}/atomic/*.c
    ${SDL}/audio/*.c
    ${SDL}/audio/aaudio/*.c
    ${SDL}/audio/android/*.c
    ${SDL}/audio/dummy/*.c
    ${SDL}/audio/openslES/*.c
    ${SDL}/core/android/*.c
    ${SDL}/cpuinfo/*.c
    ${SDL}/dynapi/*.c
    ${SDL}/events/*.c
    ${SDL}/file/*.c
    ${SDL}/filesystem/android/*.c
    ${SDL}/haptic/*.c
    ${SDL}/haptic/android/*.c
    ${SDL}/hidapi/*.c
    ${SDL}/hidapi/android/*.cpp
    ${SDL}/joystick/*.c
    ${SDL}/joystick/android/*.c
    ${SDL}/joystick/hidapi/*.c
    ${SDL}/joystick/virtual/*.c
    ${SDL}/loadso/dlopen/*.c
    ${SDL}/locale/*.c
    ${SDL}/locale/android/*.c
    ${SDL}/misc/*.c
    ${SDL}/misc/android/*.c
    ${SDL}/power/*.c
    ${SDL}/power/android/*.c
    ${SDL}/render/*.c
    ${SDL}/render/*/*.c
    ${SDL}/sensor/*.c
    ${SDL}/sensor/android/*.c
    ${SDL}/stdlib/*.c
    ${SDL}/thread/*.c
    ${SDL}/thread/pthread/*.c
    ${SDL}/timer/*.c
    ${SDL}/timer/unix/*.c
    ${SDL}/video/*.c
    ${SDL}/video/android/*.c
    ${SDL}/video/yuv2rgb/*.c)
if(NOT sdl_sources)
    message(FATAL_ERROR "SDL2 sources not found, run scripts/setup.sh")
endif()

set(CPU_FEATURES "${ANDROID_NDK}/sources/android/cpufeatures")
add_library(SDL2 SHARED ${sdl_sources} "${CPU_FEATURES}/cpu-features.c")
target_include_directories(SDL2 PRIVATE "${LIB}/sdl2/include" "${CPU_FEATURES}")
target_compile_definitions(SDL2 PRIVATE GL_GLEXT_PROTOTYPES)
target_link_libraries(SDL2 PRIVATE dl GLESv1_CM GLESv2 OpenSLES log android)

# ------------------------------------------------------------------------------
# The game. SuperTuxKartActivity loads it as libmain.so and calls SDL_main.

file(GLOB stk_sources CONFIGURE_DEPENDS
    "${STK}/src/*.cpp" "${STK}/src/*/*.cpp" "${STK}/src/*/*/*.cpp")
add_library(main SHARED ${stk_sources} native/vulkan_driver.c)
target_compile_options(main PRIVATE
    $<$<COMPILE_LANGUAGE:CXX>:-std=gnu++11>)
target_include_directories(main PRIVATE
    "${LIB}/angelscript/include"
    "${LIB}/bullet/src"
    "${LIB}/sheenbidi/Headers"
    "${LIB}/enet/include"
    "${LIB}/ifaddrs"
    "${LIB}/irrlicht/include"
    "${LIB}/irrlicht/source/Irrlicht"
    "${LIB}/graphics_utils"
    "${LIB}/graphics_engine/include"
    "${LIB}/mcpp"
    "${LIB}/sdl2/include"
    "${LIB}/tinygettext/include"
    "${LIB}/libsquish"
    "${STK}/src"
    "${DEPS}/curl/include"
    "${DEPS}/freetype/include"
    "${DEPS}/harfbuzz/include"
    "${DEPS}/libogg/include"
    "${DEPS}/libvorbis/include"
    "${DEPS}/openal/include"
    "${DEPS}/mbedtls/include")
# The package and class names have to match namespace in build.gradle.kts
target_compile_definitions(main PRIVATE
    USE_GLES2
    MOBILE_STK
    ENABLE_SOUND
    ENABLE_IPV6
    ENABLE_CRYPTO_MBEDTLS
    NDEBUG
    DISABLE_ICONV
    ANDROID_PACKAGE_NAME="org.supertuxkart.stk_mobile"
    ANDROID_PACKAGE_CLASS_NAME="org/supertuxkart/stk_mobile"
    ANDROID_APP_DIR_NAME="supertuxkart-mobile"
    SUPERTUXKART_VERSION="${STK_VERSION}")
target_link_libraries(main PRIVATE
    SDL2
    -Wl,--start-group
    irrlicht graphics_engine graphics_utils bullet enet ifaddrs angelscript
    mcpp sheenbidi tinygettext
    dep_openal dep_vorbisfile dep_vorbis dep_ogg
    dep_curl dep_mbedtls dep_mbedx509 dep_mbedcrypto
    dep_harfbuzz dep_freetype dep_png dep_jpeg dep_zlib
    dep_shaderc dep_squish dep_astcenc
    -Wl,--end-group
    EGL GLESv2 OpenSLES android log m dl)
