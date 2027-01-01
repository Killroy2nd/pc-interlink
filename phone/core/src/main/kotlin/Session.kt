// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.killroy2nd.pcinterlink

import kotlinx.serialization.json.JsonObject
import java.io.BufferedOutputStream
import java.io.Closeable
import java.io.IOException
import java.net.InetSocketAddress
import java.net.Socket
import java.util.concurrent.ArrayBlockingQueue
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit
import javax.net.ssl.SSLSocket

fun InetSocketAddress.asText() = address.hostAddress!!.substringBefore('%').let { if (':' in it) "[$it]:$port" else "$it:$port" }

/** An open, encrypted connection. Closing goes to the bare socket, because closing TLS can hang. */
internal class Call(val raw: Socket, tls: SSLSocket, val at: InetSocketAddress) : Closeable {
    val read = FrameReader(tls.inputStream)
    val out = BufferedOutputStream(tls.outputStream, 80 * 1024)
    fun send(v: JsonObject) = synchronized(out) { out.put(Msg(v)); out.flush() }
    override fun close() { try { raw.close() } catch (_: IOException) { } }

    /** So that the last message really arrives: say it is over, then wait a moment for the other side. */
    fun lastWords() {
        try { raw.shutdownOutput(); raw.soTimeout = 500; while (true) read.next() } catch (_: Exception) { }
        close()
    }
}

/** Why there is no line. Said to the user in plain words by the screens. */
enum class Lost(val word: String, /** calling again makes no sense before a person does something */ val rest: Boolean = false) {
    Silent("silent"), Closed("closed"), OffThere("off_there", true), OffHere("off_here", true), NotPaired("not_paired", true),
    Replaced("replaced"), Unreachable("unreachable"), Stranger("stranger"), Bad("bad");

    companion object {
        fun fromBye(v: JsonObject) = when (v.text("why")) { "off" -> OffThere; "not_paired" -> NotPaired; "replaced" -> Replaced; else -> Closed }
        fun from(e: Throwable) = when (e) {
            is Broken -> Bad
            is java.net.SocketTimeoutException, is java.net.NoRouteToHostException -> Silent
            else -> Closed
        }
    }
}

/** One line to one known device, from "hello" to its end. */
internal class Session(private val hub: Hub, private val peer: String, private val call: Call, private val iCalled: Boolean) {
    private val told = LinkedBlockingQueue<Any>()        // short messages
    private val pieces = ArrayBlockingQueue<Frame>(4)    // pieces of files
    private val doorbell = java.util.concurrent.Semaphore(0)
    val replies = LinkedBlockingQueue<JsonObject>()
    private val incoming = ConcurrentHashMap<String, Receiver>()
    @Volatile private var heard = 0L
    @Volatile private var asked: LongArray? = null       // asked at, must hear until
    @Volatile private var end: Lost? = null
    @Volatile private var running = true
    private var count = 0L

    fun tell(v: JsonObject) { told.add(Msg(v)); doorbell.release() }
    fun piece(f: Frame) {
        while (!pieces.offer(f, 200, TimeUnit.MILLISECONDS)) if (!running) throw IOException("over")
        doorbell.release()
    }
    val alive get() = running

    /** Ends the line; the first reason given counts. */
    fun stop(why: Lost, word: String? = null) {
        synchronized(this) { if (end == null) end = why }
        if (word == null) { running = false; call.close(); return }
        tell(msg("bye", "why" to word))
        hub.later(1000) { running = false; call.close() }
    }
    fun stopFile(id: String) { incoming.remove(id)?.stop() }

    /** Somebody did something and expects an effect: if it was quiet for a while, find out whether the line lives. */
    fun doubt() { if (hub.ms() > heard + 2000) probe() }

    /** Somebody suspects that the line is dead: ask now. */
    fun probe() {
        val now = hub.ms(); val until = now + hub.cfg.timing.probe
        asked = longArrayOf(now, minOf(until, asked?.get(1) ?: until))
        tell(msg("ping", "n" to ++count))
        hub.later(hub.cfg.timing.probe + 20) { watch() }
    }

    private fun watch() {
        if (!running) return
        val t = hub.cfg.timing; val now = hub.ms(); val a = asked
        if (a != null) { if (heard >= a[0]) asked = null else if (now > a[1]) stop(Lost.Silent) }
        else if (now > heard + hub.idle) { asked = longArrayOf(now, now + t.answer); tell(msg("ping", "n" to ++count)) }
    }

    private fun write() {
        try {
            val out = call.out
            while (running) {
                doorbell.acquire()
                // short messages always go before pieces of files
                val f = (told.poll() ?: pieces.poll() ?: continue) as Frame
                synchronized(out) { out.put(f); if (told.isEmpty() && pieces.isEmpty()) out.flush() }
                if (f is Msg && f.t == "bye") { synchronized(out) { out.flush() }; call.raw.shutdownOutput(); return }
            }
        } catch (_: InterruptedException) { } catch (e: Exception) { if (end == null) hub.later(200) { stop(Lost.from(e)) } }
    }

    /** [first]: the other side's hello, if it was read already. Our own hello is out. */
    fun run(first: JsonObject?): Lost {
        var installed = false
        val threads = ArrayList<Thread>()
        try {
            val hello = hub.deadline(call, 8000) {
                val h = first ?: wait("hello")
                // the smaller fingerprint decides which line counts
                val mine = hub.me.fp < peer
                if (!mine) wait("welcome")
                call.read.maxJson = MAX_JSON; call.read.pieces = true
                heard = hub.ms()
                if (!hub.install(peer, this)) return Lost.NotPaired
                installed = true
                if (mine) call.send(msg("welcome"))
                h
            }
            threads += hub.thread("write", ::write)
            hub.greeted(peer, hello, call.at, iCalled)
            threads += hub.thread("send files") { Outbox(hub, peer, this).run() }
            val every = (hub.cfg.timing.idle / 4).coerceIn(20, 5000)
            val tick = hub.every(every) { watch() }
            try { while (true) handle(call.read.next { heard = hub.ms() }) } finally { tick.cancel(false) }
        } catch (e: Ended) { synchronized(this) { if (end == null || e.why != Lost.Closed) end = e.why }
        } catch (e: Exception) { synchronized(this) { if (end == null) end = if (hub.timedOut(call)) Lost.Silent else Lost.from(e) } }
        running = false
        call.close()
        threads.forEach { it.interrupt() }
        incoming.values.forEach { it.lineLost() }
        // the sender must be off its file before a new line may continue it
        threads.forEach { if (it !== Thread.currentThread()) it.join(5000) }
        if (installed) hub.remove(peer, this, end!!)
        return end!!
    }

    private class Ended(val why: Lost) : IOException()

    private fun wait(t: String): JsonObject {
        val f = call.read.next() as? Msg ?: throw Ended(Lost.Bad)
        if (f.t == "bye") throw Ended(Lost.fromBye(f.v))
        if (f.t != t) throw Ended(Lost.Bad)
        return f.v
    }

    private fun handle(f: Frame) {
        if (f is Piece) {
            // no such file: it was cancelled a moment ago
            if (incoming[f.id]?.piece(f) == false) throw Ended(Lost.Bad) // ignores the window
            return
        }
        val v = (f as Msg).v; val id = v.text("id")
        when (f.t) {
            "ping" -> tell(msg("pong", "n" to v["n"]))
            "pong", "welcome" -> {}
            "bye" -> throw Ended(Lost.fromBye(v))
            "offer" -> {
                val size = v.count("size")
                if (!isId(id) || size == null || v["name"] == null) throw Ended(Lost.Bad)
                incoming.values.removeIf { it.over }
                if (incoming.size >= 4) { tell(msg("fail", "id" to id, "why" to "busy")); return }
                incoming[id] = Receiver(hub, peer, id, v.text("name"), size, v.yes("app"), ::tell).also { r -> hub.thread("receive", r::run) }
            }
            "end" -> incoming.remove(id)?.end(v.text("sha"))
            "cancel" -> if (isId(id)) incoming.remove(id)?.gone() ?: hub.forgetPart(peer, id)
            "accept", "ack", "done", "fail" -> replies.add(v)
            else -> hub.heard(peer, v)
        }
    }
}
