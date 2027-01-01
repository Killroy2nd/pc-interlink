// SPDX-License-Identifier: GPL-3.0-or-later
// The phone app: screens, key store, network search, the service that keeps the line.
plugins { id("com.android.application"); kotlin("plugin.compose") }

val about = rootDir.resolve("../app.conf").readLines().filter { '=' in it && !it.startsWith("#") }.associate { it.substringBefore('=').trim() to it.substringAfter('=').trim() }

android {
    namespace = "io.github.killroy2nd.pcinterlink.app"
    compileSdk { version = release(37) { minorApiLevel = 2 } }
    buildToolsVersion = "37.0.0"
    defaultConfig {
        applicationId = about["id"]
        minSdk = 29 // the first Android with TLS 1.3
        targetSdk = 36
        versionCode = about["version"]!!.split('.').fold(0) { n, x -> n * 100 + x.toInt() } // 0.1.2 is 102
        versionName = about["version"]
        resValue("string", "app_name", about["name"]!!)
        resValue("string", "version", about["version"]!!)
    }
    buildFeatures { compose = true; resValues = true }
    compileOptions { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }
    sourceSets["main"].assets.directories.add("../../shared")
    // no list of libraries that only Google can read
    dependenciesInfo { includeInApk = false; includeInBundle = false }
    buildTypes {
        release { isMinifyEnabled = true; isShrinkResources = true; proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "shrink.pro") }
        // both signed with the debug key of whoever builds them, for trying. "trial" holds the very code the tests ran, nothing taken out;
        // "small" is like a release. It takes over once it has been seen running on a phone.
        create("small") { initWith(getByName("release")); signingConfig = signingConfigs.getByName("debug"); matchingFallbacks += "release" }
        create("trial") { initWith(getByName("release")); isMinifyEnabled = false; isShrinkResources = false; signingConfig = signingConfigs.getByName("debug"); matchingFallbacks += "release" }
    }
    packaging { resources.excludes += listOf("META-INF/**/*.version", "META-INF/LICENSE*", "DebugProbesKt.bin", "kotlin-tooling-metadata.json") }
    testOptions { unitTests { isIncludeAndroidResources = true; all { it.maxHeapSize = "1200m"; it.systemProperty("pictures", rootDir.resolve("pictures").path) } } }
    lint { disable += "GradleDependency"; checkDependencies = false }
}

dependencies {
    implementation(project(":core"))
    implementation(platform("androidx.compose:compose-bom:2026.12.00"))
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.activity:activity-compose:1.13.1")
    implementation("com.google.zxing:core:3.6.0")
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.robolectric:robolectric:4.18.1")
    testImplementation(platform("androidx.compose:compose-bom:2026.12.00"))
    testImplementation("androidx.compose.ui:ui-test-junit4")
}
