// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.killroy2nd.pcinterlink.app

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import io.github.killroy2nd.pcinterlink.*
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import java.io.File
import java.io.FileNotFoundException
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest

/**
 * Newer versions of this app: from the linked PC over the line, or from this project's releases on GitHub. Only after a press, or
 * one look a day if that was switched on. The size limit, the checksum, the app's id, its version and its signature are compared here
 * before Android is asked; then Android compares the signature once more and asks the person. Nothing is installed silently.
 * A copy from a store has none of this (see build.gradle.kts).
 */
object Updates {
    // only the tests change these
    internal var api = "https://api.github.com/repos/Killroy2nd/pc-interlink/releases/latest"
    internal var files = "https://github.com/Killroy2nd/pc-interlink/releases/download"
    internal var allowed: (URL) -> Boolean = ::hostOk
    private const val APK = "pc-interlink.apk"; private const val MOST = 100L * 1024 * 1024

    class Now(/** "", looking, newest, new, loading, ready, allow, asking, no */ val st: String = "", val version: String = "", val news: String = "", val part: Float? = null, val words: String = "")
    var now by mutableStateOf(Now()); private set
    private class No(m: String) : Exception(m)
    val on get() = Link.app.resources.getBoolean(R.bool.updates)
    val mine: String get() = Link.app.getString(R.string.version)
    val dir get() = File(Link.app.filesDir, "updates").apply { mkdirs() }
    val file get() = File(dir, "new.apk")
    /** the PC that was asked, until its answer is here */ private var from: String? = null
    private fun set(n: Now) { Link.onMain { now = n } }

    fun hostOk(u: URL): Boolean { val h = u.host.lowercase(); return u.protocol == "https" && (u.port == -1 || u.port == 443) && u.userInfo == null && (h == "github.com" || h == "api.github.com" || h.endsWith(".githubusercontent.com")) }

    /** What an earlier visit left: still newer, then it can be installed; else it goes. */
    fun start() { if (on) Link.aside { dir.listFiles()?.filter { it.name.endsWith(".load") }?.forEach { it.delete() }; if (file.exists()) { if (refuse(file) == null) set(Now("ready", versionIn(file))) else file.delete() } } }
    fun daily() { if (on && Link.pref("look", false) && System.currentTimeMillis() - Link.prefs.getString("looked", "0")!!.toLong() > 86_400_000) look(false) }

    // ---- GitHub ----

    private fun open(at: String): HttpURLConnection {
        var u = URL(at)
        repeat(5) {
            if (!allowed(u)) throw No("GitHub pointed to another place. Nothing was loaded.")
            val c = u.openConnection() as HttpURLConnection; c.connectTimeout = 20_000; c.readTimeout = 20_000; c.instanceFollowRedirects = false; c.setRequestProperty("User-Agent", "pc-interlink"); c.setRequestProperty("Accept-Encoding", "identity")
            when (val k = c.responseCode) {
                200 -> return c
                301, 302, 303, 307, 308 -> { val to = c.getHeaderField("Location") ?: throw No("GitHub’s answer makes no sense. Try again later."); c.disconnect(); u = URL(u, to) }
                404 -> throw FileNotFoundException()
                403, 429 -> throw No("GitHub has had too many questions from this network. Try again " + (c.getHeaderField("X-RateLimit-Reset")?.toLongOrNull()?.let { "after " + android.text.format.DateFormat.getTimeFormat(Link.app).format(java.util.Date(it * 1000)) } ?: "in an hour") + ".")
                else -> throw No("GitHub answers with an error ($k). Try again later.")
            }
        }
        throw No("GitHub pointed to another place. Nothing was loaded.")
    }
    private fun read(at: String, most: Long, put: (ByteArray, Int) -> Unit, far: (Float?) -> Unit = { }) {
        val c = open(at); val size = c.contentLengthLong
        try { c.inputStream.use { i ->
            if (size > most) throw No("The file is larger than it can be. Nothing was changed.")
            val b = ByteArray(128 * 1024); var n = 0L
            while (true) { val r = i.read(b); if (r < 0) break; n += r; if (n > most) throw No("The file is larger than it can be. Nothing was changed."); put(b, r); far(if (size > 0) n.toFloat() / size else null) }
            if (size >= 0 && n != size) throw No("The line broke in the middle. Nothing was changed; try again.")
        } } finally { c.disconnect() }
    }
    private fun words(at: String, most: Long) = java.io.ByteArrayOutputStream().also { o -> read(at, most, { b, n -> o.write(b, 0, n) }) }.toString("UTF-8")
    private fun trying(quiet: Boolean = false, f: () -> Unit) = Link.aside {
        try { f() } catch (e: No) { set(if (quiet) Now() else Now("no", words = e.message!!)) }
        catch (e: IOException) { val full = generateSequence<Throwable>(e) { it.cause }.any { "ENOSPC" in it.message.orEmpty() || "No space" in it.message.orEmpty() }; set(if (quiet) Now() else Now("no", words = if (full) "Not enough room on this phone. Nothing was changed." else if (e is java.net.ProtocolException || e is java.io.EOFException) "The line broke in the middle. Nothing was changed; try again." else "GitHub cannot be reached. Is this phone online?")) }
        catch (e: Exception) { android.util.Log.w("PCInterlink", "update", e); set(if (quiet) Now() else Now("no", words = "GitHub’s answer makes no sense. Try again later.")) }
    }

    fun look(asked: Boolean = true) {
        if (now.st in setOf("looking", "loading", "asking")) return
        now = Now("looking"); Link.keep("looked", System.currentTimeMillis().toString())
        trying(!asked) {
            val v = try { Json.parseToJsonElement(words(api, 1 shl 20)) as JsonObject } catch (_: FileNotFoundException) { set(Now("newest")); return@trying } // no release yet
            val version = versionOf(v.text("tag_name").removePrefix("v")); if (version.isEmpty()) throw No("GitHub’s answer makes no sense. Try again later.")
            set(if (newer(version, mine)) Now("new", version, plain(v.text("body"))) else Now("newest"))
        }
    }
    fun load() {
        val version = now.version; if (now.st != "new") return
        now = Now("loading", version, part = 0f)
        trying {
            val sums = try { words("$files/v$version/SHA256SUMS", 64 * 1024) } catch (_: FileNotFoundException) { throw No("This release has no list of checksums. Nothing was changed.") }
            val sum = Regex("(?m)^([0-9a-f]{64}) [ *]" + Regex.escape(APK) + "$").find(sums)?.groupValues?.get(1) ?: throw No("The release has no checksum for the app. Nothing was changed.")
            val t = File(dir, "git.load"); val h = MessageDigest.getInstance("SHA-256"); var last = 0L
            try {
                try { t.outputStream().use { o -> read("$files/v$version/$APK", MOST, { b, n -> o.write(b, 0, n); h.update(b, 0, n) }) { f -> val ms = System.nanoTime() / 1_000_000; if (ms - last > 200) { last = ms; set(Now("loading", version, part = f)) } } } }
                catch (_: FileNotFoundException) { throw No("The release lacks the app. Nothing was changed.") }
                if (h.digest().hex() != sum) throw No("The file does not match its checksum. Nothing was changed.")
                if (refuse(t) == null && versionIn(t) != version) throw No("The app in the release is another version. Nothing was changed.")
                take(t, null)
            } finally { t.delete() }
        }
    }
    /** What is new, as words: no marks, no links, not endless. */
    fun plain(s: String) = s.take(6000).split('\n').map { l -> l.replace(Regex("!?\\[([^\\]]*)\\]\\([^)]*\\)"), "$1").replace(Regex("^\\s*#+\\s+"), "").replace(Regex("^\\s*[-*+]\\s+"), "• ").replace(Regex("[*_`]{1,3}|<[^>]*>"), "").filter { !it.isISOControl() }.trim() }.filter { it.isNotEmpty() }.take(20).joinToString("\n")

    // ---- the PC ----

    /** The version that waits on this PC, if it is newer. */
    fun onPc(p: String) = Link.hub?.programs?.get(p)?.second?.takeIf { on && newer(it, mine) }
    fun ask(p: String) { from = p; now = Now("loading", onPc(p) ?: ""); Link.order { if (!it.say(p, msg("app_get"))) { from = null; set(Now("no", words = "Not connected")) } } }
    /** A file for this app's own renewal is moving, has arrived, or did not come through. */
    fun heard(p: String, state: String, part: Float?, place: String, why: String) {
        when (state) {
            "moving" -> if (now.st != "asking") now = Now("loading", onPc(p) ?: "", part = part)
            "done" -> if (place == file.path) { val mineAsked = from == p; from = null; Link.aside { take(file, p, mineAsked) } }
            "failed", "cancelled" -> { from = null; now = Now("no", words = if (state == "failed") problem(why, "this phone") else "Stopped. Nothing was changed.") }
        }
    }

    // ---- is it ours, and newer? ----

    @Suppress("DEPRECATION") private fun inside(f: File) = Link.app.packageManager.getPackageArchiveInfo(f.path, PackageManager.GET_SIGNING_CERTIFICATES)
    private fun signers(i: android.content.pm.PackageInfo?) = i?.signingInfo?.apkContentsSigners?.map { MessageDigest.getInstance("SHA-256").digest(it.toByteArray()).hex() }?.toSet().orEmpty()
    private fun versionIn(f: File) = versionOf(inside(f)?.versionName)
    /** null: fit to be installed over this one. Else a word of the protocol. */
    fun refuse(f: File): String? {
        val n = inside(f) ?: return "broken"; val me = Link.app.packageManager.getPackageInfo(Link.app.packageName, PackageManager.GET_SIGNING_CERTIFICATES)
        return when { n.packageName != me.packageName -> "other"; n.longVersionCode <= me.longVersionCode -> "older"; signers(n).isEmpty() -> "broken"; signers(n) != signers(me) -> "key"; else -> null }
    }
    private fun take(f: File, pc: String?, go: Boolean = true) {
        val why = refuse(f); val v = versionIn(f)
        if (pc != null) Link.hub?.say(pc, msg("app_state", "version" to v, "state" to (why ?: "ready")))
        if (why != null) { f.delete(); return set(Now("no", v, words = when (why) {
            "key" -> KEY; "other" -> "That is another app. Nothing was changed."; "older" -> "That is no newer version. Nothing was changed."; else -> "The file is damaged. Nothing was changed." })) }
        if (f != file) { file.delete(); if (!f.renameTo(file)) throw IOException("No space") }
        Link.onMain { now = Now("ready", v); if (go && Link.screenOn) install() else if (Link.screenOn) Link.word = Word("Version $v is here", "Install") { install() } else Link.told("Version $v is here", "You can install it in the settings") }
    }
    private const val KEY = "The new version carries another signature than this app, so Android cannot put it over this one.\n\nOnce only: remove this app, take the new one from this project’s page on GitHub or with the code your PC shows, and link your PC again. Files you have received stay."

    // ---- Android ----

    fun install() {
        val c = Link.app; val v = now.version
        if (!c.packageManager.canRequestPackageInstalls()) { now = Now("allow", v); return }
        now = Now("asking", v)
        Link.aside { try {
            if (refuse(file) != null) throw IOException("changed")
            val pi = c.packageManager.packageInstaller
            val p = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL).apply { setAppPackageName(c.packageName); setSize(file.length()); if (Build.VERSION.SDK_INT >= 31) setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_REQUIRED) }
            val id = pi.createSession(p)
            pi.openSession(id).use { s ->
                s.openWrite("app", 0, file.length()).use { o -> file.inputStream().use { it.copyTo(o, 256 * 1024) }; s.fsync(o) }
                s.commit(PendingIntent.getBroadcast(c, id, Intent(c, Installed::class.java), PendingIntent.FLAG_UPDATE_CURRENT or if (Build.VERSION.SDK_INT >= 31) PendingIntent.FLAG_MUTABLE else 0).intentSender)
            }
        } catch (e: Exception) { android.util.Log.w("PCInterlink", "install", e); set(Now("no", v, words = "Android did not take it. Nothing was changed.")) } }
    }
    fun allow(c: Context) = c.startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:" + c.packageName)))
    /** Back in front: has Android been told meanwhile that this app may install? */
    fun back() { if (now.st == "allow" && Link.app.packageManager.canRequestPackageInstalls()) install() else if (now.st == "asking") now = Now("ready", now.version) }
    fun answered(i: Intent) {
        when (val k = i.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)) {
            PackageInstaller.STATUS_PENDING_USER_ACTION -> @Suppress("DEPRECATION") i.getParcelableExtra<Intent>(Intent.EXTRA_INTENT)?.let { Link.app.startActivity(it.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
            PackageInstaller.STATUS_SUCCESS -> { file.delete(); now = Now() }
            PackageInstaller.STATUS_FAILURE_ABORTED -> now = Now("ready", now.version, words = "Not installed. It stays here until you want it.")
            else -> now = Now("no", words = when (k) { PackageInstaller.STATUS_FAILURE_STORAGE -> "Not enough room on this phone. Nothing was changed."; PackageInstaller.STATUS_FAILURE_CONFLICT -> KEY; PackageInstaller.STATUS_FAILURE_INCOMPATIBLE -> "The new version does not fit this phone. Nothing was changed."; PackageInstaller.STATUS_FAILURE_BLOCKED -> "This phone does not allow it. Nothing was changed."; else -> "Android did not take it. Nothing was changed." })
        }
    }
}

class Installed : BroadcastReceiver() { override fun onReceive(c: Context, i: Intent) = Updates.answered(i) }
