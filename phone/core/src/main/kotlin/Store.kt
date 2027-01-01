// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.killroy2nd.pcinterlink

import kotlinx.serialization.json.*
import java.io.File
import java.io.FileOutputStream
import java.io.IOException

/* What must survive a restart: devices, folders, waiting files, what went where. */

data class Peer(val fp: String, val name: String, val kind: String = "", val pic: String = "", val addrs: List<String> = emptyList(),
                /** chosen folder in the words of [Shelf]; null: a folder with the device's name */
                val folder: String? = null, val line: Boolean = true,
                /** "home", "hour" or "always"; set at; for "hour": until when */
                val keep: String = "home", val keepAt: Long = 0, val until: Long? = null,
                /** a new name it was given here and does not know yet */ val rename: String? = null)

/** On its way out. Stays until it has arrived or the user gives up. */
data class Out(val id: String, val peer: String, val ref: String, val name: String, val size: Long, val mtime: Long,
               val tries: Int = 0, /** set: waits for the user */ val problem: String? = null)

/** On its way in. [placing]: set just before the finished file gets its final name. */
data class In(val id: String, val peer: String, val name: String, val size: Long, val part: String, val placing: String? = null, val at: Long)

data class Past(val id: String, val peer: String, val incoming: Boolean, val name: String, val size: Long, val place: String, val at: Long, val ok: Boolean)

data class State(val name: String = "", val kind: String = "", val pic: String = "", val peers: List<Peer> = emptyList(),
                 val outs: List<Out> = emptyList(), val ins: List<In> = emptyList(), val past: List<Past> = emptyList()) {
    fun peer(fp: String) = peers.find { it.fp == fp }
    fun edit(fp: String, f: (Peer) -> Peer) = copy(peers = peers.map { if (it.fp == fp) f(it) else it })
    fun editOut(id: String, f: (Out) -> Out) = copy(outs = outs.map { if (it.id == id) f(it) else it })
    fun incoming(peer: String, id: String) = ins.find { it.peer == peer && it.id == id }
    fun without(i: In) = copy(ins = ins.filterNot { it.peer == i.peer && it.id == i.id })
    fun remember(p: Past) = copy(past = (past + p).takeLast(2000))
}

private fun row(vararg p: Pair<String, Any?>) = buildJsonObject { p.forEach { (k, v) -> put(k, json(v)) } }
private val JsonObject.list get() = { k: String -> (this[k] as? JsonArray).orEmpty().map { it.jsonObject } }
private fun JsonObject.maybe(k: String) = (this[k] as? JsonPrimitive)?.contentOrNull

fun State.toJson() = row("name" to name, "kind" to kind, "pic" to pic,
    "peers" to peers.map { row("fp" to it.fp, "name" to it.name, "kind" to it.kind, "pic" to it.pic, "addrs" to it.addrs, "folder" to it.folder, "line" to it.line, "keep" to it.keep, "keep_at" to it.keepAt, "until" to it.until, "rename" to it.rename) },
    "outs" to outs.map { row("id" to it.id, "peer" to it.peer, "path" to it.ref, "name" to it.name, "size" to it.size, "mtime" to it.mtime, "tries" to it.tries, "problem" to it.problem) },
    "ins" to ins.map { row("id" to it.id, "peer" to it.peer, "name" to it.name, "size" to it.size, "part" to it.part, "placing" to it.placing, "at" to it.at) },
    "past" to past.map { row("id" to it.id, "peer" to it.peer, "incoming" to it.incoming, "name" to it.name, "size" to it.size, "place" to it.place, "at" to it.at, "ok" to it.ok) })

private fun stateFrom(o: JsonObject) = State(o.text("name"), o.text("kind"), o.text("pic"),
    o.list("peers").map { Peer(it.text("fp"), it.text("name"), it.text("kind"), it.text("pic"), (it["addrs"] as JsonArray).map { a -> a.jsonPrimitive.content }, it.maybe("folder"), it.yes("line"),
        it.maybe("keep") ?: "home", it.count("keep_at") ?: 0, it.count("until"), it.maybe("rename")) },
    o.list("outs").map { Out(it.text("id"), it.text("peer"), it.text("path"), it.text("name"), it["size"]!!.jsonPrimitive.long, it["mtime"]!!.jsonPrimitive.long, it["tries"]!!.jsonPrimitive.int, it.maybe("problem")) },
    o.list("ins").map { In(it.text("id"), it.text("peer"), it.text("name"), it["size"]!!.jsonPrimitive.long, it.text("part"), it.maybe("placing"), it["at"]!!.jsonPrimitive.long) },
    o.list("past").map { Past(it.text("id"), it.text("peer"), it.yes("incoming"), it.text("name"), it["size"]!!.jsonPrimitive.long, it.text("place"), it["at"]!!.jsonPrimitive.long, it.yes("ok")) })

class Store(private val dir: File) {
    private val file = File(dir, "state.json")
    @Volatile var st = load(); private set
    /** the last save failed (full memory, mostly) */
    @Volatile var unsaved = false; private set

    private fun load(): State {
        if (!file.exists()) return State()
        return try { stateFrom(Json.parseToJsonElement(file.readText()).jsonObject) } catch (e: IOException) { throw e } catch (e: Exception) {
            file.renameTo(File(dir, "state.broken.json")); State() // should never happen; keep it for a look
        }
    }

    /** Every change goes through here and is on the disk when this returns. */
    @Synchronized fun change(f: (State) -> State): State {
        val new = f(st)
        if (new == st && !unsaved) return st
        st = new
        unsaved = try { writePrivate(file, new.toJson().toString().encodeToByteArray()); false } catch (e: IOException) { true }
        return new
    }
}

/** Written beside, then moved into place. */
fun writePrivate(to: File, data: ByteArray) {
    val tmp = File(to.path + ".new")
    tmp.delete()
    FileOutputStream(tmp).use {
        tmp.setReadable(false, false); tmp.setReadable(true, true); tmp.setWritable(false, false); tmp.setWritable(true, true)
        it.write(data); it.fd.sync()
    }
    if (!tmp.renameTo(to)) throw IOException("could not move ${to.name} into place")
}
