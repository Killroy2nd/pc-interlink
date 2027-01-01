// SPDX-License-Identifier: GPL-3.0-or-later
// Only for the tests: runs the phone's code on a PC, steered over a local socket.
plugins { kotlin("jvm"); application }
kotlin { compilerOptions { jvmTarget = org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17 } }
java { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }
dependencies { implementation(project(":core")) }
application { mainClass = "io.github.killroy2nd.pcinterlink.tool.MainKt" }
