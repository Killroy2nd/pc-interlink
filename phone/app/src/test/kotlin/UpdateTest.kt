// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.killroy2nd.pcinterlink.app

import android.content.Intent
import android.content.pm.*
import android.graphics.Bitmap
import android.graphics.Canvas
import androidx.activity.compose.setContent
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.unit.dp
import io.github.killroy2nd.pcinterlink.*
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows
import org.robolectric.annotation.Config as With
import org.robolectric.annotation.GraphicsMode
import org.robolectric.shadow.api.Shadow
import org.robolectric.shadows.ShadowLooper
import org.robolectric.shadows.ShadowSigningInfo
import java.io.File
import java.net.ServerSocket
import java.net.URL
import java.security.MessageDigest
import kotlin.concurrent.thread

/** The phone's update: against a pretend release page, and from a PC played by the same line code. Android's own part is a stand-in. */
@RunWith(RobolectricTestRunner::class) @GraphicsMode(GraphicsMode.Mode.NATIVE) @With(sdk = [36], qualifiers = "w411dp-h891dp-night-420dpi", application = TestApp::class, shadows = [PretendModem::class])
class UpdateTest {
    @get:Rule val r = createAndroidComposeRule<MainActivity>()
    private val out = File(System.getProperty("pictures")!!).apply { mkdirs() }
    private val files = java.util.concurrent.ConcurrentHashMap<String, ByteArray>(); private val how = java.util.concurrent.ConcurrentHashMap<String, String>()
    private fun settle() { repeat(2) { ShadowLooper.idleMainLooper(); r.mainClock.advanceTimeBy(300) }; ShadowLooper.idleMainLooper() }
    private fun shot(n: String) { settle(); val v = r.activity.window.decorView; val b = Bitmap.createBitmap(v.width, v.height, Bitmap.Config.ARGB_8888); v.draw(Canvas(b)); File(out, "$n.png").outputStream().use { b.compress(Bitmap.CompressFormat.PNG, 100, it) } }
    private fun until(what: String, f: () -> Boolean) { val end = System.currentTimeMillis() + 15000; while (!f()) { settle(); if (System.currentTimeMillis() > end) { shot("fail"); fail("$what: ${Updates.now.st} ${Updates.now.words}") }; Thread.sleep(20) } }
    private fun sees(t: String) = r.onAllNodesWithText(t, substring = true).fetchSemanticsNodes(false).isNotEmpty()
    private fun until(t: String) = until("never saw $t") { sees(t) }
    private fun tap(t: String) { settle(); r.onNode(hasText(t) and hasClickAction()).performSemanticsAction(SemanticsActions.OnClick); settle() }
    private fun says(t: String, f: () -> Unit) { f(); until(t) { Updates.now.st == "no" && t in Updates.now.words }; assertFalse("nothing left", Updates.file.exists()); assertTrue(Updates.dir.list()!!.none { it.endsWith(".load") }) }

    private fun server(): String {
        val s = ServerSocket(0, 50, java.net.InetAddress.getLoopbackAddress())
        thread(isDaemon = true) { while (true) { val c = s.accept(); thread(isDaemon = true) { c.use {
            val l = c.getInputStream().bufferedReader(); val path = l.readLine()?.split(" ")?.get(1) ?: return@use; while (!l.readLine().isNullOrEmpty()) { }
            val h = how[path]; val b = files[path]; val o = c.getOutputStream()
            fun head(k: String, n: Int, more: String = "") = o.write("HTTP/1.1 $k\r\nContent-Length: $n\r\nConnection: close\r\n$more\r\n".toByteArray())
            try { when { h != null && h.startsWith("to ") -> head("302 Found", 0, "Location: ${h.drop(3)}\r\n"); h == "limit" -> head("403 No", 0, "X-RateLimit-Reset: 1900000000\r\n"); h == "error" -> head("500 No", 0)
                b == null -> head("404 No", 0); h == "cut" -> { head("200 OK", b.size); o.write(b, 0, b.size / 2) }; else -> { head("200 OK", b.size); o.write(b) } } } catch (_: java.io.IOException) { }
        } } } }
        return "http://127.0.0.1:${s.localPort}"
    }
    private fun sha(b: ByteArray) = MessageDigest.getInstance("SHA-256").digest(b).joinToString("") { "%02x".format(it) }
    private val pm get() = r.activity.packageManager
    private fun signed(by: String) = SigningInfo().also { Shadow.extract<ShadowSigningInfo>(it).setSignatures(arrayOf(Signature(by.toByteArray()))) }
    /** What Android would read out of the file at these places. */
    private fun inside(version: String, by: String = "ours", name: String = r.activity.packageName) { for (f in listOf(File(Updates.dir, "git.load"), Updates.file)) Shadows.shadowOf(pm).setPackageArchiveInfo(f.path, PackageInfo().apply { packageName = name; versionName = version; longVersionCode = version.split('.').fold(0L) { a, x -> a * 100 + x.toLong() }; signingInfo = signed(by) }) }
    private fun page(v: String, body: String = "") { files["/latest"] = """{"tag_name": "v$v", "body": "$body"}""".toByteArray() }

    @Test fun updates() {
        val mine = Updates.mine; val next = "9" + mine.drop(1); val me = Shadows.shadowOf(pm).getInternalMutablePackageInfo(r.activity.packageName); me.signingInfo = signed("ours"); me.longVersionCode = mine.split('.').fold(0L) { a, x -> a * 100 + x.toLong() }
        // ---- whom it asks
        for ((u, ok) in listOf("https://github.com/x" to true, "https://objects.githubusercontent.com/a" to true, "http://github.com/x" to false, "https://github.com.example.org/" to false, "https://github.com@localhost/" to false, "https://examplegithubusercontent.com/" to false, "https://github.com:8443/" to false)) assertEquals(u, ok, Updates.hostOk(URL(u)))
        assertTrue(Updates.on); assertFalse("off at first", Link.pref("look", false)); val url = server(); Updates.api = "$url/latest"; Updates.files = "$url/dl"; Updates.allowed = { it.toString().startsWith("$url/") }
        // ---- a PC beside it, and the card alone on the screen
        val dir = kotlin.io.path.createTempDirectory("pc").toFile(); val down = File(dir, "Downloads").apply { mkdirs() }; val heard = java.util.concurrent.CopyOnWriteArrayList<kotlinx.serialization.json.JsonObject>()
        val pc = Hub(io.github.killroy2nd.pcinterlink.Config(File(dir, "pc"), DiskShelf(down.toPath(), dir.toPath()), "Workbench", "pc", 0), testIdentity(File(dir, "pc.store"))) { heard.add(it) }
        until("the app is ready, not one of an earlier test") { Link.hub?.cfg?.dir == r.activity.filesDir.resolve("line") }; val a = Code.parse(pc.openInvite().replace(Regex("&a=[^&]*"), "&a=127.0.0.1"))!!; Link.pairing = null
        join(a); until("words") { Link.pairing?.step == 2 }; Link.order { it.answer(true) }; until("both yes") { pc.answer(true) || Link.pairing?.step == 3 }; until("connected") { Link.pairing?.step == 3 && pc.state.peers.isNotEmpty() && Link.isOn(pc.me.fp) }
        val it_ = pc.me.fp; val phone = pc.state.peers[0].fp; Link.pairing = null; Link.word = null
        r.runOnUiThread { r.activity.setContent { CompositionLocalProvider(LocalColors provides Dark) { Column(Modifier.fillMaxSize().background(C.bg).safeDrawingPadding().padding(20.dp)) { val s = Link.state(); H("Updates"); Spacer(Modifier.height(12.dp)); UpdateCard(s, s.peers[0]) } } } }; settle()
        // ---- GitHub
        tap("Look for updates"); until("No newer version yet"); shot("70-update-none")
        for (v in listOf(mine, "0.0.9")) { page(v); tap("Look for updates"); until("nothing newer than $v") { Updates.now.st == "newest" } }
        // ---- by itself only if wanted, and then once a day
        val n = Link.prefs.getString("looked", "0"); Link.keep("looked", "0"); Link.onMain { Updates.daily() }; settle(); assertEquals("never by itself", "0", Link.prefs.getString("looked", "0")); Link.keep("look", true); page(next); Link.onMain { Updates.daily() }; until("once") { Updates.now.st == "new" }
        page(mine); Link.onMain { Updates.daily() }; settle(); assertEquals("not twice a day", "new", Updates.now.st); assertNotEquals(n, Link.prefs.getString("looked", "0")); Link.keep("look", false)
        page("1.2.3; x"); says("makes no sense") { Updates.look() }; how["/latest"] = "limit"; says("too many questions") { Updates.look() }; how["/latest"] = "error"; says("error (500)") { Updates.look() }
        how["/latest"] = "to http://10.9.0.77/x"; says("another place") { Updates.look() }; how.clear(); page(next); how["/latest"] = "cut"; says("broke in the middle") { Updates.look() }; how.clear()
        Updates.api = "http://127.0.0.1:9/x"; val was = Updates.allowed; Updates.allowed = { true }; says("cannot be reached") { Updates.look() }; Updates.allowed = was; Updates.api = "$url/latest"
        page(next, "## New\\n- **Brightness** has a button of its own\\n- Updates, [see](https://example.org)"); tap("Look for updates"); until("Version $next is there"); assertTrue(sees("• Brightness has a button of its own\n• Updates, see")); shot("71-update-new")
        val apk = ByteArray(400_000) { (it * 31).toByte() }; val at = "/dl/v$next/pc-interlink.apk"; val sums = "/dl/v$next/SHA256SUMS"
        fun again(t: String, f: () -> Unit) { Updates.look(); until("found") { Updates.now.st == "new" }; f(); says(t) { Updates.load() } }
        inside(next); again("no list of checksums") { }; files[sums] = "".toByteArray(); again("no checksum") { }; files[sums] = "${sha(apk)}  pc-interlink.apk\n".toByteArray(); again("lacks the app") { }
        files[at] = apk.copyOf().also { it[7] = 1 }; again("does not match") { }; files[at] = apk; how[at] = "cut"; again("broke in the middle") { }; how.clear()
        again("another signature") { inside(next, "theirs") }; shot("72-update-key"); again("another app") { inside(next, name = "org.example.other") }; again("no newer version") { inside("0.0.9") }; again("another version") { inside("8.0.0") }
        // ---- the whole way: first Android's own question whether this app may
        inside(next); Shadows.shadowOf(pm).setCanRequestPackageInstalls(false); Updates.look(); until("found") { Updates.now.st == "new" }; tap("Update"); until("One yes first"); assertArrayEquals(apk, Updates.file.readBytes()); shot("73-update-allow")
        tap("Open that setting"); assertEquals(android.provider.Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Shadows.shadowOf(r.activity).nextStartedActivity.action)
        Shadows.shadowOf(pm).setCanRequestPackageInstalls(true); Link.onMain { Updates.back() };         // the stand-in for Android calls back at once, without a reason; then a new start finds the file again
        until("handed to Android, and its answer comes in") { Updates.now.st == "no" }; assertTrue(org.robolectric.shadows.ShadowLog.getLogsForTag("PCInterlink").none { it.msg == "install" }); Updates.start(); until("still there") { Updates.now.st == "ready" && Updates.now.version == next }
        fun android(k: Int) = Link.onMain { Updates.answered(Intent().putExtra(PackageInstaller.EXTRA_STATUS, k).putExtra(Intent.EXTRA_INTENT, Intent("the.question"))) }
        android(PackageInstaller.STATUS_PENDING_USER_ACTION); until("Android asks") { Shadows.shadowOf(r.activity.application).nextStartedActivity?.action == "the.question" }
        android(PackageInstaller.STATUS_FAILURE_ABORTED); until("Not installed. It stays here"); shot("74-update-ready"); assertTrue(Updates.file.exists())
        android(PackageInstaller.STATUS_SUCCESS); until("clean") { Updates.now.st == "" && !Updates.file.exists() }
        // ---- from the PC
        fun has(v: String, phoneApp: String) = pc.say(phone, kotlinx.serialization.json.JsonObject(pc.hello() + ("app" to msg("x", "version" to v, "phone" to phoneApp))))
        fun states() = heard.mapNotNull { it["msg"] as? kotlinx.serialization.json.JsonObject }.filter { it.text("t") == "app_state" }.map { it.text("state") }
        until("the PC knows this app's version") { heard.any { it.toString().contains("\"own\":true") && it.toString().contains(mine) } || pc.programs[phone] != null }
        has("0.1.2", "0.1.2"); until("older than this app"); assertNull(Updates.onPc(it_)); has(next, next); until("Version $next is on Workbench"); shot("75-update-pc")
        tap("Update"); until("the PC is asked") { heard.any { (it["msg"] as? kotlinx.serialization.json.JsonObject)?.text("t") == "app_get" } }; assertEquals("loading", Updates.now.st)
        Link.onMain { Updates.heard(it_, "failed", null, "", "space") }; until("room") { Updates.now.st == "no" }
        // the file itself, as the PC's program sends it
        val f = File(Updates.dir, "x.part"); val peer = Link.state().peers[0]
        fun gives(why: String?, v: String, by: String = "ours") { heard.clear(); inside(v, by); val p = Link.shelf.beginApp(peer, "0".repeat(32)); Link.shelf.open(p)!!.use { it.add(apk); it.sync() }; val x = Link.shelf.place(p, "x.apk") { }; assertEquals(Updates.file.path, x.ref); assertNotNull(Link.shelf.placed(p, x.ref, apk.size.toLong())); Link.onMain { Updates.heard(it_, "done", null, x.ref, "") }; until("answer ${why ?: "ready"}") { states().lastOrNull() == (why ?: "ready") }; assertEquals(why == null, Updates.file.exists()) }
        gives("key", next, "theirs"); gives("older", "0.0.9"); gives(null, next); until("ready") { Updates.now.st == "ready" }; assertFalse(f.exists())
        pc.close()
    }
}
