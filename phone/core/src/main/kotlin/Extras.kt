// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.killroy2nd.pcinterlink

import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.longOrNull

/* Everything on the line that is not a file: names, how long to stay, ringing, notifications, copied text. */

private const val HOUR = 3600L
private val MODES = setOf("home", "hour", "always")
internal fun JsonObject.word(k: String) = text(k).takeIf { it.length <= 16 && it.all { c -> c in 'a'..'z' } } ?: ""
fun JsonObject.yes(k: String) = (this[k] as? JsonPrimitive)?.booleanOrNull == true

/** A message that the line itself does not know. The app reads the rest from the events. */
internal fun Hub.heard(p: String, v: JsonObject) {
    when (v.text("t")) {
        "hello" -> introduced(p, v)
        "rename" -> setMe(v.text("name"), v.word("pic"))
        "keep" -> takeKeep(p, v)
        "clip" -> v.text("text").let { if (it.isNotEmpty() && it.length <= 100_000) event("clip", "peer" to p, "text" to it) }
        "ring" -> event("ring", "peer" to p, "on" to v.yes("on"))
        "note_answer", "note_close" -> event(v.text("t"), "peer" to p, "id" to v.text("id"), "text" to v.text("text"))
        else -> event("msg", "peer" to p, "msg" to v)
    }
}

/** This phone's own name and picture; all connected devices hear of it. */
fun Hub.setMe(name: String, pic: String = "") {
    change { it.copy(name = Names.device(name, it.name), pic = pic.ifEmpty { it.pic }) }
    event("me")
    state.peers.forEach { say(it.fp, helloFor(it.fp)) }
}

/** "1.2.3", or nothing. */
fun versionOf(s: String?) = s?.takeIf { Regex("\\d{1,3}\\.\\d{1,2}\\.\\d{1,2}").matches(it) } ?: ""
/** Is a newer than b? Nothing is never newer. */
fun newer(a: String, b: String): Boolean {
    fun n(s: String): Int = s.split('.').fold(0) { x, y -> x * 1000 + y.toInt() }
    return versionOf(a).isNotEmpty() && versionOf(b).isNotEmpty() && n(a) > n(b)
}

/** The highest version of the protocol this program speaks. */
const val SPEAKS = 1L
/** Both sides use the highest version that both know. Somebody newer is welcome: the newer one keeps to
 *  what the older one knows. Without a number, or with nonsense, it is the first version. */
fun agreed(v: JsonElement?): Long { val p = v as? JsonPrimitive; return (if (p == null || p.isString) null else p.longOrNull)?.takeIf { it > 0 }?.coerceAtMost(SPEAKS) ?: 1 }
fun Hub.version(p: String) = versions[p] ?: 0

/** What a hello says about the other side: its name, its wishes. */
internal fun Hub.introduced(p: String, hello: JsonObject) {
    versions[p] = agreed(hello["v"])
    val name = Names.device(hello.text("name"), "New device")
    change { s -> s.edit(p) { o ->
        // renamed here while it was away, and it does not know yet
        if (o.rename != null && o.rename != name) o.copy(kind = hello.word("kind"))
        else o.copy(name = name, kind = hello.word("kind"), pic = hello.word("pic"), rename = null)
    } }
    val o = state.peer(p) ?: return
    if (o.rename != null) say(p, msg("rename", "name" to o.rename, "pic" to o.pic))
    (hello["keep"] as? JsonObject)?.let { takeKeep(p, it) }
    (hello["want"] as? JsonObject)?.let { w -> wishes[p] = w.yes("notes"); wishTexts[p] = w.yes("texts"); event("want", "peer" to p, "notes" to w.yes("notes")) }
    programs[p] = (hello["app"] as? JsonObject).let { versionOf(it?.text("version")) to versionOf(it?.text("phone")) }
    allowed[p] = (hello["may"] as? JsonObject)?.let { m -> setOf("control", "power").filterTo(HashSet()) { m.yes(it) } }.orEmpty()
    event("peer", "peer" to p, "v" to version(p))
}

/** The name belongs to the device: changed here, it changes there too. */
fun Hub.rename(p: String, name: String, pic: String = "") {
    change { s -> s.edit(p) { o -> Names.device(name, o.name).let { o.copy(name = it, rename = it, pic = pic.ifEmpty { o.pic }) } } }
    val o = state.peer(p) ?: return
    say(p, msg("rename", "name" to o.name, "pic" to o.pic))
    event("peer", "peer" to p, "v" to version(p))
}

fun Hub.setKeep(p: String, mode: String) {
    if (mode !in MODES) return
    change { s -> s.edit(p) { it.copy(keep = mode, keepAt = maxOf(now(), it.keepAt + 1) /* newer than the last one in any case: the other side only takes what is newer */, until = if (mode == "hour") now() + HOUR else null) } }
    state.peer(p)?.let { say(p, keepWords(it)) }
    event("peer", "peer" to p, "v" to version(p))
}
internal fun keepWords(o: Peer) = msg("keep", "mode" to o.keep, "at" to o.keepAt, "left" to o.until?.let { maxOf(0, it - now()) })

/** Set on either side; the newer wish counts. */
private fun Hub.takeKeep(p: String, v: JsonObject) {
    val mode = v.text("mode"); val at = v.count("at") ?: 0; val left = minOf(v.count("left") ?: HOUR, HOUR)
    if (mode !in MODES || at > now() + 2 * HOUR || at <= (state.peer(p)?.keepAt ?: return)) return
    change { s -> s.edit(p) { it.copy(keep = mode, keepAt = at, until = if (mode == "hour") now() + left else null) } }
    event("peer", "peer" to p, "v" to version(p))
}

/** Ends lines whose hour is over. */
internal fun Hub.watchHours() = state.peers.filter { it.line && it.until != null && it.until <= now() }.forEach { setLine(it.fp, false) }

/** May this phone control that PC, or turn it off? The PC says so; here it only decides what the screen shows. */
fun Hub.may(p: String, what: String) = what in allowed[p].orEmpty()

/** The same for text messages. */
fun Hub.wantsTexts(p: String) = wishTexts[p] == true

/** Notifications go only to devices that asked for them. */
fun Hub.wantsNotes(p: String) = wishes[p] == true
