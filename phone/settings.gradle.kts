// SPDX-License-Identifier: GPL-3.0-or-later
pluginManagement { repositories { gradlePluginPortal(); google(); mavenCentral() } }
dependencyResolutionManagement { repositories { google(); mavenCentral() } }
rootProject.name = "pcinterlink-phone"
include("core", "tool", "app")
