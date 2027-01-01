// SPDX-License-Identifier: GPL-3.0-or-later
// The phone app: screens, key store, network search, the service that keeps the line.
plugins { id("com.android.application"); kotlin("plugin.compose") }

val about = rootDir.resolve("../app.conf").readLines().filter { '=' in it && !it.startsWith("#") }.associate { it.substringBefore('=').trim() to it.substringAfter('=').trim() }

// -Pstore: a copy for a store such as F-Droid. It leaves renewing itself to the store and does not ask for the right to install apps.
val direct = !providers.gradleProperty("store").isPresent
// The key for releases: its file and passwords come from the environment of whoever makes the release, and are never written down here.
// Without them everything is signed with the debug key of the PC that builds.
val key = listOf("FILE", "PASSWORD", "ALIAS", "ALIAS_PASSWORD").associateWith { providers.environmentVariable("PCINTERLINK_KEY_$it").orNull.orEmpty() }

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
        resValue("bool", "updates", "$direct")
    }
    buildFeatures { compose = true; resValues = true }
    compileOptions { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }
    sourceSets["main"].assets.directories.add("../../shared")
    // no list of libraries that only Google can read
    dependenciesInfo { includeInApk = false; includeInBundle = false }
    if (key["FILE"]!!.isNotEmpty()) signingConfigs.create("handed") { storeFile = file(key["FILE"]!!); storePassword = key["PASSWORD"]; keyAlias = key["ALIAS"]; keyPassword = key["ALIAS_PASSWORD"]!!.ifEmpty { key["PASSWORD"]!! } }
    val signer = signingConfigs.findByName("handed") ?: signingConfigs.getByName("debug")
    if (direct) listOf("debug", "release", "small", "trial").forEach { t -> sourceSets.maybeCreate(t).manifest.srcFile("src/direct/AndroidManifest.xml") }
    buildTypes {
        release { isMinifyEnabled = true; isShrinkResources = true; proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "shrink.pro") }
        // signed with the key for releases if it is given, else with the debug key of whoever builds them. "trial" holds the very code the tests ran, nothing taken out;
        // "small" is like a release. It takes over once it has been seen running on a phone.
        create("small") { initWith(getByName("release")); signingConfig = signer; matchingFallbacks += "release" }
        create("trial") { initWith(getByName("release")); isMinifyEnabled = false; isShrinkResources = false; signingConfig = signer; matchingFallbacks += "release" }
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
