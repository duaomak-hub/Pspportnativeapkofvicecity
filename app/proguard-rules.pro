# These classes are used from native code by name (JNI)
-keep,includedescriptorclasses class org.libsdl.app.** { *; }
-keep,includedescriptorclasses class org.supertuxkart.stk_mobile.** { *; }

# minidns supports several platforms and refers to classes that Android lacks
-dontwarn org.minidns.**
-dontwarn javax.naming.**
