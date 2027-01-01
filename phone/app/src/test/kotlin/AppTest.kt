// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.killroy2nd.pcinterlink.app

import android.content.Intent
import android.graphics.Bitmap
import android.graphics.Canvas
import androidx.compose.ui.semantics.getOrNull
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
import org.robolectric.annotation.Config as With
import org.robolectric.annotation.GraphicsMode
import org.robolectric.shadows.ShadowLooper
import java.io.File
import java.nio.file.Path
import java.security.KeyStore
import java.security.PrivateKey
import java.security.cert.X509Certificate
import kotlin.concurrent.thread

/** Runs the real app without a phone: its screens, its own TLS, and a PC played by the same line code. */
@RunWith(RobolectricTestRunner::class) @GraphicsMode(GraphicsMode.Mode.NATIVE) @With(sdk = [36], qualifiers = "w411dp-h891dp-night-420dpi", application = TestApp::class, shadows = [PretendModem::class])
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

    /** Out to Android and back, with what the user did there. */
    private fun there(what: () -> Unit = {}) { val s = r.activityRule.scenario; s.moveToState(androidx.lifecycle.Lifecycle.State.CREATED); what(); s.moveToState(androidx.lifecycle.Lifecycle.State.RESUMED); settle() }
    private fun listener(on: Boolean) { android.provider.Settings.Secure.putString(r.activity.contentResolver, "enabled_notification_listeners", if (on) r.activity.packageName + "/Notes" else "") }
    private fun gone() = Shadows.shadowOf(r.activity).nextStartedActivity?.action
    /** Android's answer to the question on the screen. */
    private fun answer(yes: Boolean) { val a = Shadows.shadowOf(r.activity); val q = a.lastRequestedPermission; val app = Shadows.shadowOf(r.activity.application); if (yes) app.grantPermissions(*q.requestedPermissions) else app.denyPermissions(*q.requestedPermissions)
        org.robolectric.util.ReflectionHelpers.setField(android.app.Activity::class.java, r.activity, "mHasCurrentPermissionsRequest", false) // Android does this itself
        r.activity.onRequestPermissionsResult(q.requestCode, q.requestedPermissions, IntArray(q.requestedPermissions.size) { if (yes) 0 else -1 }); while (gone() != null) { }; settle() }

    /** The guided setup after the first PC: every page, refused and allowed, later, and closed in the middle. */
    private fun setup() {
        val app = Shadows.shadowOf(r.activity.application); val sms = arrayOf(android.Manifest.permission.READ_SMS, android.Manifest.permission.SEND_SMS); val nm = Shadows.shadowOf(r.activity.getSystemService(android.app.NotificationManager::class.java))
        app.denyPermissions(*sms); nm.setNotificationsEnabled(false); while (gone() != null) { }; tap("Done, connect them")
        // 1. word about files: no, then yes in Android's settings; the tick comes by itself
        until("Hear when a file arrives"); shot("40-setup-files"); tap("Allow it"); answer(false); until("Your phone said no"); tap("Open its settings"); assertEquals(android.provider.Settings.ACTION_APP_NOTIFICATION_SETTINGS, gone())
        there { nm.setNotificationsEnabled(true) }; until("Your phone tells you about files"); shot("41-setup-tick"); tap("Next")
        // 2. awake
        until("Stay connected while the screen is off"); shot("42-setup-awake"); tap("Let it stay awake"); assertEquals(android.provider.Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, gone()); there(); until("Let it stay awake")
        // the app is closed in the middle: the same page again
        r.activityRule.scenario.recreate(); settle(); until("Stay connected while the screen is off")
        val power = Shadows.shadowOf(r.activity.getSystemService(android.os.PowerManager::class.java)); there { power.setIgnoringBatteryOptimizations(r.activity.packageName, true) }; until("The line stays on"); tap("Next")
        // 3. notifications: Android blocks them, the way around comes at once
        until("See this phone’s notifications"); shot("43-setup-notifications"); tap("Turn on notifications"); assertEquals(android.provider.Settings.ACTION_NOTIFICATION_LISTENER_DETAIL_SETTINGS, gone()); there()
        until("Notifications are still off"); until("Allow restricted settings"); shot("44-blocked"); r.onNode(hasScrollAction()).performTouchInput { swipeUp() }; shot("45-blocked-below")
        tap("Open App info"); assertEquals(android.provider.Settings.ACTION_APPLICATION_DETAILS_SETTINGS, gone()); there(); until("Notifications are still off"); tap("Try again"); assertEquals(android.provider.Settings.ACTION_NOTIFICATION_LISTENER_DETAIL_SETTINGS, gone())
        there { listener(true) }; until("Notifications are on"); assertNull(Setup.blocked); assertTrue(Link.pref("notes", false)); tap("Next")
        // 4. text messages: refused, later
        until("Read and answer text messages"); shot("46-setup-texts"); tap("Turn on text messages"); answer(false); until("Text messages are still off"); shot("47-blocked-texts"); tap("Later"); until("Read and answer text messages"); assertFalse(Link.pref("texts", false)); tap("Later")
        until("This phone is set up"); until("press “Turn on”"); shot("48-setup-end"); tap("Done"); until("Send a file"); assertNull(Setup.now())
        r.activityRule.scenario.recreate(); settle(); until("Send a file")
        // ---- turned off again in Android's own settings: said where the switch is
        there { listener(false) }; tap("Messages"); until("Android keeps the notifications off"); shot("49-taken-back"); tap("Show me how"); until("Notifications are still off"); there { listener(true) }; until("by itself") { Setup.blocked == null }; until("Only from the apps below")
        // the switch itself leads there too; "later" means off, also if Android allows it some day
        there { listener(false) }; until("Blocked by Android"); r.onNode(hasText("Blocked by Android") and isOn()).assertExists(); tap("Notifications"); until("switched off") { !Link.pref("notes", false) }; assertFalse(sees("Blocked by Android")); tap("Notifications"); gone(); there(); until("Notifications are still off"); tap("Later"); until("What may your devices show"); assertFalse(sees("Android keeps")); there { listener(true) }; assertFalse(Setup.done("notes")); listener(false)
        tap("Text messages"); answer(false); until("Text messages are still off"); tap("Try again"); answer(true); until("With names from my contacts"); tap("Text messages"); until("off") { !Texts.on() }
        // again from the settings
        tap("Settings"); scroll("${Link.app.getString(R.string.app_name)} ${Link.app.getString(R.string.version)}. Free, and open to everyone (GPL 3.0 or later). No account, no adverts. Your data only travels between your own devices."); scroll("Set up this phone"); tap("Set up this phone"); until("Your phone tells you about files"); tap("Next"); until("The line stays on"); tap("Next"); until("See this phone’s notifications"); tap("Later"); until("Read and answer text messages"); tap("Later"); until("This phone is set up"); assertFalse(sees("press “Turn on”")); tap("Done"); until("My devices")
        tap("Home"); top(); Link.word = null; power.setIgnoringBatteryOptimizations(r.activity.packageName, false); Link.touch()
    }

    @Test fun everything() {
        r.mainClock.autoAdvance = false
        until("Your phone and your PC"); shot("01-first-start")
        // ---- a PC
        val dir = kotlin.io.path.createTempDirectory("pc").toFile(); val down = File(dir, "Downloads").apply { mkdirs() }
        val events = java.util.concurrent.LinkedBlockingQueue<kotlinx.serialization.json.JsonObject>()
        val pc = Hub(io.github.killroy2nd.pcinterlink.Config(File(dir, "pc"), DiskShelf(down.toPath(), dir.toPath()), "Workbench", "pc", 0), testIdentity(File(dir, "pc.store"))) { events.add(it); seen.add(it.toString()) }
        fun code() = Code.parse(pc.openInvite().replace(Regex("&a=[^&]*"), "&a=127.0.0.1"))!!
        until("the line of this test, not of an earlier one") { Link.hub?.cfg?.dir == r.activity.filesDir.resolve("line") }
        // ---- the words differ, then not
        join(code()); until("Same words on both?"); shot("02-words"); tap("No, start over");  until("You said the words differ"); shot("03-words-differ"); assertTrue(pc.state.peers.isEmpty())
        until("free again") { Link.pairing?.busy == false }
        join(code()); until("Same words on both?"); tap("Yes, the same"); until("Now say yes on the PC too"); until("pc answers") { pc.answer(true) || Link.pairing?.step == 3 }
        until("What do you call them?"); shot("04-names"); setup()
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
        tap("Notifications"); until("the switch is kept") { Link.prefs.getBoolean("notes", false) }; Link.keep("notes", false); Link.word = null
        tap("Settings"); scroll("Tell me when a file arrives"); tap("Tell me when a file arrives"); until("kept too") { !Link.prefs.getBoolean("tell", true) }; tap("Tell me when a file arrives"); until("and on again") { Link.prefs.getBoolean("tell", false) }; tap("Messages")
        tap("Workbench"); until("Connection"); shot("15-connection"); scroll("For one hour"); tap("For one hour"); until("hour on both") { pc.state.peers[0].keep == "hour" }
        scroll("Turn off now"); tap("Turn off now"); top(); until("You turned the line off"); shot("16-turned-off"); tap("Turn on again"); until("on again") { Link.isOn(it_) && pc.isOn(me) }
        // ---- text messages, with pretend ones in Android's own list
        // words from a program on the PC
        run {
            val nm = r.activity.getSystemService(android.app.NotificationManager::class.java); val shown = { Shadows.shadowOf(nm).allNotifications.filter { it.channelId == "pc" } }
            fun done(id: String) = events.mapNotNull { it["msg"] as? JsonObject }.lastOrNull { it.text("t") == "notice_done" && it.text("id") == id }?.text("state")
            pc.say(me, msg("notice", "id" to "n0", "title" to "Print is\nready", "text" to "y".repeat(900))); until("shown") { done("n0") == "shown" }
            val n = shown().single().extras; assertEquals("Print is ready", n.getCharSequence("android.title").toString()); assertEquals(400, n.getCharSequence("android.text")!!.length)
            pc.say(me, msg("notice", "id" to "e", "title" to " ")); repeat(7) { pc.say(me, msg("notice", "id" to "m$it", "title" to "again $it")) }; until("held back") { done("m6") != null }
            assertEquals(listOf("shown", "shown", "shown", "shown", "shown", "many", "many"), (0..6).map { done("m$it") }); assertEquals(6, shown().size); assertNotEquals("shown", done("e"))
            Shadows.shadowOf(nm).setNotificationsEnabled(false); pc.say(me, msg("notice", "id" to "q", "title" to "silent")); until("silenced") { done("q") == "off" }; Shadows.shadowOf(nm).setNotificationsEnabled(true); nm.cancelAll()
        }
        val me_ = Shadows.shadowOf(r.activity.application); fun heard(t: String) = events.mapNotNull { it["msg"] as? JsonObject }.filter { it.text("t") == t }
        fun want(t: Boolean) = pc.say(me, JsonObject(msg("hello", "name" to "Workbench", "kind" to "pc") + ("want" to msg("x", "texts" to t))))
        PretendSms.add("7", "+15550101", 1, "Did you find the long ladder?", 1000); PretendSms.add("7", "+15550101", 2, "Yes, behind the shed.", 2000); PretendSms.add("8", "PARCELS", 1, "Your code is 4711", 3000); PretendSms.add("7", "+15550101", 1, "Great! Saturday?", 4000)
        events.clear(); want(true); until("says off") { heard("texts").lastOrNull()?.text("state") == "off" }; assertFalse(heard("texts").toString().contains("ladder"))
        pc.say(me, msg("texts_open", "id" to "7")); pc.say(me, msg("text_send", "ref" to "evil", "id" to "7", "text" to "no")); until("refused") { heard("text_sent").any { it.text("why") == "off" } }; assertTrue(heard("talk").isEmpty())
        tap("Home"); tap("Messages"); until("Text messages"); shot("28-texts-off"); tap("Text messages"); until("list") { heard("texts").last().text("state") == "ready" }
        val l = heard("texts").last()["list"]!!.jsonArray.map { it.jsonObject }; assertEquals(listOf("7", "8"), l.map { it.text("id") }); assertEquals("+15550101", l[0].text("who")); assertTrue(l[0].yes("answer") && !l[1].yes("answer")); until("With names from my contacts"); shot("29-texts-on")
        me_.grantPermissions(android.Manifest.permission.READ_CONTACTS); tap("With names from my contacts"); until("name") { heard("texts").last()["list"]!!.jsonArray[0].jsonObject.text("who") == "Ines" }
        pc.say(me, msg("texts_open", "id" to "7")); until("talk") { heard("talk").isNotEmpty() }; assertEquals(listOf("Did you find the long ladder?", "Yes, behind the shed.", "Great! Saturday?"), heard("talk").last()["list"]!!.jsonArray.map { it.jsonObject.text("text") })
        fun last() = Shadows.shadowOf(r.activity.getSystemService(android.telephony.SmsManager::class.java)).lastSentMultipartTextMessageParams
        pc.say(me, msg("text_send", "ref" to "r1", "id" to "7", "text" to "Saturday is fine")); until("handed to Android") { last() != null }; assertEquals("+15550101", last().destinationAddress); assertEquals("Saturday is fine", last().parts.joinToString(""))
        last().sentIntents.forEach { it.send(android.app.Activity.RESULT_OK) }; until("sent") { heard("text_sent").any { it.text("ref") == "r1" && it.text("state") == "sent" } }
        val before = last(); pc.say(me, msg("text_send", "ref" to "r1", "id" to "7", "text" to "Saturday is fine")); pc.say(me, msg("text_send", "ref" to "r2", "id" to "8", "text" to "hello")); pc.say(me, msg("text_send", "ref" to "r3", "id" to "99", "text" to "hello")); until("nobody there") { heard("text_sent").count { it.text("why") == "nobody" } == 2 }; assertSame(before, last())
        repeat(25) { pc.say(me, msg("text_send", "ref" to "m$it", "id" to "7", "text" to "again")) }; until("held back") { heard("text_sent").count { it.text("why") == "many" } == 6 }
        PretendSms.add("8", "PARCELS", 1, "It is at the door", 9000); r.activity.contentResolver.notifyChange(android.net.Uri.parse("content://sms"), null); settle(); ShadowLooper.idleMainLooper(500, java.util.concurrent.TimeUnit.MILLISECONDS); until("new one") { heard("texts").last()["list"]!!.jsonArray[0].jsonObject.text("last") == "It is at the door" }
        tap("Text messages"); until("off again") { heard("texts").last().text("state") == "off" }; want(false); settle(); Link.word = null; tap("Home")
        // ---- every switch there is: does it do what it says, and is it still so after a restart?
        fun hello(notes: Boolean, texts: Boolean) = pc.say(me, JsonObject(msg("hello", "name" to "Workbench", "kind" to "pc") + ("want" to JsonObject(mapOf("notes" to json(notes), "texts" to json(texts))))))
        fun restart() { val old = Link.hub!!; old.close(); Link.start(r.activity.application); until("started anew") { Link.hub !== old } ; Link.touch(); settle() }
        fun disk(k: String) = File(r.activity.applicationInfo.dataDir, "shared_prefs/look.xml").readText().let { x -> Regex("<(\\w+) name=\"$k\"(?: value=\"(\\w+)\" />|>(.*?)</\\1>)", RegexOption.DOT_MATCHES_ALL).find(x)?.let { it.groupValues[2] + it.groupValues[3].replace(Regex("\\s|</?string>"), "") } }
        fun switches(): Map<String, Boolean> { val o = LinkedHashMap<String, Boolean>()
            for (page in listOf("Home", "Files", "Messages", "Settings")) { tap(page); for (i in 0..40) { try { top(i) } catch (e: IllegalArgumentException) { break }
                r.onAllNodes(SemanticsMatcher.keyIsDefined(androidx.compose.ui.semantics.SemanticsProperties.ToggleableState)).fetchSemanticsNodes(false).forEach { n -> o[r.onAllNodes(hasText("", true) and hasAnyAncestor(SemanticsMatcher("this one") { it.id == n.id }) or SemanticsMatcher("itself") { it.id == n.id }, false).fetchSemanticsNodes(false).firstNotNullOf { it.config.getOrNull(androidx.compose.ui.semantics.SemanticsProperties.Text)?.first()?.text }] = n.config[androidx.compose.ui.semantics.SemanticsProperties.ToggleableState] == androidx.compose.ui.state.ToggleableState.On } } }
            return o }
        android.provider.Settings.Secure.putString(r.activity.contentResolver, "enabled_notification_listeners", r.activity.packageName + "/Notes")
        val notes = org.robolectric.Robolectric.buildService(Notes::class.java).create().get(); notes.onListenerConnected()
        fun post(app: String, id: Int, title: String) { Shadows.shadowOf(notes).addActiveNotification(@Suppress("DEPRECATION") android.service.notification.StatusBarNotification(app, app, id, null, 10_001, 1, 0, android.app.Notification.Builder(r.activity, "line").setSmallIcon(android.R.drawable.ic_menu_add).setContentTitle(title).setContentText("Hello").build(), android.os.Process.myUserHandle(), System.currentTimeMillis())); notes.onNotificationPosted(notes.activeNotifications.first { it.id == id }) }
        fun got() = heard("note").map { it.text("title") }
        fun seen_() = LinkedHashMap<String, String>().also { m -> events.mapNotNull { it["msg"] as? JsonObject }.forEach { x -> if (x.text("t") == "note") m[x.text("id")] = x.text("title") else if (x.text("t") == "note_gone") m.remove(x.text("id")) } }.values.toList()
        hello(true, true); settle(); events.clear(); Link.word = null
        post("org.example.post", 1, "Card one"); settle(); assertTrue("sent although switched off", got().isEmpty())
        tap("Messages"); scroll("Notifications"); tap("Notifications"); until("what is there") { seen_() == listOf("Card one") }; until("Apps"); scroll("Post"); shot("30-notifications-on")
        post("org.example.chat", 2, "Chat two"); until("a new one") { seen_().size == 2 }; assertFalse(heard("note").last().yes("old")); scroll("Chat")
        tap("Chat"); until("one app turned off: taken back") { seen_() == listOf("Card one") }; post("org.example.chat", 3, "Chat three"); settle(); assertEquals(listOf("Card one"), seen_())
        restart(); until("line") { Link.isOn(it_) && pc.isOn(me) }; events.clear(); hello(true, true); until("again after the break") { seen_() == listOf("Card one") }; assertTrue("would pop up again", heard("note").all { it.yes("old") })
        assertEquals("org.example.chat", disk("quiet")); tap("Messages"); scroll("Chat"); tap("Chat"); until("turned on again") { seen_().toSet() == setOf("Card one", "Chat two", "Chat three") }
        tap("Chat"); scroll("Notifications"); tap("Notifications"); until("all taken back") { seen_().isEmpty() }; post("org.example.post", 4, "Card four"); settle(); assertTrue(seen_().isEmpty()); tap("Notifications"); until("on") { "Card four" in seen_() }
        // all of them, whatever they are called
        val all = switches(); println("SWITCHES $all"); assertEquals("a new switch: add what it promises to this test", setOf("Text messages", "Notifications", "Post", "Chat", "Tell me when a file arrives", "Look once a day"), all.keys); Updates.api = "http://127.0.0.1:9/" // never the real page
        tap("Messages"); tap("Text messages"); until("With names from my contacts"); val before_ = Link.pref("names", false); tap("With names from my contacts"); until("flipped") { Link.pref("names", false) != before_ }
        for ((k, v) in all) if (k != "Text messages") { tap(if (k.startsWith("Tell") || k.startsWith("Look")) "Settings" else "Messages"); scroll(k); tap(k); if (k == "Notifications") { assertEquals("$v", disk("notes").let { "${it != "true"}" }); tap(k) } }
        tap("Settings"); scroll("Like the phone"); tap("Light"); tap("Connection".let { "Workbench" }.let { "Remote" }); until("Touchpad"); tap("Workbench"); until("Always"); for (k in listOf("For one hour", "Until I leave home", "For one hour", "Always")) { scroll(k); tap(k) }; until("the last choice, on both") { pc.state.peers[0].keep == "always" && Link.state().peers[0].keep == "always" }
        val now_ = switches(); val disk_ = listOf("texts", "names", "notes", "quiet", "tell", "theme").associateWith(::disk); println("DISK $disk_")
        restart(); until("line") { Link.isOn(it_) }; assertEquals(now_, switches()); assertEquals("always", Link.state().peers[0].keep)
        assertEquals(mapOf("texts" to "true", "names" to "${!before_}", "notes" to "true", "tell" to "false", "theme" to "light"), disk_ - "quiet"); assertTrue(all.keys.filter { it != "Notifications" }.all { all[it] != now_[it] })
        tap("Home"); settle(1500); val px = r.activity.window.decorView.let { v -> Bitmap.createBitmap(v.width, v.height, Bitmap.Config.ARGB_8888).also { v.draw(Canvas(it)) }.getPixel(8, v.height / 2) }; assertTrue("light after a restart", android.graphics.Color.red(px) > 200)
        // no word about files while that is off
        Link.word = null; pc.send(me, File(dir, "quiet.txt").apply { writeText("x") }.path); until("arrived") { Link.state().past.any { it.name == "quiet.txt" && it.ok } }; settle(); assertNull(Link.word)
        tap("Settings"); scroll("Tell me when a file arrives"); tap("Tell me when a file arrives"); pc.send(me, File(dir, "loud.txt").apply { writeText("x") }.path); until("loud.txt went to"); Link.word = null
        // the phone is restarted: a line that was on comes back, one that was off stays off
        val sys = Shadows.shadowOf(r.activity.application); val boot = Intent(Intent.ACTION_BOOT_COMPLETED).setPackage(r.activity.packageName); assertEquals(1, r.activity.packageManager.queryBroadcastReceivers(boot, 0).size)
        sys.clearStartedServices(); restart(); Boot().onReceive(r.activity.application, boot); settle(); assertEquals(LineService::class.java.name, sys.nextStartedService?.component?.className); until("line") { Link.isOn(it_) }
        Link.order { it.setLine(it_, false) }; until("off") { !Link.isOn(it_) }; sys.clearStartedServices(); restart(); Boot().onReceive(r.activity.application, boot); settle(1500); assertNull(sys.nextStartedService); assertFalse(Link.isOn(it_)); assertFalse(Link.state().peers[0].line)
        // "for one hour": still running comes back, over stays over
        for (over in listOf(false, true)) {
            var through = false; Link.order { it.setLine(it_, true); it.setKeep(it_, "hour"); through = true }; until("an hour") { through && Link.isOn(it_) && Link.state().peers[0].until != null }
            if (over) Link.hub!!.change { s -> s.copy(peers = s.peers.map { it.copy(until = now() - 1) }) }
            sys.clearStartedServices(); restart(); Boot().onReceive(r.activity.application, boot); settle(1500)
            assertEquals("over: $over", !over, sys.nextStartedService != null); assertEquals(!over, Link.state().peers[0].line)
            if (over) assertFalse(Link.isOn(it_)) else until("line") { Link.isOn(it_) }
        }
        Link.order { it.setKeep(it_, "always") }
        Link.order { it.setLine(it_, true) }; until("on again") { Link.isOn(it_) && pc.isOn(me) }; Link.keep("theme", "dark"); Link.keep("texts", false); Link.keep("notes", false); notes.onListenerDisconnected(); hello(false, false); tap("Home"); events.clear()
        // ---- the remote
        fun may(c: Boolean, p: Boolean) = pc.say(me, JsonObject(msg("hello", "name" to "Workbench", "kind" to "pc") + ("may" to msg("x", "control" to c, "power" to p))))
        fun told_(t: String) = events.mapNotNull { it["msg"] as? JsonObject }.filter { it.text("t") == t }
        fun is_(t: String, vararg v: Pair<String, Any?>) = pc.say(me, msg(t, *v))
        tap("Home"); tap("Remote"); until("Workbench has switched this off"); shot("19-remote-off"); tap("Power"); until("Not allowed yet"); may(true, true); until("Turn off"); shot("20-power")
        events.clear(); tap("Lock"); until("lock at once") { told_("power").map { it.text("do") } == listOf("lock") }; is_("power_is", "do" to "lock", "state" to "done"); until("Workbench is locked"); Link.word = null
        tap("Turn off"); until("Turn off Workbench?"); shot("21-power-ask"); assertEquals(1, told_("power").size); tap("Cancel"); until("asked nothing") { !sees("Turn off Workbench?") }; assertEquals(1, told_("power").size)
        tap("Restart"); until("Restart Workbench?"); r.onAllNodesWithText("Restart").onLast().performSemanticsAction(androidx.compose.ui.semantics.SemanticsActions.OnClick); until("asked for it") { told_("power").last().text("do") == "restart" }
        is_("power_is", "do" to "restart", "state" to "counting", "left" to 5); until("Workbench restarts in"); shot("22-undo"); tap("Undo"); until("undo sent") { told_("power_undo").size == 1 }; is_("power_is", "do" to "restart", "state" to "undone"); until("Undone. Workbench stays on"); Link.word = null
        // the bar with the PC's loudness: on top of every page, at once, grey until the PC answers
        fun key(up: Boolean, down: Boolean = true) = r.activity.dispatchKeyEvent(android.view.KeyEvent(if (down) 0 else 1, if (up) 24 else 25)).also { settle(30) }
        fun press(n: String) { r.onNodeWithContentDescription(n).performSemanticsAction(androidx.compose.ui.semantics.SemanticsActions.OnClick); settle() }
        fun vols() = told_("media").mapNotNull { it.count("vol") }
        tap("Touchpad"); until("asks by itself") { told_("media_look").lastOrNull()?.yes("on") == true }; r.onNodeWithContentDescription("Volume of Workbench, not known yet").assertExists(); assertFalse(key(true)); assertTrue(vols().isEmpty()); shot("50-volume-waiting")
        is_("media_is", "players" to JsonArray(emptyList()), "vol" to 60); until("volume keys set it too"); shot("51-volume")
        for (t in listOf("Keys", "Media", "Power", "Touchpad")) { tap(t); r.onNodeWithContentDescription("Volume of Workbench").assertExists() }
        assertTrue(key(true)); key(true); key(true, false); until("up twice") { vols() == listOf(65L, 70L) }; key(false); until("down") { vols().last() == 65L }
        press("Mute"); until("silent") { vols().last() == 0L }; until("0"); press("Sound on"); until("as before") { vols().last() == 65L }; settle(2000)
        is_("media_is", "players" to JsonArray(emptyList()), "vol" to null, "vol_of" to "player"); until("No program on Workbench lets its volume be set"); assertFalse(key(true)); is_("media_is", "players" to JsonArray(emptyList()), "vol" to 60); until("volume keys set it too")
        tap("Home"); until("no longer looks") { !told_("media_look").last().yes("on") }; val k = vols().size; assertFalse("the keys are the phone's own again", key(true)); settle(); assertEquals(k, vols().size); tap("Remote"); until("Touchpad")
        tap("Media"); until("looks") { told_("media_look").lastOrNull()?.yes("on") == true }; is_("media_is", "players" to JsonArray(emptyList()), "vol" to 60); until("Nothing plays on Workbench"); shot("23-media-nothing")
        is_("media_is", "players" to JsonArray(listOf(msg("x", "id" to "a", "app" to "Music", "state" to "playing", "title" to "Slow River", "artist" to "The Harbour Lights", "next" to true, "prev" to true), msg("x", "id" to "b", "app" to "Videos", "state" to "paused", "title" to "Holiday", "next" to false))), "vol" to 60); until("Slow River"); shot("24-media")
        events.clear(); press("Pause"); press("Next"); until("both heard") { told_("media").map { it.text("do") + it.text("id") } == listOf("togglea", "nexta") }
        r.onNodeWithContentDescription("Volume of Workbench").performSemanticsAction(androidx.compose.ui.semantics.SemanticsActions.SetProgress) { it(25f) }; until("volume") { told_("media").last().count("vol") == 25L }
        assertTrue(told_("light").isEmpty()); r.onNodeWithContentDescription("Brightness").assertIsNotSelected(); press("Brightness"); r.onNodeWithContentDescription("Brightness").assertIsSelected(); until("asks for the brightness") { told_("light").size == 1 }; assertTrue(!sees("Dim for the night"))
        is_("light_is", "state" to "ready", "pct" to 70, "night" to "dim", "why" to ""); until("Dim for the night"); settle(600); shot("24-media-light"); tap("Dim for the night"); until("dim") { told_("light").last().text("do") == "dim" }
        r.onNodeWithContentDescription("Brightness of Workbench").performSemanticsAction(androidx.compose.ui.semantics.SemanticsActions.SetProgress) { it(1f) }; until("never below 5") { told_("light").last().count("set") == 5L }
        is_("light_is", "state" to "ready", "pct" to 10, "night" to "back", "why" to ""); until("Back as before"); tap("Back as before"); until("back") { told_("light").last().text("do") == "back" }
        is_("light_is", "state" to "missing", "pct" to null, "night" to "", "why" to "no_monitor"); until("No screen on Workbench"); shot("24-media-no-light")
        tap("Touchpad"); until("Slide to move"); shot("25-touchpad"); val pad = r.onNodeWithContentDescription("Touchpad")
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
        assertEquals(l[0], t); assertNotNull(Code.parse(t)); assertFalse(Code.newer(t))
        val later = t.replace("?v=1&", "?v=2&g=300&"); assertNull(Code.parse(later)); assertTrue(Code.newer(later)); assertTrue(Code.newer("pcinterlink://pair?x=1&v=14"))
        for (s in listOf("", "https://example.com/?v=2", "pcinterlink://pair?v=1", "pcinterlink://pair?v=0", "pcinterlink://pair?v=two", "pcinterlink://pair?f=v=2", later + "x".repeat(2000))) assertFalse(s, Code.newer(s))
    }
}

fun testIdentity(f: File): Identity {
    if (!f.exists()) { val p = ProcessBuilder(System.getProperty("java.home") + "/bin/keytool", "-genkeypair", "-alias", "me", "-keyalg", "EC", "-groupname", "secp256r1", "-validity", "36500", "-dname", "CN=pcinterlink", "-keystore", f.path, "-storetype", "PKCS12", "-storepass", "only-for-tests").redirectErrorStream(true).start(); p.inputStream.readBytes(); check(p.waitFor() == 0) }
    val k = KeyStore.getInstance("PKCS12").apply { f.inputStream().use { load(it, "only-for-tests".toCharArray()) } }
    return Identity(k.getCertificate("me") as X509Certificate, k.getKey("me", "only-for-tests".toCharArray()) as PrivateKey)
}
class TestApp : android.app.Application() { override fun onCreate() { super.onCreate(); Shadows.shadowOf(this).grantPermissions(android.Manifest.permission.READ_SMS, android.Manifest.permission.SEND_SMS) /* Android remembers the first answer, therefore so early */; org.robolectric.Robolectric.buildContentProvider(PretendMedia::class.java).create("media"); org.robolectric.Robolectric.buildContentProvider(PretendSms::class.java).create("sms"); org.robolectric.Robolectric.buildContentProvider(PretendNames::class.java).create("com.android.contacts"); Shadows.shadowOf(packageManager).setSystemFeature(android.content.pm.PackageManager.FEATURE_TELEPHONY, true); Link.identity = { testIdentity(File(filesDir, "me.store")) }; Link.start(this) } }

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

abstract class ReadOnly : android.content.ContentProvider() {
    override fun onCreate() = true; override fun getType(u: android.net.Uri) = null; override fun insert(u: android.net.Uri, v: android.content.ContentValues?) = null
    override fun update(u: android.net.Uri, v: android.content.ContentValues?, w: String?, a: Array<String>?) = 0; override fun delete(u: android.net.Uri, w: String?, a: Array<String>?) = 0
}
class PretendSms : ReadOnly() {
    companion object { private val all = java.util.concurrent.CopyOnWriteArrayList<Array<Any?>>(); fun add(talk: String, number: String, type: Int, text: String, at: Long) { all.add(arrayOf(all.size + 1, talk, number, at, text, type, 0)) } }
    /** like some phones: does not know which SIM card */
    override fun query(u: android.net.Uri, p: Array<String>?, w: String?, a: Array<String>?, o: String?): android.database.Cursor { require("sub_id" !in p!!) { "no such column" }
        return android.database.MatrixCursor(p).apply { all.filter { (w == null || it[1] == a!![0]) && (w?.contains("date<") != true || (it[3] as Long) < a!![1].toLong()) }.sortedByDescending { it[3] as Long }.forEach(::addRow) } }
}
class PretendNames : ReadOnly() { override fun query(u: android.net.Uri, p: Array<String>?, w: String?, a: Array<String>?, o: String?) = android.database.MatrixCursor(arrayOf("display_name")).apply { if (u.lastPathSegment == "+15550101") addRow(arrayOf("Ines")) } }
/** Takes a text apart as a modem would, here always into one piece. */
@org.robolectric.annotation.Implements(android.telephony.SmsManager::class)
class PretendModem : org.robolectric.shadows.ShadowSmsManager() { @org.robolectric.annotation.Implementation fun divideMessage(t: String): ArrayList<String> = arrayListOf(t) }
