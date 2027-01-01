// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.killroy2nd.pcinterlink.app

import android.Manifest
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.provider.Settings
import android.text.format.DateFormat
import android.text.format.Formatter
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import io.github.killroy2nd.pcinterlink.*
import io.github.killroy2nd.pcinterlink.State
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import java.util.Date

private val NAV = listOf(Triple("home", "Home", "home"), Triple("files", "Files", "files"), Triple("messages", "Messages", "msg"), Triple("remote", "Remote", "remote"), Triple("settings", "Settings", "set"))
private val NAMES = mapOf("files" to "Files", "messages" to "Messages", "remote" to "Remote", "settings" to "Settings", "line" to "Connection")
private val KEEP = listOf(Triple("home", "Until I leave home", "Turns off when your phone leaves this Wi-Fi, comes back when you do"), Triple("hour", "For one hour", "Then it turns itself off"), Triple("always", "Always", "Uses a little more battery"))

/** Where the user is. */
class Here(page: String) {
    var page by mutableStateOf(page); var pick by mutableStateOf<String?>(null); var filter by mutableStateOf("all"); var edit by mutableStateOf<String?>(null); var ask by mutableStateOf<String?>(null)
    fun go(p: String) { page = p; edit = null }
}

private fun when_(at: Long): String {
    val s = now() - at; val d = Date(at * 1000); val day = { t: Long -> DateFormat.format("yyyyDDD", t * 1000).toString() }
    return when { s < 60 -> "just now"; s < 3600 -> "${s / 60} min ago"; day(at) == day(now()) -> "today, " + DateFormat.getTimeFormat(Link.app).format(d)
        day(at) == day(now() - 86400) -> "yesterday, " + DateFormat.getTimeFormat(Link.app).format(d); else -> DateFormat.getMediumDateFormat(Link.app).format(d) }
}
private fun size(n: Long) = Formatter.formatShortFileSize(Link.app, n)
private fun lineOf(p: Peer): String { val w = Link.why(p.fp); return if (Link.isOn(p.fp)) "on" else if (!p.line || w != null && w != Lost.Replaced && w != Lost.Closed) "off" else "trying" }
private fun stateWord(p: Peer) = when (lineOf(p)) { "on" -> "Connected"; "trying" -> "Connecting …"; else -> if (!p.line || Link.why(p.fp) == Lost.OffThere) "Turned off" else "Not connected" }
private fun keepWord(p: Peer) = when (p.keep) { "hour" -> p.until?.let { "Turns itself off in ${maxOf(1, (it - now() + 30) / 60)} minutes" } ?: "For one hour"; "always" -> "Stays on until you turn it off"; else -> "Stays on until you leave home" }
private fun typeIcon(n: String) = when (n.substringAfterLast('.', "").lowercase()) { "jpg", "jpeg", "png", "gif", "webp", "heic", "svg", "bmp", "avif" -> "img"; "mp4", "mkv", "webm", "mov", "avi", "mp3", "ogg", "flac", "wav", "m4a" -> "film"; "zip", "gz", "xz", "7z", "rar", "tar", "zst" -> "zip"; else -> "doc" }

@Composable fun Root(here: Here) {
    val sys = isSystemInDarkTheme(); Link.state()
    val light = when (Link.prefs.getString("theme", "")) { "light" -> true; "dark" -> false; else -> !sys }
    CompositionLocalProvider(LocalColors provides if (light) Light else Dark) {
        Box(Modifier.fillMaxSize().background(C.bg).safeDrawingPadding()) {
            when {
                Link.broken -> Column(Modifier.align(Alignment.Center).padding(24.dp), Arrangement.spacedBy(12.dp)) { H("This phone's key store does not answer", size = 28.sp); T("Without it there is no safe line. Restarting the phone mostly helps.") }
                Link.hub == null -> H("One moment …", Modifier.align(Alignment.Center), 26.sp, C.soft)
                Link.ringing -> Column(Modifier.align(Alignment.Center).padding(24.dp), Arrangement.spacedBy(20.dp), Alignment.CenterHorizontally) { Icon("ring", 90.dp, C.mark); H("Here I am!", size = 40.sp); Big("Stop ringing", "You found it", "ok") { Link.ring(false, "") } }
                Link.pairing != null -> PairPage(Link.pairing!!)
                Link.state().peers.isEmpty() -> First()
                Setup.blocked != null -> BlockedPage(Setup.blocked!!)
                Setup.now() != null -> SetupPage(Setup.now()!!)
                else -> Main(here)
            }
            Toast(Modifier.align(Alignment.BottomCenter))
        }
    }
}

@Composable private fun Toast(m: Modifier) {
    val w = Link.word ?: return
    LaunchedEffect(w) { delay(6000); if (Link.word === w) Link.word = null }
    Row(m.padding(12.dp, 0.dp, 12.dp, 90.dp).fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(C.ink).padding(16.dp, 8.dp, 8.dp, 8.dp).heightIn(min = 48.dp), verticalAlignment = Alignment.CenterVertically) {
        T(w.text, Modifier.weight(1f), color = C.bg, bold = true)
        if (w.button != null) Box(Modifier.heightIn(min = 48.dp).clickable { Link.word = null; w.press() }.padding(14.dp, 12.dp)) { T(w.button, color = C.bg, bold = true) }
    }
}

private fun LazyListScope.gap(h: Int = 2) = item { Spacer(Modifier.height(h.dp)) }

@Composable private fun Main(h: Here) {
    val s = Link.state(); val p = s.peer(h.pick ?: "") ?: s.peers.firstOrNull { Link.isOn(it.fp) } ?: s.peers.first()
    // stays with one device, so that a file never goes to another one because a line just broke
    LaunchedEffect(Link.isOn(p.fp)) { if (h.pick == null && Link.isOn(p.fp)) h.pick = p.fp }
    BackHandler(h.page != "home" || h.edit != null) { if (h.edit != null) h.edit = null else h.go("home") }
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { if (it.isNotEmpty()) Link.send(p.fp, it, true) }
    val send = { try { picker.launch(arrayOf("*/*")) } catch (_: Exception) { Link.say("This phone has no file picker") }; Unit }
    val tree = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { u -> if (u != null) Link.order { hub ->
        Link.app.contentResolver.takePersistableUriPermission(u, Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION); hub.change { x -> x.edit(h.ask ?: p.fp) { it.copy(folder = u.toString()) } } } }
    val folder = { q: Peer -> h.ask = q.fp; try { tree.launch(null) } catch (_: Exception) { Link.say("This phone has no folder picker") }; Unit }
    Column {
        Row(Modifier.fillMaxWidth().padding(18.dp, 14.dp, 14.dp, 10.dp).heightIn(min = 52.dp), verticalAlignment = Alignment.CenterVertically) {
            H(NAMES[h.page] ?: Link.app.getString(R.string.app_name), Modifier.weight(1f), 30.sp)
            if (h.page != "home" && h.page != "line") Row(Modifier.clip(RoundedCornerShape(26.dp)).background(C.surface).clickable { h.go("line") }.heightIn(min = 52.dp).padding(16.dp, 8.dp), Arrangement.spacedBy(8.dp), Alignment.CenterVertically) { Icon(if (Link.isOn(p.fp)) "taut" else "line", color = if (Link.isOn(p.fp)) C.ink else C.bad); T(p.name, Modifier.widthIn(max = 130.dp), bold = true, lines = 1) }
        }
        if (h.page == "remote") RemotePage(s, p, Modifier.weight(1f), { h.pick = it }) { Reconnect(p) }
        else LazyColumn(Modifier.weight(1f).fillMaxWidth().imePadding(), contentPadding = PaddingValues(16.dp, 4.dp, 16.dp, 24.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
            if (s.peers.size > 1 && h.page != "settings") item("who") { Segment(s.peers.take(4).map { it.fp to it.name }, p.fp) { h.pick = it } }
            Link.clip?.let { (from, text) -> item("clip") { Clip(s.peer(from)?.name ?: "the PC", text) } }
            when (h.page) {
                "files" -> files(h, s, p, send, folder)
                "messages" -> messages(p)
                "line" -> line(s, p)
                "settings" -> settings(h, s, p, folder)
                else -> home(h, s, p, send)
            }
        }
        Row(Modifier.fillMaxWidth().background(C.surface).padding(6.dp), Arrangement.spacedBy(4.dp)) { NAV.forEach { (k, l, i) -> val here = k == h.page
            Column(Modifier.weight(1f).clip(RoundedCornerShape(12.dp)).background(if (here) C.raised else Color.Transparent).clickable(role = Role.Tab) { h.go(k) }.semantics { selected = here }.padding(vertical = 9.dp), Arrangement.spacedBy(4.dp), Alignment.CenterHorizontally) { Icon(i, color = if (here) C.mark else C.soft); T(l, size = 14.sp, color = if (here) C.ink else C.soft, bold = true, lines = 1) } } }
    }
}

@Composable private fun Clip(from: String, text: String) = Card {
    T("Copied text from $from", bold = true); Soft(text, lines = 3)
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Btn("Put into clipboard", Modifier.weight(1f), kind = "go") { Link.app.getSystemService(ClipboardManager::class.java).setPrimaryClip(ClipData.newPlainText("text", text)); Link.clip = null }
        Btn("Drop it", kind = "line") { Link.clip = null }
    }
}

/** This phone, the rope, the other device. */
@Composable private fun Ends(s: State, p: Peer) {
    val m = Link.moving.values.firstOrNull { it.peer == p.fp }; val f = m?.let { if (it.size > 0) it.at.toFloat() / it.size else 1f }?.let { if (m.incoming) 1 - it else it }
    Row {
        Column(Modifier.width(96.dp), Arrangement.spacedBy(8.dp), Alignment.CenterHorizontally) { Picture(pictureOf(s.pic, s.kind), true); T(s.name, size = 15.sp, bold = true, center = true, lines = 1) }
        Rope(lineOf(p), f, Modifier.weight(1f).padding(top = 32.dp))
        Column(Modifier.width(96.dp), Arrangement.spacedBy(8.dp), Alignment.CenterHorizontally) { Picture(pictureOf(p.pic, p.kind.ifEmpty { "pc" }), true); T(p.name, size = 15.sp, bold = true, center = true, lines = 1) }
    }
}
@Composable private fun Reconnect(p: Peer) = when {
    Link.why(p.fp) == Lost.NotPaired -> Big("Add it again", "Takes half a minute", "plus") { Link.pairing = Pairing() }
    !p.line -> Big("Turn on again", "Connects at once if it is near", "again") { Link.order { it.setLine(p.fp, true) }; LineService.wanted(Link.app) }
    lineOf(p) == "trying" -> Big("Connecting …", "Usually takes a few seconds", "again", false) { }
    else -> Big("Reconnect", if (Link.isOn(p.fp)) "If something feels stuck" else "Try now", "again") { LineService.wanted(Link.app); LineService.search(); val on = Link.isOn(p.fp); Link.order { it.nudge(p.fp) }; if (on) Link.say("The line is fine") }
}

private fun LazyListScope.home(h: Here, s: State, p: Peer, send: () -> Unit) {
    val on = Link.isOn(p.fp)
    item { Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(22.dp)).background(C.surface).clickable { h.go("line") }.semantics { contentDescription = "Connection: ${stateWord(p)}" }.padding(16.dp, 18.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        Ends(s, p); Spacer(Modifier.height(10.dp)); H(stateWord(p), size = 26.sp, color = if (lineOf(p) == "off") C.bad else C.ink); Soft(if (on) keepWord(p) else if (lineOf(p) == "off") "Tap to see why" else "Usually takes a few seconds", center = true) } }
    if (!on) item { Reconnect(p) }
    item { val w = s.outs.count { it.peer == p.fp && it.problem == null }
        if (on) Big("Send a file", if (Link.moving.values.any { it.peer == p.fp && !it.incoming }) "On its way …" else "to ${p.name}", "up", press = send)
        else Btn(if (w > 0) "$w waiting. Send another" else "Send a file later", Modifier.fillMaxWidth(), "up", high = 64.dp, back = C.surface, press = send) }
    item { Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        Btn("Send copied text", Modifier.weight(1f), "clip", high = 64.dp, on = on, back = C.surface) { copied(p) }
        Btn("Ring ${p.name}", Modifier.weight(1f), "ring", high = 64.dp, on = on, back = C.surface) { Link.order { it.say(p.fp, msg("ring", "on" to true)) }; Link.say("${p.name} shows that you are looking for it") } } }
    if (!Link.staysAwake()) item { Awake() }
    item { H("My devices") }
    devices(h, s)
    item { Btn("Add a device", Modifier.fillMaxWidth(), "plus", "line") { Link.pairing = Pairing() } }
}
private fun copied(p: Peer) {
    val t = Link.app.getSystemService(ClipboardManager::class.java).primaryClip?.takeIf { it.itemCount > 0 }?.getItemAt(0)?.coerceToText(Link.app)?.toString()
    if (t.isNullOrEmpty()) { Link.say("There is no copied text"); return }
    if (t.encodeToByteArray().size > 100_000) { Link.say("That text is too long"); return }
    Link.order { Link.say(if (it.say(p.fp, msg("clip", "text" to t))) "Sent to ${p.name}" else "Not connected") }
}
@android.annotation.SuppressLint("BatteryLife") // the whole point of the app is a line that holds
@Composable private fun Awake() { val c = LocalContext.current; Card {
    T("Your phone may put the line to sleep", bold = true); Soft("To save battery, it cuts off apps nobody looks at. It asks once. Say “Allow”.")
    Btn("Let it stay awake", Modifier.fillMaxWidth(), "sun") { stayAwake(c) } } }
fun stayAwake(c: android.content.Context) = try { c.startActivity(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:" + c.packageName))) } catch (_: Exception) { c.startActivity(Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS)) }

private fun LazyListScope.devices(h: Here, s: State) {
    items(s.peers, { "d" + it.fp }) { q -> Device(h, q.fp, q.name, pictureOf(q.pic, q.kind.ifEmpty { "pc" }), stateWord(q)) }
    item("me") { Device(h, "me", s.name, pictureOf(s.pic, s.kind), "This phone") }
}
@Composable private fun Device(h: Here, k: String, name: String, pic: String, sub: String) = Card(gap = 12.dp, pad = PaddingValues(14.dp, 12.dp)) {
    val edit = h.edit == k; var n by remember(edit) { mutableStateOf(name) }
    fun save(p: String = "") { h.edit = null; Link.order { if (k == "me") it.setMe(n, p) else it.rename(k, n, p) } }
    Row(horizontalArrangement = Arrangement.spacedBy(14.dp), verticalAlignment = Alignment.CenterVertically) {
        Picture(pic)
        if (edit) { Field(n, Modifier.weight(1f), change = { n = it }, done = { save() }); Btn("Save", kind = "go") { save() } }
        else { Column(Modifier.weight(1f)) { T(name, size = 18.sp, bold = true, lines = 1); Soft(sub, lines = 2) }; IconBtn("pen", "Rename $name") { h.edit = k } }
    }
    if (edit) {
        Pictures(pic) { save(it) }
        if (k != "me") { var sure by remember { mutableStateOf(false) }; if (sure) Soft("It can no longer reach this phone. Files that are here stay here."); Btn(if (sure) "Yes, remove $name" else "Remove", Modifier.fillMaxWidth(), kind = "line") { if (sure) { h.edit = null; Link.order { it.forget(k) } } else sure = true } }
    }
}
@Composable private fun Pictures(now: String, pick: (String) -> Unit) = Row(Modifier.horizontalScroll(rememberScrollState()), Arrangement.spacedBy(8.dp)) { KINDS.forEach { k ->
    Box(Modifier.clip(RoundedCornerShape(17.dp)).background(if (k == now) C.rope else Color.Transparent).clickable { pick(k) }.semantics { contentDescription = "Picture: $k"; selected = k == now }.padding(3.dp)) { Picture(k) } } }

@Composable private fun Folder(p: Peer, folder: (Peer) -> Unit) = Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
    Column(Modifier.weight(1f), Arrangement.spacedBy(3.dp)) { Soft("Files from ${p.name} go to"); Place(Link.shelf.folderWords(p.folder, p.name)) }; Btn("Change") { folder(p) } }

private fun LazyListScope.files(h: Here, s: State, p: Peer, send: () -> Unit, folder: (Peer) -> Unit) {
    item { Btn("Send a file", Modifier.fillMaxWidth(), "up", "go", high = 68.dp, press = send) }
    item { Card { Folder(p, folder) } }
    item { Segment(listOf("all" to "All", "in" to "Received", "out" to "Sent"), h.filter) { h.filter = it } }
    val f = h.filter
    if (f != "in") items(s.outs, { it.id }) { o -> Live(o.id, o.name, "To ${s.peer(o.peer)?.name}, ${size(o.size)}", o.peer, o.problem?.let { problem(it, s.peer(o.peer)?.name ?: "the PC") }) }
    if (f != "out") items(s.ins, { "i" + it.id }) { i -> Live(i.id, i.name, "From ${s.peer(i.peer)?.name}, ${size(i.size)}", i.peer, null) }
    val past = s.past.asReversed().filter { it.ok && (f == "all" || (f == "in") == it.incoming) && !(it.incoming && it.place == Updates.file.path) }.take(200)
    if (past.isEmpty() && s.outs.isEmpty() && s.ins.isEmpty()) item { Card { Soft("Nothing here yet. Files you send or receive show up with the folder they went to.") } }
    items(past, { "p" + it.id + it.incoming }) { Gone(it, s.peer(it.peer)?.name ?: "a device") }
}
@Composable private fun FileHead(name: String, sub: String) = Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
    Box(Modifier.size(50.dp).background(C.raised, RoundedCornerShape(11.dp)), Alignment.Center) { Icon(typeIcon(name)) }; Column { T(name, bold = true, lines = 2); Soft(sub) } }
@Composable private fun Live(id: String, name: String, sub: String, peer: String, bad: String?) = Card {
    FileHead(name, sub); val m = Link.moving[id]
    if (bad != null) T(bad, color = C.bad, bold = true)
    else if (m != null && Link.isOn(peer)) { Bar(if (m.size > 0) m.at.toFloat() / m.size else 1f); Soft("${size(m.at)} of ${size(m.size)}") }
    else Soft(if (Link.isOn(peer)) "Goes next" else "Waits until you are connected")
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) { if (bad != null) Btn("Try again", Modifier.weight(1f)) { Link.order { it.retry(id) } }; Btn("Cancel", Modifier.weight(1f), kind = "line") { Link.order { it.cancel(id) } } }
}
@Composable private fun Gone(f: Past, who: String) = Card {
    FileHead(f.name, (if (f.incoming) "From " else "Sent to ") + who + ", " + when_(f.at))
    if (!f.incoming) { if (f.place.isNotEmpty()) Place(f.place, "On $who: ") } else {
        val at by produceState<Pair<Boolean, Placed?>>(false to null, f.place) { value = true to withContext(Dispatchers.IO) { Link.shelf.placed("", f.place, f.size) } }
        val x = at.second
        if (x != null) { Place(x.where); Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) { Btn("Open", Modifier.weight(1f)) { Link.open(f.place) }; Btn("Show in folder", Modifier.weight(1f)) { Link.show(x.where) } } }
        else if (at.first) Soft("Moved or deleted since")
    }
}

private fun LazyListScope.messages(p: Peer) {
    val seen = Link.prefs.getStringSet("seen", emptySet())!!.toList(); val quiet = Link.prefs.getStringSet("quiet", emptySet())!!
    val allowed = Notes.allowed(Link.app); val on = allowed && Link.pref("notes", false)
    // wanted here, but Android keeps it off: never allowed, or taken back in its settings
    listOf("notes" to (Link.pref("notes", false) && !allowed), "texts" to (Link.pref("texts", false) && Texts.there() && !Texts.allowed())).filter { it.second }.forEach { (k, _) -> item("blocked-$k") { Card(back = C.badBg) {
        H(if (k == "notes") "Android keeps the notifications off" else "Android keeps the text messages off"); T("You turned them on here, but Android does not let them through."); Btn("Show me how", Modifier.fillMaxWidth(), kind = "go") { Setup.blocked = k } } } }
    item { Soft("What may your devices show from this phone?") }
    item { TextSwitches(p) }
    item { val c = LocalContext.current; Card(gap = 0.dp) { val want = Link.pref("notes", false); SwitchRow("Notifications", if (on) "Only from the apps below" else if (want) "Blocked by Android" else "Your phone asks for permission first", want) { v -> if (v) Setup.askNotes(c) else { Link.keep("notes", false); Notes.set() } } } }
    if (on && Link.hub?.wantsNotes(p.fp) != true) item { Soft("Now turn them on in ${p.name} too: Messages, Show notifications.") }
    if (on) { item { H("Apps") }
        if (seen.isEmpty()) item { Soft("Apps show up here with their first notification.") }
        else item { Card(gap = 0.dp) { seen.map { it to Notes.label(Link.app, it) }.sortedBy { it.second.lowercase() }.forEachIndexed { i, (k, l) -> if (i > 0) Line(); SwitchRow(l, null, k !in quiet) { v -> Link.keep("quiet", if (v) quiet - k else quiet + k); Notes.set() } } } } }
}

@Composable private fun TextSwitches(p: Peer) {
    val c = LocalContext.current; val on = Texts.on(); val ask = rememberAskTexts()
    val askNames = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { Link.keep("names", it); Texts.set() }
    if (!Texts.there()) return Card { T("Text messages", bold = true); Soft("This device has no phone part, so there are none to show.") }
    Card(gap = 0.dp) {
        val want = Link.pref("texts", false); SwitchRow("Text messages", if (on) "Read and answer them on your PC" else if (want) "Blocked by Android" else "Your phone asks for permission first", want) { v -> if (v) ask() else { Link.keep("texts", false); Texts.set() } }
        if (on) { Line(); SwitchRow("With names from my contacts", "Without it your PC shows the numbers", Texts.names()) { v -> if (v && c.checkSelfPermission(Manifest.permission.READ_CONTACTS) != PackageManager.PERMISSION_GRANTED) askNames.launch(Manifest.permission.READ_CONTACTS) else { Link.keep("names", v); Texts.set() } }
            Line(); Soft(if (Link.hub?.wantsTexts(p.fp) != true) "Now turn them on in ${p.name} too: Messages, Texts." else "Answers go out from this phone and cost what a text costs. Your PC keeps no copy.", Modifier.padding(vertical = 12.dp)) }
    }
}

private fun LazyListScope.line(s: State, p: Peer) {
    val st = lineOf(p); val w = Link.why(p.fp); val n = p.name
    if (st != "off") item { Card { Ends(s, p); H(stateWord(p), Modifier.fillMaxWidth(), 26.sp, center = true); Soft(if (st == "on") keepWord(p) else "Usually takes a few seconds", Modifier.fillMaxWidth(), true) } }
    else item { Card(back = C.badBg) {
        Ends(s, p)
        val (a, b) = when { !p.line -> "You turned the line off" to "Nothing comes through until you turn it on again."; w == Lost.OffThere -> "$n turned the line off" to "Somebody turned it off on $n. Turn it on there again."
            w == Lost.NotPaired -> "$n does not know this phone any more" to "It was removed there. Add it again, your folders and settings stay."; w == Lost.Stranger -> "Another device answers instead" to "The address of $n now belongs to somebody else. Nothing was sent to them."
            Link.hub?.network == false -> "This phone is not in a Wi-Fi" to "The line comes back by itself once you are home."
            else -> "$n cannot be reached" to "It is turned off or asleep, or not in this Wi-Fi." }
        H(a, size = 25.sp, color = C.bad); T(b)
        if (p.line && w != Lost.OffThere && w != Lost.NotPaired && Link.hub?.network != false) { Step(1, "Look whether $n is on", "and in the same Wi-Fi."); Step(2, "Open ${Link.app.getString(R.string.app_name)} on $n.", ""); Step(3, "Press Reconnect.", "We also keep trying by ourselves.") }
        val k = s.outs.count { it.peer == p.fp && it.problem == null }; if (k > 0) T(if (k > 1) "$k files wait. Sending starts by itself once you are connected." else "1 file waits. Sending starts by itself once you are connected.", bold = true) } }
    item { Reconnect(p) }
    item { H("How long should it stay on?") }
    items(KEEP, { it.first }) { (k, a, b) -> Choice(a, b, p.keep == k) { Link.order { it.setKeep(p.fp, k) } } }
    if (st == "on") item { Btn("Turn off now", Modifier.fillMaxWidth(), kind = "line") { Link.order { it.setLine(p.fp, false) } } }
}

private fun LazyListScope.settings(h: Here, s: State, p: Peer, folder: (Peer) -> Unit) {
    item { H("My devices") }; devices(h, s)
    item { Btn("Add a device", Modifier.fillMaxWidth(), "plus", "line") { Link.pairing = Pairing() } }
    item { H("Received files") }
    item { Card { s.peers.forEach { Folder(it, folder); if (it.folder != null) Btn("Back to Download / ${it.name}", Modifier.fillMaxWidth(), kind = "line") { Link.order { x -> x.change { y -> y.edit(it.fp) { z -> z.copy(folder = null) } } } }; Line() }; SwitchRow("Tell me when a file arrives", null, Link.pref("tell", true)) { Link.keep("tell", it) } } }
    item { H("Stay connected to ${p.name}") }
    items(KEEP, { it.first }) { (k, a, b) -> Choice(a, b, p.keep == k) { Link.order { it.setKeep(p.fp, k) } } }
    if (!Link.staysAwake()) item { Awake() }
    item { Btn("Set up this phone", Modifier.fillMaxWidth(), "set", "line") { Setup.go(0) } }
    item { H("Look") }
    item { Segment(listOf("" to "Like the phone", "dark" to "Dark", "light" to "Light"), Link.prefs.getString("theme", "")!!) { Link.keep("theme", it) } }
    item { H("Updates") }; item { UpdateCard(s, p) }
    item { Soft("${Link.app.getString(R.string.app_name)} ${Link.app.getString(R.string.version)}. Free, and open to everyone (GPL 3.0 or later). No account, no adverts. Your data only travels between your own devices.") }
}

/** A newer copy of this app, from the PC or from GitHub. */
@Composable internal fun UpdateCard(s: State, p: Peer) = Card {
    val c = LocalContext.current; val u = Updates.now; val w = Modifier.fillMaxWidth(); Link.touched()
    T("${c.getString(R.string.app_name)} ${Updates.mine}", bold = true)
    if (!Updates.on) { Soft("Newer versions come from the store this app came from."); return@Card }
    val pc = (listOf(p) + s.peers).firstOrNull { Link.isOn(it.fp) && Updates.onPc(it.fp) != null }
    when (u.st) {
        "looking" -> Soft("Asking GitHub …")
        "loading" -> { T("Version ${u.version} is on its way …"); Bar(u.part ?: 0f) }
        "allow" -> { H("One yes first", size = 22.sp); T("Android wants to know whether ${c.getString(R.string.app_name)} may install apps. Turn it on there and come back. It is only used for its own updates."); Btn("Open that setting", w, kind = "go") { Updates.allow(c) } }
        "ready", "asking" -> { H("Version ${u.version} is here", size = 22.sp); Soft(u.words.ifEmpty { "Android asks you before it is installed. Your PC and your settings stay." }); Btn("Install", w, kind = "go") { Updates.install() } }
        else -> {
            if (u.st == "no") T(u.words, color = C.bad)
            if (pc != null) { H("Version ${Updates.onPc(pc.fp)} is on ${pc.name}", size = 22.sp); Soft("It comes over your own line, and Android asks you before it is installed."); Btn("Update", w, kind = "go") { Updates.ask(pc.fp) } }
            else if (u.st == "new") { H("Version ${u.version} is there", size = 22.sp); if (u.news.isNotEmpty()) Soft(u.news); Btn("Update", w, kind = "go") { Updates.load() } }
            else { if (u.st == "newest") Soft("No newer version yet. This is the newest."); Btn("Look for updates", w) { Updates.look() } }
        }
    }
    s.peers.firstOrNull { Link.isOn(it.fp) && newer(Updates.mine, Link.hub?.programs?.get(it.fp)?.first.orEmpty()) }?.let { Soft("${it.name} has version ${Link.hub?.programs?.get(it.fp)?.first}, older than this app. Look for updates there, too.") }
    SwitchRow("Look once a day", "Asks GitHub when you open the app. Nothing is loaded by itself", Link.pref("look", false)) { Link.keep("look", it) }
}

// ---- adding a PC ----

@Composable private fun First() = Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(22.dp, 40.dp), Arrangement.spacedBy(20.dp)) {
    Icon("taut", 56.dp, C.mark); H("Your phone and your PC, on one line", size = 38.sp); T("Send files both ways and always see where they went. No account, nothing leaves your home.", size = 18.sp)
    Big("Add a PC", "Takes about a minute", "plus") { Link.pairing = Pairing() }
    Step(1, "Open ${Link.app.getString(R.string.app_name)} on the PC", "and press “Add your phone”."); Step(2, "Point this phone at the code.", ""); Step(3, "Compare three words.", "Done.")
}

@Composable private fun PairPage(p: Pairing) {
    val c = LocalContext.current; BackHandler { leave(p) }
    Column(Modifier.fillMaxSize().imePadding().verticalScroll(rememberScrollState()).padding(20.dp, 16.dp), Arrangement.spacedBy(20.dp)) {
        Row(Modifier.fillMaxWidth(), Arrangement.spacedBy(8.dp), Alignment.CenterVertically) { (1..3).forEach { Box(Modifier.weight(1f).height(6.dp).background(if (it <= p.step) C.rope else C.line, RoundedCornerShape(3.dp))) }; if (p.step < 3) IconBtn("x", "Close") { leave(p) } }
        when (p.step) {
            1 -> {
                H("Point at the code on your PC", size = 34.sp)
                p.why?.let { T(when (it) { "refused_here" -> "You said the words differ. Nothing was linked."; "refused" -> "The PC said no. Nothing was linked."; "too_late" -> "That took too long."; "wrong_code", "no_code" -> "That was an old code. Point at the one that is on the screen now."
                    "unreachable" -> "The PC was not reached. Are both in the same Wi-Fi? Some guest networks keep devices apart."; "stranger" -> "Another device answered. Nothing was linked."; else -> "The line broke in between. Try again." }, color = C.bad, bold = true, size = 18.sp) }
                var may by remember { mutableStateOf(c.checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) }; var no by remember { mutableStateOf(false) }; var bad by remember { mutableStateOf(false) }
                val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { may = it; no = !it }
                LaunchedEffect(Unit) { if (!may) ask.launch(Manifest.permission.CAMERA) }
                if (p.busy) Card { H("Calling the PC …", size = 26.sp); Soft("Usually takes a few seconds") }
                else if (may && !bad) Box(Modifier.fillMaxWidth().aspectRatio(1f).clip(RoundedCornerShape(22.dp)).background(C.raised).clipToBounds(), Alignment.Center) { Scanner(Modifier.fillMaxWidth().wrapContentHeight(unbounded = true).aspectRatio(720f / 1280f), ::join) { bad = true } }
                else Card { T(if (bad) "The camera does not answer. Another app may be using it." else "Without the camera we cannot read the code. Pictures are not kept and go nowhere.", bold = true)
                    Btn("Try again", Modifier.fillMaxWidth(), kind = "go") { bad = false; if (!may) { if (no) c.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + c.packageName))) else ask.launch(Manifest.permission.CAMERA) } } }
                Soft("On the PC: open ${c.getString(R.string.app_name)} and press “Add your phone”. Both must be in the same Wi-Fi.")
            }
            2 -> {
                H("Same words on both?", size = 34.sp)
                p.words.forEach { Box(Modifier.fillMaxWidth().background(C.raised, RoundedCornerShape(12.dp)).padding(20.dp, 14.dp)) { H(it, size = 34.sp) } }
                T("If ${p.name.ifEmpty { "the PC" }} shows the same three words, it really is your PC and nobody sits in between.")
                if (p.yes) T("Now say yes on the PC too.", bold = true, size = 18.sp) else {
                    Btn("Yes, the same", Modifier.fillMaxWidth(), "ok", "go", high = 68.dp) { Link.pairing = p.copy(yes = true); Link.order { it.answer(true) } }
                    Btn("No, start over", Modifier.fillMaxWidth(), kind = "line", high = 64.dp) { Link.order { it.answer(false) } } }
            }
            else -> {
                val s = Link.state(); val o = s.peer(p.peer); H("What do you call them?", size = 34.sp)
                if (o != null) {
                    var a by remember { mutableStateOf(s.name) }; var b by remember { mutableStateOf(o.name) }; var pa by remember { mutableStateOf(pictureOf(s.pic, s.kind)) }; var pb by remember { mutableStateOf(pictureOf(o.pic, o.kind.ifEmpty { "pc" })) }; var touched by remember { mutableStateOf(false) }
                    LaunchedEffect(o.name) { if (!touched) b = o.name }
                    Card { Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) { Picture(pa, true); Column { Soft("This phone"); Field(a, focus = false, change = { a = it }) { } } }; Pictures(pa) { pa = it } }
                    Card { Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) { Picture(pb, true); Column { Soft("Your PC"); Field(b, focus = false, change = { b = it; touched = true }) { } } }; Pictures(pb) { pb = it; touched = true } }
                    Btn("Done, connect them", Modifier.fillMaxWidth(), kind = "go", high = 68.dp) {
                        Link.order { if (a != s.name || pa != s.pic) it.setMe(a, pa); if (touched) it.rename(o.fp, b, pb) }
                        Link.pairing = null }
                }
            }
        }
    }
}
fun join(code: Code) { Link.pairing = Pairing(busy = true, name = code.name); Link.aside { Link.hub?.join(code) } }
private fun leave(p: Pairing) { if (p.step == 2) Link.order { it.answer(false) }; Link.pairing = null }
