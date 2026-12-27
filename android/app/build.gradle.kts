plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.plugin.compose")
}

// The desktop and the Android app have one version, in kurakani/__init__.py.
val version: MatchResult = Regex("""__version__ = "((\d+)\.(\d+)\.(\d+)(?:-beta\.(\d+))?)"""")
    .find(rootDir.resolve("../kurakani/__init__.py").readText())!!

// Android only updates to a higher number. A beta comes before the version itself.
fun versionNumber(): Int {
    val (_, major, minor, patch, beta) = version.destructured
    return major.toInt() * 1_000_000 + minor.toInt() * 10_000 + patch.toInt() * 100 + (beta.toIntOrNull() ?: 99)
}

android {
    namespace = "io.github.diwashleo.kurakani"
    compileSdk {
        version = release(37) { minorApiLevel = 1 }
    }

    defaultConfig {
        applicationId = "io.github.diwashleo.kurakani"
        minSdk = 29
        targetSdk = 36
        versionCode = versionNumber()
        versionName = version.groupValues[1]
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }

    // The word lists, tables and prompt that the desktop app uses too.
    sourceSets["main"].assets.directories.add("../../shared")
    // What the desktop app makes of thousands of texts.
    sourceSets["androidTest"].assets.directories.add("../../tests/parity")
    // Checked on the computer and on a phone, because their regular expressions differ.
    sourceSets["test"].kotlin.directories.add("src/sharedTest/java")
    sourceSets["androidTest"].kotlin.directories.add("src/sharedTest/java")

    signingConfigs {
        create("release") {
            // Only set where the release is built, from the secrets of the repository.
            System.getenv("KURAKANI_KEYSTORE")?.let { path ->
                storeFile = file(path)
                storeType = "PKCS12"
                storePassword = System.getenv("KURAKANI_KEYSTORE_PASSWORD")
                keyAlias = "kurakani"
                keyPassword = System.getenv("KURAKANI_KEYSTORE_PASSWORD")
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            if (System.getenv("KURAKANI_KEYSTORE") != null) {
                signingConfig = signingConfigs["release"]
            }
        }
    }

    buildFeatures {
        compose = true
        buildConfig = true
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    testOptions {
        unitTests.isReturnDefaultValues = true
        unitTests.isIncludeAndroidResources = true
        unitTests.all {
            it.maxHeapSize = "3g"
            it.systemProperty("kurakani.root", rootDir.parentFile.path)
            // Compares the pictures of the screens, and writes the ones that are different.
            it.systemProperty("roborazzi.test.verify", "true")
            it.systemProperty("roborazzi.test.record", "true")
            it.systemProperty("robolectric.pixelCopyRenderMode", "hardware")
        }
    }

    lint {
        abortOnError = true
        // Versions are raised on purpose, not whenever there is a newer one.
        disable += setOf("GradleDependency", "NewerVersionAvailable", "AndroidGradlePluginVersion", "OldTargetApi")
    }

    dependenciesInfo {
        includeInApk = false
    }
}

dependencies {
    implementation(platform("androidx.compose:compose-bom:2026.12.00"))
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.activity:activity-compose:1.13.1")
    implementation("androidx.core:core-ktx:1.20.0")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.11.1")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")

    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20261213")
    testImplementation("com.squareup.okhttp3:mockwebserver:4.12.0")
    testImplementation("org.robolectric:robolectric:4.18.1")
    testImplementation("io.github.takahirom.roborazzi:roborazzi:1.84.0")
    testImplementation(platform("androidx.compose:compose-bom:2026.12.00"))
    testImplementation("androidx.compose.ui:ui-test-junit4")
    testImplementation("androidx.test.espresso:espresso-core:3.7.0")
    debugImplementation("androidx.compose.ui:ui-test-manifest")

    androidTestImplementation("androidx.test:runner:1.7.0")
    androidTestImplementation("androidx.test.ext:junit:1.3.0")
    androidTestImplementation("androidx.test.uiautomator:uiautomator:2.3.0")
    androidTestImplementation("com.squareup.okhttp3:mockwebserver:4.12.0")
}
