// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.killroy2nd.pcinterlink.app

import android.os.SystemClock
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.*
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.changedToUp
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.input.pointer.positionChange
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.repeatOnLifecycle
import io.github.killroy2nd.pcinterlink.*
import io.github.killroy2nd.pcinterlink.State
import kotlinx.coroutines.delay
import kotlinx.serialization.json.*
import java.util.concurrent.Executors

/* The phone as a remote: pointer, keyboard, what plays, power. The PC decides what is allowed. */

/** What the PC says about it; lives as long as the app runs. */
object Far {
    private val line = Executors.newSingleThreadExecutor { Thread(it, "remote") }
    class Count(val peer: String, val what: String, val end: Long)
    var count by mutableStateOf<Count?>(null)
    /** "asking", "denied", "late", "missing", or "" when all is well */ val state = mutableStateMapOf<String, String>()
    val media = mutableStateMapOf<String, JsonObject>()
    val light = mutableStateMapOf<String, JsonObject>()

    // ---- the loudness of the PC: the bar on top of the remote, and this phone's own volume keys
    /** What was asked for last; for a moment it counts more than what the PC says. */ val wish = mutableStateMapOf<String, Int>()
    private val before = HashMap<String, Int>(); private var wished = 0
    /** The PC whose loudness the keys set: only while the remote shows it and the PC has said how loud it is. */ var keys: String? = null
    fun vol(p: String): Int? = wish[p] ?: media[p]?.count("vol")?.toInt()
    fun setVol(p: String, n: Int) {
        val v = n.coerceIn(0, 100); if (v > 0) before[p] = v else vol(p)?.takeIf { it > 0 }?.let { before[p] = it }
        wish[p] = v; val mine = ++wished; Far.say(p, "media", "vol" to v); Link.onMainLater(1500) { if (mine == wished) wish.remove(p) }
    }
    /** Silent, or as loud as before. 30 if nobody knows how loud that was. */
    fun mute(p: String) = setVol(p, if (vol(p) == 0) before[p] ?: 30 else 0)
    fun key(up: Boolean): Boolean { val p = keys ?: return false; val v = vol(p) ?: return false; val n = (v + if (up) 5 else -5).coerceIn(0, 100); if (n != v) setVol(p, n); return true }
    private val lock = Object(); private var mx = 0f; private var my = 0f; private var sx = 0f; private var sy = 0f; private var waiting = false

    fun say(p: String, t: String, vararg v: Pair<String, Any?>) = line.execute { flush(p); Link.hub?.say(p, msg(t, *v)) }
    /** Many small moves become few: what has not left yet is added up. */
    fun move(p: String, x: Float, y: Float) = add(p) { mx += x; my += y }
    fun scroll(p: String, x: Float, y: Float) = add(p) { sx += x; sy += y }
    private fun add(p: String, f: () -> Unit) { val go = synchronized(lock) { f(); (!waiting).also { waiting = true } }; if (go) line.execute { flush(p) } }
    private fun flush(p: String) {
        val v = synchronized(lock) { floatArrayOf(mx, my, sx, sy).also { mx = 0f; my = 0f; sx = 0f; sy = 0f; waiting = false } }
        if (v[0] != 0f || v[1] != 0f) Link.hub?.say(p, msg("move", "x" to round(v[0]), "y" to round(v[1])))
        if (v[2] != 0f || v[3] != 0f) Link.hub?.say(p, msg("scroll", "x" to round(v[2]), "y" to round(v[3])))
    }
    private fun round(f: Float) = Math.round(f * 100) / 100.0

    fun heard(p: String, n: String, v: JsonObject) { when (v.text("t")) {
        "media_is" -> media[p] = v
        "light_is" -> light[p] = v
        "remote_is" -> state[p] = v.text("state").takeIf { it != "ready" && it != "off" } ?: ""
        "power_is" -> { val what = v.text("do"); when (v.text("state")) {
            "counting" -> count = Count(p, what, SystemClock.elapsedRealtime() + (v.count("left") ?: 5) * 1000)
            "done" -> { count = null; Link.say("$n " + when (what) { "lock" -> "is locked"; "sleep" -> "goes to sleep"; "restart" -> "restarts"; else -> "turns off" }) }
            "undone" -> { count = null; Link.say("Undone. $n stays on") }
            "failed" -> { count = null; Link.say(when (v.text("why")) { "off_here" -> "$n does not allow it"; "busy" -> "A program on $n is holding it"; "forbidden" -> "The system of $n does not allow it"; "cannot" -> "$n cannot do that"; else -> "$n did not do it" }) }
        } }
    } }
}

private class Power(val title: String, val icon: String, val doing: String, val after: String)
private val POWER = linkedMapOf("lock" to Power("Lock", "lock", "", ""), "sleep" to Power("Sleep", "moon", "goes to sleep", "Everything stays open."),
    "restart" to Power("Restart", "again", "restarts", "Open programs are closed. What is not saved is lost."), "off" to Power("Turn off", "power", "turns off", "Open programs are closed. What is not saved is lost."))
private val round = RoundedCornerShape(12.dp)

@Composable fun RemotePage(s: State, p: Peer, m: Modifier, pick: (String) -> Unit, reconnect: @Composable () -> Unit) =
    RemoteBody(s, p, m, Link.isOn(p.fp), Link.hub?.may(p.fp, "control") == true, Link.hub?.may(p.fp, "power") == true, pick, reconnect)

@Composable internal fun RemoteBody(s: State, p: Peer, m: Modifier, on: Boolean, may: Boolean, mayPower: Boolean, pick: (String) -> Unit, reconnect: @Composable () -> Unit) {
    val n = p.name; Link.touched(); val tab = Link.prefs.getString("remote", "pad")!!
    var sun by rememberSaveable { mutableStateOf(false) }
    var ask by remember(p.fp) { mutableStateOf<String?>(null) }; val count = Far.count?.takeIf { it.peer == p.fp }
    Box(m.fillMaxWidth()) {
        Column(Modifier.fillMaxSize().imePadding().padding(16.dp, 4.dp, 16.dp, 14.dp), Arrangement.spacedBy(14.dp)) {
            if (s.peers.size > 1) Segment(s.peers.take(4).map { it.fp to it.name }, p.fp, pick)
            if (!on) { Card { H("The remote needs a connection", size = 24.sp); Soft("$n cannot hear you right now.") }; reconnect(); return@Column }
            Segment(listOf("pad" to "Touchpad", "keys" to "Keys", "media" to "Media", "power" to "Power"), tab) { Link.keep("remote", it) }
            if (may) Loud(p, sun) { sun = !sun }
            // where there is no room for both, the brightness takes the page until its button is pressed again
            if (may && sun) { if (LocalConfiguration.current.screenHeightDp >= 700 && LocalDensity.current.fontScale < 1.3f) Light(p) else { Column(Modifier.weight(1f).verticalScroll(rememberScrollState())) { Light(p) }; return@Column } }
            if (tab == "power") {
                if (!mayPower) Off("Not allowed yet", "On $n, open ${Link.app.getString(R.string.app_name)}, then Remote, and turn on “${s.name} may turn this PC off”.")
                else if (count != null) Counting(n, count) { Far.say(p.fp, "power_undo") }
                else PowerKeys { if (it == "lock") Far.say(p.fp, "power", "do" to it) else ask = it }
            } else if (!may) Off("$n has switched this off", "On $n, open ${Link.app.getString(R.string.app_name)}, then Remote, and turn on “${s.name} may control this PC”.")
            else when (tab) { "media" -> Media(p); "keys" -> { Trouble_(p); Keys(p) }; else -> { Trouble_(p); Pad(p.fp, Modifier.weight(1f)); Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Btn("Left click", Modifier.weight(1f), high = 72.dp, back = C.surface) { Far.say(p.fp, "click") }; Btn("Right click", Modifier.weight(1f), high = 72.dp, back = C.surface) { Far.say(p.fp, "click", "b" to "right") } } } }
        }
        ask?.takeIf { on && mayPower }?.let { k -> Ask(n, POWER.getValue(k), { ask = null }) { ask = null; Far.say(p.fp, "power", "do" to k) } }
    }
}

@Composable private fun Off(a: String, b: String) = Card { H(a, size = 24.sp); Soft(b) }
@Composable private fun Trouble_(p: Peer) { val n = p.name; when (Far.state[p.fp]) {
    "asking" -> Off("$n asks you something", "Say yes on its screen: turn on “Allow Remote Interaction”, tick “Remember This Selection”, press Share.")
    "denied" -> Off("$n was told no", "On $n, open Remote and press “Ask again”.")
    "late" -> Off("Nobody answered on $n", "It asks whether this phone may move the pointer. Touch the pad to be asked again.")
    "missing" -> Off("The pointer does not work there right now", "Maybe $n is locked. Unlock it there, then try again.")
} }

// ---- power ----

@Composable private fun ColumnScope.PowerKeys(press: (String) -> Unit) {
    POWER.entries.chunked(2).forEach { two -> Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) { two.forEach { (k, v) ->
        Column(Modifier.weight(1f).height(138.dp).clip(RoundedCornerShape(16.dp)).background(C.surface).clickable(role = Role.Button) { press(k) }, Arrangement.spacedBy(12.dp, Alignment.CenterVertically), Alignment.CenterHorizontally) { Icon(v.icon, 34.dp); T(v.title, size = 18.sp, bold = true) } } } }
    Soft("Lock works at once. The others ask first.")
}
@Composable private fun Counting(n: String, c: Far.Count, undo: () -> Unit) {
    var left by remember(c) { mutableLongStateOf(5) }
    LaunchedEffect(c) { while (true) { left = maxOf(0, (c.end - SystemClock.elapsedRealtime() + 999) / 1000); if (SystemClock.elapsedRealtime() > c.end + 5000) { Far.count = null; break }; delay(100) } }
    val w = POWER.getValue(c.what.takeIf { it in POWER } ?: "off")
    Card(gap = 16.dp, pad = PaddingValues(18.dp, 24.dp)) { H(if (left > 0) "$n ${w.doing} in $left" else "$n ${w.doing} …", Modifier.fillMaxWidth(), 27.sp, center = true); Soft(w.after, Modifier.fillMaxWidth(), true); Big("Undo", "Nothing has happened yet", "x", press = undo) }
}
@Composable private fun Ask(n: String, w: Power, no: () -> Unit, yes: () -> Unit) {
    BackHandler(onBack = no)
    Box(Modifier.fillMaxSize().background(Color(0xCC040B0D)).clickable(remember { androidx.compose.foundation.interaction.MutableInteractionSource() }, null, onClick = no), Alignment.BottomCenter) {
        Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(24.dp, 24.dp)).background(C.surface).pointerInput(Unit) { awaitEachGesture { awaitFirstDown().consume() } }.padding(20.dp), Arrangement.spacedBy(14.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) { H("${w.title} $n?", Modifier.weight(1f), 26.sp); IconBtn("x", "Close", press = no) }
            Soft(w.after + " You have five seconds to undo it.")
            Btn(w.title, Modifier.fillMaxWidth(), w.icon, "go", high = 66.dp, press = yes); Btn("Cancel", Modifier.fillMaxWidth(), kind = "line", press = no)
        }
    }
}

// ---- what plays ----

@Composable private fun Media(p: Peer) {
    val v = Far.media[p.fp]; val all = (v?.get("players") as? JsonArray).orEmpty().mapNotNull { it as? JsonObject }
    var pick by remember { mutableStateOf<String?>(null) }; val now = all.firstOrNull { it.text("id") == pick } ?: all.firstOrNull(); val id = now?.text("id")
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()), Arrangement.spacedBy(14.dp)) {
        if (all.size > 1) Segment(all.take(3).map { it.text("id") to it.text("app") }, id!!) { pick = it }
        Card(gap = 4.dp, pad = PaddingValues(16.dp, 24.dp)) {
            val w = Modifier.fillMaxWidth()
            if (now == null) { H(if (v == null) "One moment …" else "Nothing plays on ${p.name}", w, 26.sp, center = true); if (v != null) Soft("Start music or a video there. It shows up here by itself.", w, true) }
            else { val t = now.text("title"); Soft((if (now.text("state") == "playing") "Playing on " else "Paused on ") + p.name, w, true); H(t.ifEmpty { now.text("app") }, w, 30.sp, center = true, lines = 3); Soft(now.text("artist").ifEmpty { if (t.isEmpty()) "" else now.text("app") }, w, true, 2) }
        }
        val go = { k: String -> Far.say(p.fp, "media", "do" to k, "id" to id) }; val plays = now?.text("state") == "playing"
        Row(Modifier.fillMaxWidth().heightIn(min = 200.dp), Arrangement.spacedBy(16.dp, Alignment.CenterHorizontally), Alignment.CenterVertically) {
            Round("prev", "Previous", 80, 34, now?.yes("prev") == true) { go("prev") }
            Round(if (plays) "pause" else "play", if (plays) "Pause" else "Play", 136, 64, now != null, true) { go("toggle") }
            Round("next", "Next", 80, 34, now?.yes("next") == true) { go("next") }
        }
    }
}

/** One thing that goes from 0 to 100, always built the same: the word, the number, a sign, the slider. */
@Composable private fun Level(word: String, number: String, m: Modifier = Modifier, sign: @Composable () -> Unit, slider: @Composable RowScope.() -> Unit) =
    Column(m.clip(RoundedCornerShape(16.dp)).background(C.surface).padding(8.dp)) {
        Row(Modifier.fillMaxWidth().padding(start = 4.dp, end = 8.dp, bottom = 2.dp), Arrangement.SpaceBetween) { T(word, size = 14.sp, bold = true); T(number, size = 14.sp, bold = true) }
        Row(verticalAlignment = Alignment.CenterVertically) { sign(); slider() }
    }

/** On top of every page of the remote, at once: how loud the PC is, and apart from it a button for its brightness. Grey until the PC has answered. */
@Composable private fun Loud(p: Peer, sun: Boolean, flip: () -> Unit) {
    val here = LocalContext.current as ComponentActivity
    LaunchedEffect(p.fp) { here.repeatOnLifecycle(Lifecycle.State.STARTED) { try { while (true) { Far.say(p.fp, "media_look", "on" to true); delay(20_000) } } finally { Far.say(p.fp, "media_look", "on" to false) } } }
    val v = Far.media[p.fp]; val vol = Far.vol(p.fp); val ready = vol != null
    DisposableEffect(p.fp, ready) { Far.keys = p.fp.takeIf { ready }; onDispose { Far.keys = null } }
    val volume: @Composable (Modifier) -> Unit = { m ->
        if (v != null && vol == null) Column(m.clip(RoundedCornerShape(16.dp)).background(C.surface).padding(12.dp, 8.dp)) { T("Volume", size = 14.sp, bold = true); Soft("No program on ${p.name} lets its volume be set") }
        else Level("Volume", vol?.toString() ?: "…", m, {
            Box(Modifier.size(52.dp).clip(round).background(if (vol == 0) C.badBg else C.raised).clickable(ready, role = Role.Button) { Far.mute(p.fp) }.semantics { contentDescription = if (vol == 0) "Sound on" else "Mute" }, Alignment.Center) { Icon(if (vol == 0) "mute" else "vol", color = if (vol == 0) C.bad else if (ready) C.ink else C.slack) }
        }) { if (vol != null) Slider("Volume of ${p.name}", vol, Modifier.weight(1f)) { Far.setVol(p.fp, it) } else Box(Modifier.weight(1f).alpha(.4f).height(48.dp).padding(horizontal = 12.dp).semantics { contentDescription = "Volume of ${p.name}, not known yet" }, Alignment.Center) { Box(Modifier.fillMaxWidth().height(9.dp).background(C.slack, RoundedCornerShape(5.dp))) } }
    }
    val back = if (sun) C.rope else C.raised; val fg = if (sun) C.onRope else C.ink; val press = Modifier.clickable(role = Role.Button, onClick = flip).semantics { contentDescription = "Brightness"; selected = sun }
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        // a button of its own, never a part of the volume: beside it with a gap, with large text below it
        if (LocalDensity.current.fontScale < 1.3f) Row(Modifier.height(IntrinsicSize.Min), Arrangement.spacedBy(12.dp)) {
            volume(Modifier.weight(1f).fillMaxHeight())
            Column(Modifier.width(88.dp).fillMaxHeight().clip(RoundedCornerShape(16.dp)).background(back).then(press).padding(4.dp, 8.dp), Arrangement.spacedBy(6.dp, Alignment.CenterVertically), Alignment.CenterHorizontally) { Icon("sun", 28.dp, fg); T("Brightness", size = 14.sp, color = fg, bold = true, lines = 1) }
        } else { volume(Modifier.fillMaxWidth()); Row(Modifier.fillMaxWidth().heightIn(min = 52.dp).clip(round).background(back).then(press).padding(16.dp, 6.dp), Arrangement.spacedBy(10.dp, Alignment.CenterHorizontally), Alignment.CenterVertically) { Icon("sun", color = fg); T("Brightness", color = fg, bold = true) } }
        if (ready && !sun && LocalDensity.current.fontScale < 1.3f) T("This phone’s volume keys set it too, while you are here.", Modifier.padding(horizontal = 6.dp), 13.sp, C.soft)
    }
}
/** How bright the screen of the PC is. */
@Composable private fun Light(p: Peer) {
    LaunchedEffect(p.fp) { Far.say(p.fp, "light"); while (true) { delay(300_000); Far.say(p.fp, "light") } }
    val l = Far.light[p.fp] ?: return Card { T("Brightness", bold = true); Soft("Asking ${p.name} …") }; val pct = l.count("pct")?.toInt()
    if (pct == null) return Card { T("Brightness", bold = true); Soft(when (l.text("why")) {
        "no_tool" -> "For an outside monitor ${p.name} needs the small program ddcutil, which is not installed there."
        "no_access" -> "ddcutil is on ${p.name}, but it may not reach the monitor."
        "failed" -> "The screen of ${p.name} did not take it. Maybe it is asleep."
        else -> "No screen on ${p.name} lets its brightness be set from a program."
    }) }
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Level("Brightness", "$pct", Modifier.fillMaxWidth(), { Box(Modifier.size(52.dp), Alignment.Center) { Icon("sun") } }) { Slider("Brightness of ${p.name}", pct, Modifier.weight(1f), 5, 2500) { Far.say(p.fp, "light", "set" to it) } }
        when (l.text("night")) { "dim" -> Btn("Dim for the night", Modifier.fillMaxWidth(), "moon", high = 64.dp) { Far.say(p.fp, "light", "do" to "dim") }; "back" -> Btn("Back as before", Modifier.fillMaxWidth(), "sun", high = 64.dp) { Far.say(p.fp, "light", "do" to "back") } }
    }
}
@Composable private fun Round(icon: String, label: String, size: Int, inner: Int, on: Boolean, big: Boolean = false, press: () -> Unit) =
    Box(Modifier.size(size.dp).clip(RoundedCornerShape((size * .3f).dp)).background(if (big && on) C.rope else C.surface).clickable(on, role = Role.Button, onClick = press).semantics { contentDescription = label }, Alignment.Center) { Icon(icon, inner.dp, if (!on) C.slack else if (big) C.onRope else C.ink) }
@Composable private fun Slider(label: String, value: Int, m: Modifier, least: Int = 0, hold: Long = 1500, set: (Int) -> Unit) {
    val c = C; var mine by remember { mutableStateOf<Int?>(null) }; var held by remember { mutableStateOf(false) }; val v = mine ?: value; val put by rememberUpdatedState(set)
    // the finger wins; a moment after it the PC's own word counts again
    LaunchedEffect(held, mine) { if (!held && mine != null) { delay(hold); mine = null } }
    Canvas(m.height(48.dp).semantics { contentDescription = label; progressBarRangeInfo = ProgressBarRangeInfo(v.toFloat(), 0f..100f); setProgress { x -> val n = x.toInt().coerceIn(least, 100); mine = n; put(n); true } }.pointerInput(Unit) {
        awaitEachGesture {
            fun at(x: Float) { val n = ((x - 12.dp.toPx()) / (size.width - 24.dp.toPx()) * 100).toInt().coerceIn(least, 100); if (n != mine) { mine = n; put(n) } }
            val d = awaitFirstDown(); d.consume(); held = true; at(d.position.x)
            while (true) { val e = awaitPointerEvent().changes.firstOrNull { it.id == d.id } ?: break; if (!e.pressed) break; e.consume(); at(e.position.x) }
            held = false
        } }) {
        val a = 12.dp.toPx(); val w = size.width - 2 * a; val h = 9.dp.toPx(); val y = (size.height - h) / 2; val x = a + w * v / 100
        drawRoundRect(c.raised, Offset(a, y), Size(w, h), CornerRadius(h / 2)); drawRoundRect(c.rope, Offset(a, y), Size(x - a, h), CornerRadius(h / 2)); drawCircle(c.rope, a, Offset(x, size.height / 2))
    }
}

// ---- pointer ----

private const val TAP = 220L
/** One finger moves, a tap clicks, tap and hold drags, two fingers scroll, a tap with two is the right button. */
@Composable private fun Pad(p: String, m: Modifier) {
    val c = C; val down = remember { booleanArrayOf(false) }
    fun button(on: Boolean) { if (down[0] != on) { down[0] = on; Far.say(p, "press", "on" to on) } }
    DisposableEffect(p) { onDispose { button(false) } }
    Box(m.fillMaxWidth().clip(RoundedCornerShape(22.dp)).background(c.raised).border(1.5.dp, c.line, RoundedCornerShape(22.dp)).semantics { contentDescription = "Touchpad" }.pointerInput(p) {
        val slop = 8.dp.toPx(); val strip = 56.dp.toPx()
        awaitPointerEventScope {
            var held = false // a tap just happened, its button is still down
            while (true) {
                // ---- wait for a finger
                var e = if (held) withTimeoutOrNull(TAP) { awaitPointerEvent(PointerEventPass.Main) } else awaitPointerEvent(PointerEventPass.Main)
                if (e == null) { button(false); held = false; continue }
                val first = e.changes.firstOrNull { it.pressed && !it.previousPressed } ?: continue
                val at = first.uptimeMillis; val edge = first.position.x > size.width - strip; val drag = held; held = false
                var most = 1; var way = 0f; var scrolled = false; var last = at
                // ---- until all fingers are up
                while (true) {
                    e = awaitPointerEvent(PointerEventPass.Main); val on = e.changes.filter { it.pressed && it.previousPressed }; last = e.changes.maxOf { it.uptimeMillis }
                    most = maxOf(most, e.changes.count { it.pressed }); e.changes.forEach { it.consume() }
                    if (e.changes.none { it.pressed }) break
                    if (on.isEmpty()) continue
                    var d = Offset.Zero; on.forEach { d += it.positionChangeIgnoreConsumed_() }; d /= on.size.toFloat()
                    if (d == Offset.Zero) continue
                    val before = way; way += d.getDistance()
                    if (way < slop) continue // a tap trembles a little
                    val x = d.x / density; val y = d.y / density
                    if (on.size >= 2 || edge && !drag) { Far.scroll(p, if (edge) 0f else -x * 1.5f, -y * 1.5f); scrolled = true }
                    else if (!scrolled || on.size == 1 && most == 1) { val t = maxOf(1L, on[0].uptimeMillis - on[0].previousUptimeMillis); val fast = d.getDistance() / density / t; val k = if (before < slop) 1f else 1.3f + minOf(3f, fast * 1.8f); Far.move(p, x * k, y * k) }
                }
                // ---- what was it
                val tap = way < slop && last - at < 300
                if (scrolled) Far.say(p, "scroll", "x" to 0, "y" to 0, "end" to true)
                if (drag) { button(false); if (tap) Far.say(p, "click") }
                else if (tap) when (most) { 1 -> { button(true); held = true }; 2 -> Far.say(p, "click", "b" to "right"); else -> Far.say(p, "click", "b" to "middle") }
            }
        } }) {
        if (LocalDensity.current.fontScale < 1.3f) T("Slide to move\nTap to click\nTwo fingers to scroll", Modifier.align(Alignment.Center).padding(end = 52.dp), color = c.soft, center = true)
        Box(Modifier.align(Alignment.CenterEnd).width(56.dp).fillMaxHeight(), Alignment.Center) { Canvas(Modifier.fillMaxSize()) { drawLine(c.line, Offset.Zero, Offset(0f, size.height), 1.dp.toPx(), pathEffect = androidx.compose.ui.graphics.PathEffect.dashPathEffect(floatArrayOf(4.dp.toPx(), 4.dp.toPx()))) }; Icon("scroll", color = c.soft) }
    }
}
private fun androidx.compose.ui.input.pointer.PointerInputChange.positionChangeIgnoreConsumed_() = position - previousPosition

// ---- keyboard ----

/** What must be typed over there to turn one text into the other: steps back, then the new end. */
fun typed(old: String, new: String): String { var k = old.commonPrefixWith(new).length; if (k > 0 && old[k - 1].isHighSurrogate()) k--; return "\b".repeat(old.substring(k).let { it.codePointCount(0, it.length) }) + new.substring(k) }

private val KEYS = listOf("Esc", "Tab", "Ctrl", "Alt", "Super", "Del", "Left", "Right", "Home", "End", "Up", "Down")
private val SIGNS = mapOf("Left" to "←", "Right" to "→", "Up" to "↑", "Down" to "↓"); private val HOLD = listOf("Ctrl", "Alt", "Super")
@Composable private fun ColumnScope.Keys(p: Peer) = Column(Modifier.weight(1f).verticalScroll(rememberScrollState()), Arrangement.spacedBy(12.dp)) {
    val c = C; var t by remember { mutableStateOf("") }; var with by remember { mutableStateOf(emptyList<String>()) }
    fun key(k: String) { Far.say(p.fp, "key", "k" to k, "with" to JsonArray(with.map(::JsonPrimitive))); with = emptyList() }
    T("Type here, it appears on ${p.name}", bold = true)
    BasicTextField(t, { n -> if (with.isNotEmpty() && n.length == t.length + 1 && n.startsWith(t)) key(n.takeLast(1).lowercase()) else { val w = typed(t, n); t = if (n.length > 400) n.takeLast(200) else n; if (w.isNotEmpty()) Far.say(p.fp, "type", "text" to w) } },
        Modifier.fillMaxWidth().semantics { contentDescription = "Type on ${p.name}" }, textStyle = TextStyle(c.ink, 20.sp, fontFamily = body), singleLine = true, cursorBrush = SolidColor(c.rope),
        keyboardOptions = KeyboardOptions(KeyboardCapitalization.None, autoCorrectEnabled = false, imeAction = ImeAction.Send), keyboardActions = KeyboardActions { key("Enter"); t = "" }) { inner -> Box(Modifier.heightIn(min = 72.dp).border(1.5.dp, c.slack, round).padding(14.dp, 8.dp), Alignment.CenterStart) { inner() } }
    KEYS.chunked(4).forEach { row -> Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) { row.forEach { k -> val on = k in with
        Box(Modifier.weight(1f).heightIn(min = 60.dp).clip(round).background(if (on) c.rope else c.surface).clickable(role = Role.Button) { if (k !in HOLD) { key(k); t = "" } else if (on) { with = with - k; key(k) } else with = with + k }.semantics { contentDescription = k; if (k in HOLD) selected = on }, Alignment.Center) { T(SIGNS[k] ?: k, color = if (on) c.onRope else c.ink, bold = true) } } } }
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) { Btn("Backspace", Modifier.weight(1f), high = 64.dp, back = c.surface) { if (with.isEmpty() && t.isNotEmpty()) { val n = t.dropLast(if (t.last().isLowSurrogate()) 2 else 1); Far.say(p.fp, "type", "text" to "\b"); t = n } else key("Back") }; Btn("Enter", Modifier.weight(1f), high = 64.dp, back = c.surface) { key("Enter"); t = "" } }
    Soft("Ctrl, Alt and Super wait for the next key. Tap one twice to press it alone.")
}
