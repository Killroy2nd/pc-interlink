// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.killroy2nd.pcinterlink.app

import android.content.Intent
import android.graphics.Bitmap
import android.graphics.Canvas
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import com.google.zxing.*
import com.google.zxing.common.HybridBinarizer
import io.github.killroy2nd.pcinterlink.*
import kotlinx.serialization.json.*
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows
import org.robolectric.annotation.Config as Setup
import org.robolectric.annotation.GraphicsMode
import org.robolectric.shadows.ShadowLooper
import java.io.File
import java.nio.file.Path
import java.security.KeyStore
import java.security.PrivateKey
import java.security.cert.X509Certificate
import kotlin.concurrent.thread

/** Runs the real app without a phone: its screens, its own TLS, and a PC played by the same line code. */
@RunWith(RobolectricTestRunner::class) @GraphicsMode(GraphicsMode.Mode.NATIVE) @Setup(sdk = [36], qualifiers = "w411dp-h891dp-night-420dpi", application = TestApp::class)
class AppTest {
    @get:Rule val r = createAndroidComposeRule<MainActivity>()
    private val out = File(System.getProperty("pictures")!!).apply { mkdirs() }

    private val seen = java.util.concurrent.CopyOnWriteArrayList<String>()
    private fun settle(ms: Long = 300) { ShadowLooper.idleMainLooper(); r.mainClock.advanceTimeBy(ms); ShadowLooper.idleMainLooper() }
    private fun stacks() = println("STATE " + Link.state() + " WORD " + Link.word?.text + " EV " + seen.takeLast(6) + " LOG " + org.robolectric.shadows.ShadowLog.getLogsForTag("PCInterlink").map { it.msg + it.throwable?.stackTraceToString()?.take(1500)?.replace("\n", "|") } + "\n" + Thread.getAllStackTraces().filter { (_, s) -> s.any { "killroy" in it.className } }.map { (t, s) -> t.name + "\n" + s.take(25).joinToString("\n") { "    $it" } }.joinToString("\n") + "\n" + Link.pairing)
    private fun shot(n: String) { settle(1500); val v = r.activity.window.decorView; val b = Bitmap.createBitmap(v.width, v.height, Bitmap.Config.ARGB_8888); v.draw(Canvas(b)); File(out, "$n.png").outputStream().use { b.compress(Bitmap.CompressFormat.PNG, 100, it) } }
    private fun sees(t: String) = r.onAllNodesWithText(t, substring = true).fetchSemanticsNodes(false).isNotEmpty()
    private fun until(t: String) { val end = System.currentTimeMillis() + 15000; while (!sees(t)) { settle(); if (System.currentTimeMillis() > end) { shot("fail"); stacks(); fail("never saw: $t") }; Thread.sleep(20) } }
    private fun until(what: String, f: () -> Boolean) { val end = System.currentTimeMillis() + 15000; while (!f()) { settle(); if (System.currentTimeMillis() > end) { shot("fail"); stacks(); fail(what) }; Thread.sleep(20) } }
    private fun tap(t: String) { settle(); r.onAllNodesWithText(t).filterToOne(hasAnyAncestor(hasClickAction()) or hasClickAction()).performSemanticsAction(androidx.compose.ui.semantics.SemanticsActions.OnClick); settle() }
    private fun top(i: Int = 0) { r.onNode(hasScrollToIndexAction()).performSemanticsAction(androidx.compose.ui.semantics.SemanticsActions.ScrollToIndex) { it(i) }; settle() }
    private fun scroll(t: String) { for (i in 0..30) { try { top(i) } catch (e: IllegalArgumentException) { break }; if (sees(t)) { settle(); return } }; shot("fail"); fail("not on this page: $t") }

    @Test fun everything() {
        r.mainClock.autoAdvance = false
        until("Your phone and your PC"); shot("01-first-start")
        // ---- a PC
        val dir = kotlin.io.path.createTempDirectory("pc").toFile(); val down = File(dir, "Downloads").apply { mkdirs() }
        val events = java.util.concurrent.LinkedBlockingQueue<kotlinx.serialization.json.JsonObject>()
        val pc = Hub(io.github.killroy2nd.pcinterlink.Config(File(dir, "pc"), DiskShelf(down.toPath(), dir.toPath()), "Workbench", "pc", 0), testIdentity(File(dir, "pc.store"))) { events.add(it); seen.add(it.toString()) }
        fun code() = Code.parse(pc.openInvite().replace(Regex("&a=[^&]*"), "&a=127.0.0.1"))!!
        // ---- the words differ, then not
        join(code()); until("Same words on both?"); shot("02-words"); tap("No, start over");  until("You said the words differ"); shot("03-words-differ"); assertTrue(pc.state.peers.isEmpty())
        until("free again") { Link.pairing?.busy == false }
        join(code()); until("Same words on both?"); tap("Yes, the same"); until("Now say yes on the PC too"); until("pc answers") { pc.answer(true) || Link.pairing?.step == 3 }
        until("What do you call them?"); shot("04-names"); tap("Done, connect them"); settle(); Link.onMain { Link.pairing = null }
        until("Connected"); until("Send a file"); shot("05-home")
        val me = pc.state.peers[0].fp; val it_ = pc.me.fp
        // ---- from the PC to the phone, through Android's own folder for downloads
        val f = File(dir, "shelf-plan.pdf").apply { writeBytes(random(300_000)) }; pc.send(me, f.path); until("shelf-plan.pdf went to Download / Workbench")
        val got = Link.state().past.last(); assertTrue(got.ok); assertArrayEquals(f.readBytes(), r.activity.contentResolver.openInputStream(android.net.Uri.parse(got.place))!!.use { it.readBytes() })
        // ---- shared by another app: copied first
        val g = File(r.activity.filesDir, "outgoing/x/harbour-walk.jpg").apply { parentFile!!.mkdirs(); writeBytes(random(2_000_000)) }; Link.order { it.send(it_, g.path) }
        until("arrived on the PC") { File(down, "${pc.state.peers[0].name}/harbour-walk.jpg").let { it.exists() && it.length() == 2_000_000L } }; until("is on Workbench"); Link.word = null
        tap("Files"); until("shelf-plan.pdf"); shot("06-files"); tap("Received"); until("only received") { !sees("harbour-walk.jpg") }; tap("All")
        // ---- names from both sides, hours, battery, copied text
        pc.rename(me, "Pocket"); until("renamed from the PC") { Link.state().name == "Pocket" }; pc.setMe("Desk"); until("pc renamed itself") { Link.state().peers[0].name == "Desk" }; pc.setMe("Workbench")
        tap("Home"); scroll("This phone"); shot("07-home-below"); pc.say(me, msg("clip", "text" to "the words that were copied")); until("Copied text from Workbench"); top(); shot("08-copied-text"); tap("Put into clipboard")
        assertEquals("the words that were copied", r.activity.getSystemService(android.content.ClipboardManager::class.java).primaryClip!!.getItemAt(0).text.toString()); events.clear()
        tap("Send copied text"); until("pc has the text") { events.any { it.text("ev") == "clip" && it.text("text") == "the words that were copied" } }
        pc.say(me, msg("ring", "on" to true)); until("Here I am!"); shot("09-ringing"); tap("Stop ringing"); until("quiet") { !Link.ringing }
        pc.say(me, msg("ring", "on" to true)); until("Here I am!"); pc.say(me, msg("ring", "on" to false)); until("quiet from there") { !Link.ringing }
        // ---- the other pages
        tap("Settings"); until("My devices"); Link.word = null; shot("10-settings"); r.onNodeWithContentDescription("Rename Workbench").performClick(); settle(); shot("11-rename"); r.onNode(hasSetTextAction()).performTextReplacement("Bench"); tap("Save"); until("new name on the PC") { pc.state.name == "Bench" }; pc.setMe("Workbench")
        scroll("Like the phone"); shot("12-settings-below"); tap("Light"); tap("Home"); top(); shot("13-home-light"); tap("Settings"); scroll("Like the phone"); tap("Dark")
        tap("Messages"); until("Notifications"); shot("14-messages")
        tap("Workbench"); until("Connection"); shot("15-connection"); scroll("For one hour"); tap("For one hour"); until("hour on both") { pc.state.peers[0].keep == "hour" }
        scroll("Turn off now"); tap("Turn off now"); top(); until("You turned the line off"); shot("16-turned-off"); tap("Turn on again"); until("on again") { Link.isOn(it_) && pc.isOn(me) }
        // ---- the remote
        fun may(c: Boolean, p: Boolean) = pc.say(me, JsonObject(msg("hello", "name" to "Workbench", "kind" to "pc") + ("may" to msg("x", "control" to c, "power" to p))))
        fun told_(t: String) = events.mapNotNull { it["msg"] as? JsonObject }.filter { it.text("t") == t }
        fun is_(t: String, vararg v: Pair<String, Any?>) = pc.say(me, msg(t, *v))
        tap("Home"); tap("Remote"); until("Workbench has switched this off"); shot("19-remote-off"); tap("Power"); until("Not allowed yet"); may(true, true); until("Turn off"); shot("20-power")
        events.clear(); tap("Lock"); until("lock at once") { told_("power").map { it.text("do") } == listOf("lock") }; is_("power_is", "do" to "lock", "state" to "done"); until("Workbench is locked"); Link.word = null
        tap("Turn off"); until("Turn off Workbench?"); shot("21-power-ask"); assertEquals(1, told_("power").size); tap("Cancel"); until("asked nothing") { !sees("Turn off Workbench?") }; assertEquals(1, told_("power").size)
        tap("Restart"); until("Restart Workbench?"); r.onAllNodesWithText("Restart").onLast().performSemanticsAction(androidx.compose.ui.semantics.SemanticsActions.OnClick); until("asked for it") { told_("power").last().text("do") == "restart" }
        is_("power_is", "do" to "restart", "state" to "counting", "left" to 5); until("Workbench restarts in"); shot("22-undo"); tap("Undo"); until("undo sent") { told_("power_undo").size == 1 }; is_("power_is", "do" to "restart", "state" to "undone"); until("Undone. Workbench stays on"); Link.word = null
        tap("Media"); until("looks") { told_("media_look").lastOrNull()?.yes("on") == true }; is_("media_is", "players" to JsonArray(emptyList()), "vol" to 60); until("Nothing plays on Workbench"); shot("23-media-nothing")
        is_("media_is", "players" to JsonArray(listOf(msg("x", "id" to "a", "app" to "Music", "state" to "playing", "title" to "Slow River", "artist" to "The Harbour Lights", "next" to true, "prev" to true), msg("x", "id" to "b", "app" to "Videos", "state" to "paused", "title" to "Holiday", "next" to false))), "vol" to 60); until("Slow River"); shot("24-media")
        fun press(d: String) { r.onNodeWithContentDescription(d).performSemanticsAction(androidx.compose.ui.semantics.SemanticsActions.OnClick); settle() }
        press("Pause"); press("Next"); until("both heard") { told_("media").map { it.text("do") + it.text("id") } == listOf("togglea", "nexta") }
        r.onNodeWithContentDescription("Volume of Workbench").performSemanticsAction(androidx.compose.ui.semantics.SemanticsActions.SetProgress) { it(25f) }; until("volume") { told_("media").last().count("vol") == 25L }
        tap("Touchpad"); until("Slide to move"); until("looks no more") { told_("media_look").last().yes("on") == false }; shot("25-touchpad"); val pad = r.onNodeWithContentDescription("Touchpad")
        pad.performTouchInput { down(center); repeat(10) { moveBy(androidx.compose.ui.geometry.Offset(20f, 10f), 16) }; up() }; until("moved") { told_("move").sumOf { it["x"]!!.jsonPrimitive.double } > 50 }; assertTrue(told_("press").isEmpty() && told_("click").isEmpty())
        pad.performTouchInput { down(center); advanceEventTime(60); up() }; settle(600); until("one click") { told_("press").map { it.yes("on") } == listOf(true, false) }
        pad.performTouchInput { down(0, center); down(1, center + androidx.compose.ui.geometry.Offset(150f, 0f)); advanceEventTime(60); up(0); up(1) }; until("right click") { told_("click").map { it.text("b") } == listOf("right") }
        val moves = told_("move").size; pad.performTouchInput { down(0, center); down(1, center + androidx.compose.ui.geometry.Offset(150f, 0f)); repeat(10) { updatePointerBy(0, androidx.compose.ui.geometry.Offset(0f, -15f)); updatePointerBy(1, androidx.compose.ui.geometry.Offset(0f, -15f)); move(16) }; up(0); up(1) }; until("scrolled") { told_("scroll").let { l -> l.sumOf { it["y"]!!.jsonPrimitive.double } > 30 && l.last().yes("end") } }; assertEquals(moves, told_("move").size)
        is_("remote_is", "state" to "asking"); until("Workbench asks you something"); shot("26-pc-asks"); is_("remote_is", "state" to "ready"); until("yes") { !sees("asks you something") }
        tap("Keys"); until("Type here, it appears on Workbench"); r.onNode(hasSetTextAction()).performTextReplacement("Hello"); r.onNode(hasSetTextAction()).performTextReplacement("Help"); until("typed") { told_("type").joinToString("") { it.text("text") } == "Hello\b\bp" }
        press("Ctrl"); shot("27-keys"); r.onNode(hasSetTextAction()).performTextReplacement("Helpc"); until("ctrl c") { told_("key").lastOrNull()?.let { it.text("k") == "c" && it["with"].toString() == "[\"Ctrl\"]" } == true }; press("Left"); until("alone") { told_("key").last().let { it.text("k") == "Left" && it["with"].toString() == "[]" } }
        may(false, false); until("Workbench has switched this off"); tap("Workbench"); until("How long should it stay on?"); assertFalse(sees("put the line to sleep"))
        // ---- the PC goes away; a file waits and goes later
        val store = File(dir, "pc.store"); val port = pc.port; pc.close(); until("gone") { !Link.isOn(it_) }; Link.order { it.send(it_, g.path) }; until("waits") { Link.state().outs.size == 1 }; until("cannot be reached"); until("1 file waits"); shot("17-trouble"); tap("Reconnect")
        val pc2 = Hub(io.github.killroy2nd.pcinterlink.Config(File(dir, "pc"), DiskShelf(down.toPath(), dir.toPath()), "Workbench", "pc", port), testIdentity(store)) { events.add(it) }
        Link.order { it.found(tagOf(it_), listOf(java.net.InetSocketAddress("127.0.0.1", pc2.port))) }; until("back, and the file too") { File(down, "Pocket/harbour-walk (1).jpg").exists() || File(down, "Pocket/harbour-walk.jpg").exists() }
        // ---- removed on the PC: said honestly
        pc2.forget(me); until("does not know this phone any more"); shot("18-removed"); pc2.close()
    }
}

class CodeTest {
    /** The code as the PC's window draws it, read by the app's own reader. */
    @Test fun readsTheCodeOfThePc() {
        val l = File(javaClass.getResource("/qr.txt")!!.file).readLines(); val rows = l.drop(1); val k = 6; val n = (rows.size + 8) * k
        val y = ByteArray(n * n) { i -> val a = i / n / k - 4; val b = i % n / k - 4; if (rows.getOrNull(a)?.getOrNull(b) == '#') 16 else -21 }
        val t = MultiFormatReader().decode(BinaryBitmap(HybridBinarizer(PlanarYUVLuminanceSource(y, n, n, 0, 0, n, n, false)))).text
        assertEquals(l[0], t); assertNotNull(Code.parse(t))
    }
}

fun testIdentity(f: File): Identity {
    if (!f.exists()) { val p = ProcessBuilder(System.getProperty("java.home") + "/bin/keytool", "-genkeypair", "-alias", "me", "-keyalg", "EC", "-groupname", "secp256r1", "-validity", "36500", "-dname", "CN=pcinterlink", "-keystore", f.path, "-storetype", "PKCS12", "-storepass", "only-for-tests").redirectErrorStream(true).start(); p.inputStream.readBytes(); check(p.waitFor() == 0) }
    val k = KeyStore.getInstance("PKCS12").apply { f.inputStream().use { load(it, "only-for-tests".toCharArray()) } }
    return Identity(k.getCertificate("me") as X509Certificate, k.getKey("me", "only-for-tests".toCharArray()) as PrivateKey)
}
class TestApp : android.app.Application() { override fun onCreate() { super.onCreate(); org.robolectric.Robolectric.buildContentProvider(PretendMedia::class.java).create("media"); Link.identity = { testIdentity(File(filesDir, "me.store")) }; Link.start(this) } }

/** Behaves like Android's own list of files: unfinished ones are marked, a taken name gets a number. */
class PretendMedia : android.content.ContentProvider() {
    private class F(val disk: File, var v: android.content.ContentValues)
    private val all = java.util.concurrent.ConcurrentHashMap<Long, F>(); private val n = java.util.concurrent.atomic.AtomicLong()
    private fun f(u: android.net.Uri) = all[android.content.ContentUris.parseId(u)]
    override fun onCreate() = true
    override fun getType(u: android.net.Uri) = f(u)?.v?.getAsString("mime_type")
    override fun insert(u: android.net.Uri, v: android.content.ContentValues?): android.net.Uri { val id = n.incrementAndGet(); all[id] = F(File.createTempFile("media", null), android.content.ContentValues(v)); return android.content.ContentUris.withAppendedId(u, id) }
    override fun update(u: android.net.Uri, v: android.content.ContentValues?, w: String?, a: Array<String>?): Int { val f = f(u) ?: return 0; f.v.putAll(v)
        val name = f.v.getAsString("_display_name"); val same = { x: String -> all.values.any { it !== f && it.v.getAsString("_display_name") == x && it.v.getAsString("relative_path") == f.v.getAsString("relative_path") } }
        f.v.put("_display_name", generateSequence(1) { it + 1 }.map { Names.nth(name, it) }.first { !same(it) }); return 1 }
    override fun delete(u: android.net.Uri, w: String?, a: Array<String>?) = if (all.remove(android.content.ContentUris.parseId(u)) != null) 1 else 0
    override fun query(u: android.net.Uri, p: Array<String>?, w: String?, a: Array<String>?, o: String?) = android.database.MatrixCursor(arrayOf("_display_name", "_size", "date_modified", "relative_path", "is_pending")).apply { f(u)?.let { addRow(arrayOf<Any>(it.v.getAsString("_display_name"), it.disk.length(), 1L, it.v.getAsString("relative_path") + "/", it.v.getAsInteger("is_pending"))) } }
    override fun openFile(u: android.net.Uri, m: String): android.os.ParcelFileDescriptor = android.os.ParcelFileDescriptor.open((f(u) ?: throw java.io.FileNotFoundException()).disk, android.os.ParcelFileDescriptor.parseMode(m))
}
