// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.killroy2nd.pcinterlink.app

import android.Manifest
import android.app.NotificationManager
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.*
import androidx.compose.foundation.gestures.animateScrollBy
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.launch

/** What needs a yes from Android: asked one after the other once the first PC is there, and again from the settings. */
object Setup {
    val STEPS = listOf("tell", "awake", "notes", "texts")
    fun steps() = STEPS.filter { it != "texts" || Texts.there() }
    fun done(k: String): Boolean { Link.state() /* looked at again whenever something changed */; return when (k) {
        "tell" -> Link.app.getSystemService(NotificationManager::class.java).areNotificationsEnabled()
        "awake" -> Link.staysAwake()
        "notes" -> Link.pref("notes", false) && Notes.allowed(Link.app)
        else -> Texts.on()
    } }
    /** The page to show; null: nothing to ask. It is on the disk, so closing the app in the middle loses nothing. */
    fun now(): Int? {
        Link.state(); val v = Link.prefs.getString("setup", "")!!; val l = steps()
        return if (v == "done") null else v.toIntOrNull()?.coerceIn(0, l.size) ?: l.indexOfFirst { !done(it) }.takeIf { it >= 0 }
    }
    fun go(i: Int?) = Link.keep("setup", i?.toString() ?: "done")

    /** The switch the user wants on and Android keeps off: "notes" or "texts". Then the way around it is on the screen. */
    var blocked by mutableStateOf<String?>(null)
    /** Gone to Android's own list for it. */
    private var away = false
    fun askNotes(c: Context) { Link.keep("notes", true); if (Notes.allowed(c)) Notes.set() else { away = true; Notes.ask(c) } }
    fun askedTexts() { Link.keep("texts", true); Texts.set(); blocked = if (Texts.allowed()) null else "texts" }
    /** The app is in front again: what has Android been told meanwhile? */
    fun back() {
        if (blocked == "texts" && Texts.allowed()) { blocked = null; Texts.set() }
        if (away && !Notes.allowed(Link.app)) blocked = "notes"
        else if (away || blocked == "notes" && Notes.allowed(Link.app)) { away = false; if (blocked == "notes") blocked = null; Notes.set() }
        Link.touch()
    }
    /** Not now: then it must not come on by itself some day either. */
    fun later(k: String) {
        away = false; blocked = null
        if (!done(k)) { if (k == "notes") { Link.keep("notes", false); Notes.set() } else if (k == "texts") { Link.keep("texts", false); Texts.set() } }
    }
    fun appInfo(c: Context) = c.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + c.packageName)))
}

@Composable fun rememberAskTexts(): () -> Unit {
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { Setup.askedTexts() }
    return { if (Texts.allowed()) Setup.askedTexts() else ask.launch(Texts.need) }
}

private class Words(val icon: String, val title: String, val what: String, val button: String, val yes: String)
private fun words(k: String) = when (k) {
    "tell" -> Words("files", "Hear when a file arrives", "This phone then tells you where a file from your PC went.", "Allow it", "Your phone tells you about files")
    "awake" -> Words("taut", "Stay connected while the screen is off", "To save battery, Android cuts off apps nobody looks at. It asks once whether this one may go on.", "Let it stay awake", "The line stays on")
    "notes" -> Words("ring", "See this phone’s notifications on your PC", "Android opens its own list. Turn on ${Link.app.getString(R.string.app_name)} there. If Android blocks the switch, the way around it comes right after.", "Turn on notifications", "Notifications are on")
    else -> Words("msg", "Read and answer text messages on your PC", "Only if you want that. An answer goes out from this phone and costs what a text costs.", "Turn on text messages", "Text messages are on")
}

@Composable fun SetupPage(at: Int) {
    val c = LocalContext.current; val l = Setup.steps()
    LaunchedEffect(at) { Setup.go(at) } // from now on this page stays until it is left, also when its switch comes on
    BackHandler(at > 0) { Setup.go(at - 1) }
    Column(Modifier.fillMaxSize().padding(20.dp, 16.dp), Arrangement.spacedBy(16.dp)) {
        Row(Modifier.fillMaxWidth().heightIn(min = 52.dp), Arrangement.spacedBy(8.dp), Alignment.CenterVertically) { l.indices.forEach { Box(Modifier.weight(1f).height(6.dp).background(if (it <= at) C.rope else C.line, RoundedCornerShape(3.dp))) } }
        if (at >= l.size) {
            Scrolls(Modifier.weight(1f), 18.dp) {
                H("This phone is set up", size = 34.sp)
                Card { l.forEach { k -> val on = Setup.done(k); Row(Modifier.heightIn(min = 44.dp), Arrangement.spacedBy(12.dp), Alignment.CenterVertically) { if (on) Tick(28) else Box(Modifier.size(28.dp).border(2.dp, C.slack, CircleShape)); Column { T(words(k).title, bold = true); if (!on) Soft("Later") } } } }
                if (Setup.done("notes") || Setup.done("texts")) T("One more thing on the PC: open “Messages” there and press “Turn on”.", bold = true)
                Soft("Files, copied text and the remote work either way. You find these pages again in Settings, “Set up this phone”.")
            }
            Btn("Done", Modifier.fillMaxWidth(), "ok", "go", high = 68.dp) { Setup.go(null) }
            return@Column
        }
        val k = l[at]; val w = words(k); val done = Setup.done(k); var no by remember(k) { mutableStateOf(false) }
        val tell = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { no = !it; Link.touch() }; val texts = rememberAskTexts()
        Scrolls(Modifier.weight(1f), 20.dp) {
            Icon(w.icon, 64.dp, C.mark); H(w.title, size = 36.sp); T(w.what, size = 18.sp)
            if (done) Row(Modifier.fillMaxWidth().background(C.surface, RoundedCornerShape(16.dp)).padding(16.dp), Arrangement.spacedBy(14.dp), Alignment.CenterVertically) { Tick(44); H(w.yes, size = 24.sp) }
            else if (no) T("Your phone said no and may not ask again. You can still allow it in its settings.", color = C.bad, bold = true)
        }
        if (done) Btn("Next", Modifier.fillMaxWidth(), kind = "go", high = 68.dp) { Setup.go(at + 1) }
        else {
            Btn(if (no) "Open its settings" else w.button, Modifier.fillMaxWidth(), kind = "go", high = 68.dp) { when (k) {
                "tell" -> if (Build.VERSION.SDK_INT >= 33 && !no) tell.launch(Manifest.permission.POST_NOTIFICATIONS) else c.startActivity(Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, c.packageName))
                "awake" -> stayAwake(c)
                "notes" -> Setup.askNotes(c)
                else -> texts()
            } }
            Btn("Later", Modifier.fillMaxWidth(), kind = "line", high = 64.dp) { Setup.later(k); Setup.go(at + 1) }
        }
    }
}

/** What does not fit can be scrolled, and one sees it: the last lines fade out above a small arrow, which also goes on. */
@Composable private fun Scrolls(m: Modifier, gap: Dp, inside: @Composable ColumnScope.() -> Unit) {
    val s = rememberScrollState(); val go = rememberCoroutineScope(); val bg = C.bg
    Box(m.fillMaxWidth()) {
        Column(Modifier.fillMaxSize().verticalScroll(s), Arrangement.spacedBy(gap), content = inside)
        if (s.canScrollForward) Box(Modifier.align(Alignment.BottomCenter).fillMaxWidth().height(84.dp).background(Brush.verticalGradient(0f to bg.copy(alpha = 0f), .48f to bg)), Alignment.BottomCenter) {
            Box(Modifier.size(48.dp).clip(CircleShape).clickable(role = Role.Button) { go.launch { s.animateScrollBy(s.viewportSize * .7f) } }.semantics { contentDescription = "More below" }, Alignment.Center) { Box(Modifier.size(34.dp).background(C.raised, CircleShape), Alignment.Center) { Icon("down", 20.dp, C.ink) } }
        }
    }
}

@Composable private fun Tick(size: Int) = Box(Modifier.size(size.dp).background(C.good, CircleShape), Alignment.Center) { Icon("ok", (size * .62f).dp, C.bg) }

/**
 * Android refused, or the switch is still off after a visit to its list. Restricted settings: Android 13 and newer for the
 * notifications, 15 and newer for text messages (Android's compatibility rules, 2.2.5), for apps from outside a store. The
 * entry in the menu is only there after one refused try, and the screen lock is asked for (AppInfoDashboardFragment in Android).
 */
@Composable fun BlockedPage(what: String) {
    val c = LocalContext.current; val name = c.getString(R.string.app_name); val texts = rememberAskTexts(); var been by remember(what) { mutableStateOf(false) }
    val later = { Setup.later(what) }; BackHandler { later() }
    val again = { if (what == "notes") Setup.askNotes(c) else texts() }
    val hard = Build.VERSION.SDK_INT >= if (what == "notes") 33 else 35
    Column(Modifier.fillMaxSize().padding(20.dp, 16.dp), Arrangement.spacedBy(14.dp)) {
        Scrolls(Modifier.weight(1f), 16.dp) {
            H(if (what == "notes") "Notifications are still off" else "Text messages are still off", size = 34.sp)
            if (hard) {
                T("Did Android speak of a “restricted setting”? This is the way around it:", size = 18.sp)
                Step(1, "Try the switch once.", "You just did. Android shows the next steps only after that.")
                Step(2, "Press “Open App info” below.", "Or go there yourself: Android’s Settings, Apps, $name.")
                Step(3, "Tap the three dots, top right.", "On some phones the entry is at the bottom of that page instead.")
                Dots(name)
                Step(4, "Tap “Allow restricted settings”.", "Android asks for your fingerprint or PIN.")
                Step(5, "Come back and press “Try again”.", if (what == "notes") "Then turn on $name in Android’s list." else "Then allow text messages. If Android does not ask: App info, Permissions, SMS.")
                Card { T("Why does Android ask?", bold = true); Soft("This app comes from outside a store, and the switch lets it read private things. Allow that only for apps you trust."); Soft("Files, copied text and the remote work without it.") }
            } else {
                T(if (what == "notes") "Android has a list of the apps that may see notifications. Turn on $name there." else "Android may not ask a second time. Then press “Open App info”, and there Permissions, SMS, Allow.", size = 18.sp)
                Soft("Files, copied text and the remote work without it.")
            }
        }
        Row(Modifier.height(IntrinsicSize.Min), Arrangement.spacedBy(10.dp)) {
            Btn("Open App info", Modifier.weight(1f).fillMaxHeight(), kind = if (been) "" else "go", high = 64.dp) { been = true; Setup.appInfo(c) }
            Btn("Try again", Modifier.weight(1f).fillMaxHeight(), kind = if (been) "go" else "", high = 64.dp) { again() }
        }
        Btn("Later", Modifier.fillMaxWidth(), kind = "line") { later() }
    }
}

/** Our own small drawing of Android's page: where the three dots are and what comes out of them. */
@Composable private fun Dots(name: String) = Column(Modifier.fillMaxWidth().border(2.dp, C.slack, RoundedCornerShape(18.dp)).background(C.surface, RoundedCornerShape(18.dp)).padding(14.dp, 10.dp).clearAndSetSemantics { contentDescription = "Drawing: the three dots are at the top right of App info. Below them opens: Allow restricted settings." }) {
    Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) {
        T("App info", bold = true, size = 18.sp)
        Column(Modifier.size(44.dp).border(3.dp, C.rope, CircleShape), Arrangement.spacedBy(4.dp, Alignment.CenterVertically), Alignment.CenterHorizontally) { repeat(3) { Box(Modifier.size(5.dp).background(C.ink, CircleShape)) } }
    }
    Spacer(Modifier.height(6.dp))
    Row(Modifier.fillMaxWidth(), Arrangement.spacedBy(10.dp, Alignment.End), Alignment.CenterVertically) {
        if (LocalDensity.current.fontScale < 1.3f) Column(Modifier.weight(1f), Arrangement.spacedBy(6.dp), Alignment.CenterHorizontally) { Icon("taut", 30.dp, C.mark); T(name, size = 13.sp, color = C.soft, center = true) }
        Box(Modifier.background(C.raised, RoundedCornerShape(10.dp)).border(2.dp, C.rope, RoundedCornerShape(10.dp)).padding(14.dp, 12.dp)) { T("Allow restricted settings", bold = true, size = 15.sp) }
    }
}
