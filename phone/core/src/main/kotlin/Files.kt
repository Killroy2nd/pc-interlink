// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.killroy2nd.pcinterlink

import kotlinx.serialization.json.JsonObject
import java.io.IOException
import java.util.concurrent.ArrayBlockingQueue
import java.util.concurrent.TimeUnit

const val WINDOW = 2L * 1024 * 1024
private const val ACK = WINDOW / 4
private const val MAX_FILE = 1L shl 42
private const val MAX_OPEN = 200
private const val SPARE = 64L * 1024 * 1024
const val OLD = 14L * 24 * 3600
private const val TRIES = 5

/** Tells the screens how far a file is, a few times a second. */
private class Progress(val hub: Hub, val peer: String, val incoming: Boolean, val id: String, val name: String, val size: Long) {
    private var last = 0L
    fun at(n: Long) {
        val now = hub.ms()
        if (last == 0L || now - last > 200) { last = now; hub.fileEvent(peer, incoming, id, name, size, "moving", "at" to n) }
    }
}

/** Receiving a file, in its own thread, so a slow card never stops the line. */
internal class Receiver(private val hub: Hub, private val peer: String, private val id: String, private val wish: String, private val size: Long, private val app: Boolean, private val tell: (JsonObject) -> Unit) {
    private object Gone; private object Stop; private object Lost
    private val box = ArrayBlockingQueue<Any>(256)
    @Volatile private var lost = false
    @Volatile var over = false; private set

    fun piece(p: Piece) = over || box.offer(p)
    fun end(sha: String) { box.offer(sha) }
    fun gone() { box.offer(Gone) }
    fun stop() { box.offer(Stop) }
    fun lineLost() { lost = true; box.offer(Lost) }

    fun run() {
        try {
            // an earlier line may still be writing the last pieces of this very file
            synchronized(hub.fileLock(peer, id)) {
                val p = take() ?: return
                tell(msg("done", "id" to id, "name" to p.name, "where" to p.where))
            }
        } catch (e: Trouble) {
            tell(msg("fail", "id" to id, "why" to e.why))
            if (e.why != "busy" && e.why != "cancelled") hub.fileEvent(peer, true, id, wish, size, "failed", "why" to e.why, "app" to (app && hub.cfg.renews))
        } catch (e: Exception) {
            // whatever it is: it ends this one file, not the app, and the sender does not try it for ever
            e.printStackTrace()
            tell(msg("fail", "id" to id, "why" to "bad")); hub.fileEvent(peer, true, id, wish, size, "failed", "why" to "bad", "app" to (app && hub.cfg.renews))
        } finally { over = true }
    }

    /** null: line lost; the part stays and is continued later. */
    private fun take(): Placed? {
        val s = hub.state
        s.past.findLast { it.incoming && it.peer == peer && it.id == id }?.let {
            if (!it.ok) throw Trouble("cancelled")
            return Placed(it.place, it.name, hub.whereOf(peer, it))
        }
        if (size > MAX_FILE) throw Trouble("bad")
        var rec = s.incoming(peer, id)
        // finish what a crash interrupted
        if (rec?.placing != null) hub.cfg.shelf.placed(rec.part, rec.placing!!, rec.size)?.let { return hub.placed(rec!!, it) }
        val shelf = hub.cfg.shelf
        var part = if (rec != null && rec.size == size) try { shelf.open(rec.part) } catch (_: IOException) { null } else null
        if (part != null && part.size > size) { part.close(); shelf.drop(rec!!.part); part = null }
        if (part == null) {
            if (s.ins.count { it.peer == peer } >= MAX_OPEN) throw Trouble("busy")
            val p = s.peer(peer) ?: throw Trouble("cancelled")
            val name = Names.clean(wish)
            val n = In(id, peer, name, size, (if (app && hub.cfg.renews) shelf.beginApp(p, id) else null) ?: shelf.begin(p, id, name), at = now())
            hub.change { it.without(n).copy(ins = it.without(n).ins + n) }
            rec = n
            part = shelf.open(n.part) ?: throw Trouble("folder")
        }
        val r = rec!!
        fun dropPart() { shelf.drop(r.part); hub.change { it.without(r) } }
        try {
            part.use { f ->
                var at = f.size
                if (shelf.free(r.part) < (size - at) + minOf(SPARE, (size - at) / 20)) throw Trouble("space")
                val sum = java.security.MessageDigest.getInstance("SHA-256")
                f.hash(sum)
                tell(msg("accept", "id" to id, "from" to at))
                val prog = Progress(hub, peer, true, id, r.name, size); prog.at(at)
                var acked = at
                while (true) {
                    if (lost) { return null }
                    // confirm as soon as nothing more is waiting: the sender measures its pace by this
                    val c = box.poll() ?: run {
                        if (at > acked) { acked = at; tell(msg("ack", "id" to id, "at" to at)) }
                        box.take()
                    }
                    when (c) {
                        Lost -> return null
                        Gone -> { hub.fileEvent(peer, true, id, r.name, size, "cancelled"); throw Trouble("cancelled") }
                        Stop -> throw Trouble("cancelled")
                        is Piece -> {
                            val n = c.data.size
                            if (c.at != at || n > size - at || at + n > acked + WINDOW) throw Trouble("bad")
                            f.add(c.data); sum.update(c.data); at += n
                            if (at - acked >= ACK) { acked = at; tell(msg("ack", "id" to id, "at" to at)) }
                            prog.at(at)
                        }
                        is String -> {
                            if (at != size || sum.digest().hex() != c) throw Trouble("checksum")
                            f.sync()
                            break
                        }
                    }
                }
            }
        } catch (e: Exception) { dropPart(); throw e as? Trouble ?: Trouble("folder") } // do not leave a full disk behind
        val p = try { shelf.place(r.part, r.name) { to -> hub.change { s -> s.copy(ins = s.ins.map { if (it.peer == peer && it.id == id) it.copy(placing = to) else it }) } } }
        catch (e: IOException) { throw e as? Trouble ?: Trouble("folder") }
        return hub.placed(r, p)
    }
}

/** Sending: one file after the other, each until the receiver says "done". */
internal class Outbox(private val hub: Hub, private val peer: String, private val line: Session) {
    private class End(val kind: Char, val why: String = "", val v: JsonObject? = null) : Exception(null, null, false, false)
    // kinds: d done, f failed there, g taken back here, c changed here, h cannot be read here, l line lost

    private fun next() = hub.state.outs.find { it.peer == peer && it.problem == null }

    fun run() {
        try {
            while (line.alive) {
                val seen = hub.fileBell(peer)
                val job = next() ?: run { hub.waitFiles(peer, seen, 1000); null } ?: continue
                val e = try { one(job); continue } catch (e: End) { e } catch (e: InterruptedException) { throw e } catch (e: Exception) { e.printStackTrace(); End('h', "unreadable") }
                if (!after(job, e)) return
            }
        } catch (_: InterruptedException) { }
    }

    private fun after(o: Out, e: End): Boolean {
        fun ev(state: String, vararg more: Pair<String, Any?>) = hub.fileEvent(peer, false, o.id, o.name, o.size, state, *more)
        fun over(ok: Boolean, place: String) = hub.change { s -> s.copy(outs = s.outs.filterNot { it.id == o.id }).remember(Past(o.id, peer, false, o.name, o.size, place, now(), ok)) }
        when {
            e.kind == 'l' -> return false
            e.kind == 'd' -> { val w = e.v!!.text("where").take(300); over(true, w); ev("done", "where" to w, "saved" to e.v["name"]) }
            e.kind == 'g' -> { line.tell(msg("cancel", "id" to o.id)); ev("cancelled") }
            e.why == "cancelled" -> { over(false, ""); ev("cancelled", "why" to "there") }
            e.why == "busy" -> Thread.sleep(3000)
            e.why == "checksum" && o.tries < TRIES -> hub.change { s -> s.editOut(o.id) { it.copy(tries = it.tries + 1) } }
            e.kind == 'c' && o.tries < TRIES -> {
                // the receiver must not glue old and new together: new id
                line.tell(msg("cancel", "id" to o.id))
                try {
                    val l = hub.cfg.shelf.look(o.ref); val id = random(16).hex()
                    hub.change { s -> s.editOut(o.id) { it.copy(id = id, size = l.size, mtime = l.mtime, tries = it.tries + 1) } }
                    hub.event("file_again", "old" to o.id, "id" to id)
                } catch (_: Trouble) { }
                Thread.sleep(300)
            }
            else -> { val w = if (e.kind == 'c') "changing" else e.why.take(20); hub.change { s -> s.editOut(o.id) { it.copy(problem = w) } }; ev("failed", "why" to w) }
        }
        return true
    }

    private fun gone(id: String) = hub.state.outs.none { it.id == id }

    /** Next word of the receiver about this file. */
    private fun reply(id: String): JsonObject {
        while (true) {
            val v = line.replies.poll(100, TimeUnit.MILLISECONDS)
            if (!line.alive) throw End('l')
            if (gone(id)) throw End('g')
            if (v != null && v.text("id") == id) return v
        }
    }

    private fun one(o: Out): Nothing {
        val shelf = hub.cfg.shelf
        fun unchanged() { val l = try { shelf.look(o.ref) } catch (e: Trouble) { throw End('h', e.why) }; if (l.size != o.size || l.mtime != o.mtime) throw End('c') }
        unchanged()
        var acked = 0L
        fun hearAny(v: JsonObject) { when (v.text("t")) {
            "ack" -> acked = maxOf(acked, v.count("at") ?: 0)
            "done" -> throw End('d', v = v)
            "fail" -> throw End('f', v.text("why").ifEmpty { "bad" })
        } }
        val file = try { shelf.read(o.ref) } catch (e: Trouble) { throw End('h', e.why) }
        file.use { f ->
            // through the same queue as the pieces: an offer that overtakes the last pieces of a broken attempt would mix the two
            try { line.piece(Msg(msg("offer", "id" to o.id, "name" to o.name, "size" to o.size))) } catch (_: IOException) { throw End('l') }
            var v = reply(o.id)
            while (v.text("t") != "accept") { hearAny(v); v = reply(o.id) }
            var at = v.count("from")?.takeIf { it <= o.size } ?: throw End('f', "bad")
            acked = at
            val pace = Pace(WINDOW)
            fun hear(v: JsonObject) { hearAny(v); pace.confirmed(acked) }
            val prog = Progress(hub, peer, false, o.id, o.name, o.size)
            val sum = java.security.MessageDigest.getInstance("SHA-256")
            try { sum.feed(f, at) } catch (_: IOException) { throw End('c') }
            while (at < o.size) {
                while (true) { val r = line.replies.poll() ?: break; if (r.text("id") == o.id) hear(r) }
                if (gone(o.id)) throw End('g')
                val want = minOf(o.size - at, pace.piece.toLong()).toInt()
                if (at + want > acked + pace.window) { hear(reply(o.id)); continue }
                val b = ByteArray(want); var n = 0
                try { while (n < want) { val r = f.read(b, n, want - n); if (r < 0) throw End('c'); n += r } } catch (_: IOException) { throw End('c') }
                sum.update(b)
                try { line.piece(Piece(o.id, at, b)) } catch (_: IOException) { throw End('l') }
                at += want; pace.sent(at); prog.at(at)
            }
            unchanged()
            // through the same queue as the pieces, so that it cannot overtake them
            try { line.piece(Msg(msg("end", "id" to o.id, "sha" to sum.digest().hex()))) } catch (_: IOException) { throw End('l') }
            while (true) hear(reply(o.id))
        }
        @Suppress("UNREACHABLE_CODE") error("")
    }
}
