// SPDX-License-Identifier: GPL-3.0-or-later
// The phone's side of the line. Plain Kotlin without Android, so that it can be tested hard on a PC.
plugins { kotlin("jvm") }
kotlin { compilerOptions { jvmTarget = org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17 } }
java { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }
dependencies {
    api("org.jetbrains.kotlinx:kotlinx-serialization-json:1.11.0")
    testImplementation(kotlin("test"))
}
sourceSets.main { resources.srcDir("../../protocol"); resources.include("words.txt") }
sourceSets.test { resources.srcDir("../../protocol"); resources.include("words.check") }
