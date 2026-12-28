# OkHttp looks for these, which are not on Android.
-dontwarn org.bouncycastle.jsse.**
-dontwarn org.conscrypt.**
-dontwarn org.openjsse.**

# The code is public, and the diagnostic report should say where an error was.
-dontobfuscate
-keepattributes SourceFile,LineNumberTable
