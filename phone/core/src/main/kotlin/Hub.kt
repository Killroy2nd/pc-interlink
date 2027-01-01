// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.killroy2nd.pcinterlink

import kotlinx.serialization.json.JsonObject
import java.io.File
import java.io.IOException
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.NetworkInterface
import java.net.ServerSocket
import java.net.Socket
import java.security.MessageDigest
import java.util.Base64
import java.util.concurrent.*

fun now() = System.currentTimeMillis() / 1000

/** Milliseconds. */
class Timing(
    /** nothing heard for this long: ask */ val idle: Long = 20_000,
    /** no sign of life this long after asking: dead */ val answer: Long = 8_000,
    /** the same when somebody already suspects it */ val probe: Long = 3_000,
    val connect: Long = 3_000, val back: Long = 1_000, val backMax: Long = 60_000)

class Config(val dir: File, val shelf: Shelf, val name: String, val kind: String = "phone", val port: Int = 47110, val timing: Timing = Timing(),
             /** a clock that also runs while the phone sleeps */ val clock: () -> Long = { System.nanoTime() / 1_000_000 },
             /** a phone has several networks; calls must leave through the one at home */ val socket: () -> Socket = ::Socket,
             /** this app's version, and whether it can take a newer one from a PC */ val version: String = "", val renews: Boolean = false)

/** Everything together: who may call, who is called, which line counts. The screens use only this. */
class Hub(val cfg: Config, val me: Identity, private val onEvent: (JsonObject) -> Unit) {
    private val store = run { cfg.dir.mkdirs(); Store(cfg.dir) }
    private val timer = ScheduledThreadPoolExecutor(1) { Thread(it, "timer").apply { isDaemon = true } }.apply { removeOnCancelPolicy = true }
    private val peers = ConcurrentHashMap<String, Rt>()
    private val strangers = ArrayDeque<Socket>()
    private val late = ConcurrentHashMap.newKeySet<Call>()
    private val locks = ConcurrentHashMap<String, Any>()
    private val server = listen(cfg.port)
    @Volatile private var open = true
    val port get() = server.localPort
    val state get() = store.st
    val unsaved get() = store.unsaved

    /** What is known about a device while the app runs. */
    private class Rt {
        var live: Session? = null
        @Volatile var why: Lost? = null
        @Volatile var found: List<InetSocketAddress> = emptyList()
        val change = Semaphore(0)
        var files = 0; val fileLock = Object()
        var caller: Thread? = null
    }
    private fun rt(p: String) = peers.computeIfAbsent(p) { Rt() }

    init {
        if (state.name.isEmpty()) change { it.copy(name = Names.device(cfg.name, "My phone"), kind = cfg.kind) }
        // an hour that ran out meanwhile is over, before anybody is called
        change { s -> s.copy(peers = s.peers.map { if (it.line && it.until != null && it.until <= now()) it.copy(line = false, until = null) else it }) }
        for (i in state.ins) {
            val p = i.placing?.let { try { cfg.shelf.placed(i.part, it, i.size) } catch (_: IOException) { null } }
            if (p != null) placed(i, p) else if (i.at + OLD < now()) { cfg.shelf.drop(i.part); change { it.without(i) } }
        }
        every(2000) { watchHours() }
        thread("accept", ::accept)
        state.peers.forEach { startCalling(it.fp) }
    }

    fun ms() = cfg.clock()
    fun change(f: (State) -> State) = store.change(f)
    fun event(name: String, vararg more: Pair<String, Any?>) = onEvent(JsonObject(mapOf("ev" to json(name)) + more.associate { it.first to json(it.second) }))
    fun fileEvent(peer: String, incoming: Boolean, id: String, name: String, size: Long, state: String, vararg more: Pair<String, Any?>) =
        event("file", "peer" to peer, "in" to incoming, "id" to id, "name" to name, "size" to size, "state" to state, *more)
    internal fun thread(name: String, f: () -> Unit) = Thread({ try { f() } catch (_: InterruptedException) { } }, name).apply { isDaemon = true; start() }
    internal fun later(ms: Long, f: () -> Unit) { try { timer.schedule({ pool.execute(f) }, ms, TimeUnit.MILLISECONDS) } catch (_: RejectedExecutionException) { } }
    internal fun every(ms: Long, f: () -> Unit): ScheduledFuture<*> = timer.scheduleWithFixedDelay(f, ms, ms, TimeUnit.MILLISECONDS)
    private val pool = Executors.newCachedThreadPool { Thread(it, "short").apply { isDaemon = true } }

    /** Closes the call if [f] takes too long. */
    internal inline fun <R> deadline(c: Call, ms: Long, f: () -> R): R {
        val t = timer.schedule({ late.add(c); c.close() }, ms, TimeUnit.MILLISECONDS)
        try { return f() } finally { t.cancel(false) }
    }
    internal fun timedOut(c: Call) = late.remove(c)

    fun hello(): JsonObject = state.let { msg("hello", "v" to SPEAKS, "name" to it.name, "kind" to it.kind, "pic" to it.pic, "port" to port) }

    /** The hello for a device we know. */
    internal fun helloFor(p: String) = JsonObject(hello() + listOfNotNull(state.peer(p)?.takeIf { it.keepAt > 0 }?.let { "keep" to keepWords(it) },
        cfg.version.takeIf { it.isNotEmpty() }?.let { "app" to JsonObject(mapOf("version" to json(it), "own" to json(cfg.renews))) }))
    internal val wishes = ConcurrentHashMap<String, Boolean>()
    internal val wishTexts = ConcurrentHashMap<String, Boolean>()
    /** the version both sides of a line speak */ internal val versions = ConcurrentHashMap<String, Long>()
    /** the version of a PC's program, and of the phone app it can hand on ("": none) */ val programs = ConcurrentHashMap<String, Pair<String, String>>()
    internal val allowed = ConcurrentHashMap<String, Set<String>>()
    /** Somebody looks at the screen: a dead line should show soon. */
    @Volatile var attentive = false
        set(v) { field = v; if (v) state.peers.forEach { p -> live(p.fp)?.doubt() ?: rt(p.fp).change.release() } }
    /** No Wi-Fi: nobody is called, which saves battery. Who calls us is still heard. */
    @Volatile var network = true
        set(v) { field = v; if (v) nudgeAll() }
    internal val idle get() = if (attentive) cfg.timing.idle / 4 else cfg.timing.idle

    // ---- lines ----

    /** Makes [s] the line that counts. False: this device is not wanted (any more). */
    internal fun install(p: String, s: Session): Boolean {
        val rt = rt(p)
        val old = synchronized(rt) {
            if (state.peer(p)?.line != true) return false
            rt.live.also { rt.live = s }
        }
        old?.stop(Lost.Replaced, "replaced")
        return true
    }
    internal fun greeted(p: String, hello: JsonObject, at: InetSocketAddress, iCalled: Boolean) {
        val addr = if (iCalled) at.asText() else peerFrom(hello, p, at).addrs.firstOrNull()
        change { s -> s.edit(p) { o -> o.copy(addrs = (listOfNotNull(addr) + o.addrs).distinct().take(4)) } }
        rt(p).why = null
        introduced(p, hello)
        event("line", "peer" to p, "state" to "on", "at" to at.asText())
    }
    internal fun remove(p: String, s: Session, why: Lost) {
        val rt = rt(p)
        synchronized(rt) { if (rt.live !== s) return; rt.live = null } // else a newer line took over
        rt.why = why
        event("line", "peer" to p, "state" to "off", "why" to why.word)
        rt.change.release()
    }
    private fun live(p: String) = rt(p).let { synchronized(it) { it.live } }
    fun isOn(p: String) = live(p) != null
    fun why(p: String) = rt(p).why

    /** "Reconnect", or: the network changed, the phone woke up. */
    fun nudge(p: String) { val l = live(p); if (l != null) l.probe() else rt(p).run { why = null; change.release() } }
    fun nudgeAll() = state.peers.forEach { nudge(it.fp) }
    /** The search in the network has seen this tag. */
    fun found(tag: String, at: List<InetSocketAddress>) {
        val p = state.peers.find { tagOf(it.fp) == tag } ?: return
        rt(p.fp).run { if (found != at) { found = at.take(8); change.release() } }
    }
    fun setLine(p: String, on: Boolean) {
        change { s -> s.edit(p) { it.copy(line = on, until = if (on && it.keep == "hour") now() + 3600 else null) } }
        if (on) return nudge(p)
        val l = live(p)
        if (l != null) l.stop(Lost.OffHere, "off") else event("line", "peer" to p, "state" to "off", "why" to "off_here")
        rt(p).why = Lost.OffHere
    }
    /** Halves of files nobody will finish. */
    fun tidy(which: (In) -> Boolean) {
        val l = state.ins.filter(which); if (l.isEmpty()) return
        l.forEach { cfg.shelf.drop(it.part) }; change { s -> s.copy(ins = s.ins.filterNot { i -> l.any { it.peer == i.peer && it.id == i.id } }) }
    }
    fun forget(p: String) {
        val parts = state.ins.filter { it.peer == p }
        change { s -> s.copy(peers = s.peers.filterNot { it.fp == p }, outs = s.outs.filterNot { it.peer == p }, ins = s.ins.filterNot { it.peer == p }) }
        live(p)?.stop(Lost.NotPaired, "not_paired")
        rt(p).change.release()
        parts.forEach { cfg.shelf.drop(it.part) }
        event("forgotten", "peer" to p)
    }
    /** For messages that are not about files: notifications, battery, remote. False: no line. */
    fun say(p: String, v: JsonObject): Boolean { val l = live(p) ?: return false; l.doubt(); l.tell(v); return true }
    fun close() {
        open = false
        try { server.close() } catch (_: IOException) { }
        peers.keys.forEach { live(it)?.stop(Lost.Closed, "closed") }
        Thread.sleep(200)
        timer.shutdownNow()
    }

    // ---- pairing ----

    private class Invite(val secret: ByteArray, val until: Long, var wrong: Int = 0)
    private var invite: Invite? = null
    @Volatile internal var asked: SynchronousQueue<Boolean>? = null

    fun openInvite(): String {
        val s = random(16)
        synchronized(strangers) { invite = Invite(s, ms() + 600_000) }
        val b = Base64.getUrlEncoder().withoutPadding()
        val n = state.name.encodeToByteArray().joinToString("") { if (it.toInt().toChar().let { c -> c in 'a'..'z' || c in 'A'..'Z' || c in '0'..'9' }) it.toInt().toChar().toString() else "%%%02X".format(it) }
        return "pcinterlink://pair?v=1&f=${b.encodeToString(unhex(me.fp))}&s=${b.encodeToString(s)}&a=${addresses().joinToString(",")}&p=$port&n=$n"
    }
    fun closeInvite() { synchronized(strangers) { invite = null }; answer(false) }
    internal fun checkInvite(given: ByteArray): String? = synchronized(strangers) {
        val i = invite?.takeIf { it.until > ms() } ?: return "no_code"
        if (sameBytes(i.secret, given)) { invite = null; return null } // good once
        if (++i.wrong >= 5) invite = null
        "wrong_code"
    }
    /** Only one pairing at a time: the person can only compare one set of words. */
    internal fun askPerson(): SynchronousQueue<Boolean>? = synchronized(strangers) { if (asked != null) null else SynchronousQueue<Boolean>().also { asked = it } }
    fun answer(yes: Boolean) = asked?.offer(yes, 2000, TimeUnit.MILLISECONDS) ?: false
    internal fun addPeer(p: Peer) {
        change { s -> s.copy(peers = s.peers.filterNot { it.fp == p.fp } + p.copy(folder = s.peer(p.fp)?.folder)) }
        rt(p.fp).why = null
        startCalling(p.fp)
    }
    /** The side that read the code. Takes as long as the person does: call it in a thread. */
    fun join(c: Code): Boolean {
        var why = "unreachable"
        for (a in c.at) {
            val call = try { call(a, c.fp) } catch (e: Refused) { if (e.why == Lost.Stranger) why = "stranger"; continue }
            call.use { return it.guest(this, c) }
        }
        event("pair", "step" to "failed", "why" to why)
        return false
    }

    // ---- calling ----

    private class Refused(val why: Lost) : IOException()

    private fun call(a: InetSocketAddress, p: String): Call {
        val raw = cfg.socket()
        try { prompt(raw); raw.connect(a, cfg.timing.connect.toInt()) } catch (_: IOException) { raw.close(); throw Refused(Lost.Unreachable) }
        val t = timer.schedule({ raw.close() }, 8, TimeUnit.SECONDS)
        try { return Call(raw, me.wrap(raw, p), a) } catch (e: Exception) {
            raw.close()
            throw Refused(if (generateSequence<Throwable>(e) { it.cause }.any { it is Identity.NotTheOne }) Lost.Stranger else Lost.Closed)
        } finally { t.cancel(false) }
    }

    /** A file must not fill long queues, or the touchpad would lag behind it. */
    private fun prompt(s: Socket) { s.tcpNoDelay = true; s.sendBufferSize = 128 * 1024 }

    private fun startCalling(p: String) {
        val rt = rt(p)
        synchronized(rt) {
            if (rt.caller?.isAlive == true) rt.change.release() else rt.caller = thread("call") { callLoop(p, rt) }
        }
    }

    /** Keeps one known device connected, for as long as it is wanted. */
    private fun callLoop(p: String, rt: Rt) {
        val t = cfg.timing
        var back = t.back; var said: Lost? = null
        while (open) {
            if (state.peer(p) == null) return
            if (state.peer(p)?.line != true || rt.why?.rest == true || live(p) != null || !network) {
                rt.change.acquire(); rt.change.drainPermits(); back = t.back; said = null
                continue
            }
            var why = Lost.Unreachable; var wasOn = false
            val known = state.peer(p)?.addrs.orEmpty().mapNotNull(::address)
            for (a in (rt.found + known).distinct()) {
                if (live(p) != null) break
                val c = try { call(a, p) } catch (e: Refused) { if (why == Lost.Unreachable) why = e.why; continue }
                try { c.send(helloFor(p)) } catch (_: IOException) { c.close(); continue }
                val t0 = ms()
                why = Session(this, p, c, true).run(null)
                wasOn = ms() - t0 > 5000
                break
            }
            if (live(p) != null) continue
            if (said != why && why != Lost.Replaced) {
                event("line", "peer" to p, "state" to "off", "why" to why.word)
                rt.why = why; said = why
            }
            if (why.rest) continue
            if (wasOn) back = t.back
            // not all at the same moment
            if (rt.change.tryAcquire((back * (0.5 + Math.random())).toLong(), TimeUnit.MILLISECONDS)) { rt.change.drainPermits(); back = t.back }
            else back = minOf(back * 2, if (attentive) minOf(t.backMax, 5000) else t.backMax)
        }
    }

    private fun address(s: String): InetSocketAddress? {
        val i = s.lastIndexOf(':'); val port = s.substring(i + 1).toIntOrNull() ?: return null
        return if (i > 0 && port in 1..65535) InetSocketAddress(InetAddress.getByName(s.substring(0, i).trim('[', ']')), port) else null
    }

    private fun listen(port: Int): ServerSocket {
        fun on(p: Int) = ServerSocket().apply { reuseAddress = true; try { bind(InetSocketAddress(p), 128) } catch (e: IOException) { close(); throw e } }
        if (port != 0) for (p in port..port + 9) try { return on(p) } catch (_: IOException) { }
        return on(0)
    }

    private fun accept() {
        while (open) {
            val s = try { server.accept() } catch (_: IOException) { if (open) Thread.sleep(100); continue }
            // who says nothing makes room for newer ones
            val out = synchronized(strangers) {
                val same = strangers.filter { it.inetAddress == s.inetAddress }
                val o = if (same.size >= 16) same.first() else if (strangers.size >= 64) strangers.first() else null
                if (o != null) strangers.remove(o)
                strangers.addLast(s); o
            }
            out?.close()
            thread("answer") { try { answer(s) } catch (_: Exception) { } finally { known(s); s.close() } }
        }
    }
    private fun known(s: Socket) = synchronized(strangers) { strangers.remove(s) }

    /** Somebody calls. */
    private fun answer(raw: Socket) {
        prompt(raw)
        val t = timer.schedule({ raw.close() }, 10, TimeUnit.SECONDS)
        val at = InetSocketAddress(raw.inetAddress, raw.port)
        val p: String; val c: Call; val first: Msg
        try {
            val tls = me.wrap(raw, null)
            p = tls.peerFp() ?: return
            c = Call(raw, tls, at)
            if (state.peer(p)?.line == true) c.send(helloFor(p))
            first = c.read.next() as? Msg ?: return
        } finally { t.cancel(false) }
        val wanted = state.peer(p)?.line
        when {
            first.t == "pair_start" -> { known(raw); c.host(this, p, first.v) }
            first.t == "hello" && wanted == true -> { known(raw); Session(this, p, c, false).run(first.v) }
            else -> { c.send(msg("bye", "why" to if (wanted == false) "off" else "not_paired")); c.lastWords() }
        }
    }

    // ---- files ----

    /** Puts a file into the queue; it goes as soon as there is a line. */
    fun send(p: String, ref: String): Out {
        val l = cfg.shelf.look(ref)
        if (state.peer(p) == null) throw IOException("unknown device")
        val o = Out(random(16).hex(), p, ref, l.name, l.size, l.mtime)
        change { it.copy(outs = it.outs + o) }
        fileEvent(p, false, o.id, o.name, o.size, "waiting")
        ringFiles(p)
        live(p)?.doubt()
        return o
    }
    fun retry(id: String): Boolean {
        val o = state.outs.find { it.id == id } ?: return false
        change { s -> s.editOut(id) { it.copy(problem = null, tries = 0) } }
        ringFiles(o.peer)
        return true
    }
    fun cancel(id: String): Boolean {
        val o = state.outs.find { it.id == id }
        if (o != null) {
            change { s -> s.copy(outs = s.outs.filterNot { it.id == id }) }
            if (live(o.peer) == null) fileEvent(o.peer, false, id, o.name, o.size, "cancelled") else ringFiles(o.peer)
            return true
        }
        val i = state.ins.find { it.id == id } ?: return false
        change { it.without(i).remember(Past(i.id, i.peer, true, i.name, i.size, "", now(), false)) }
        live(i.peer)?.stopFile(id)
        cfg.shelf.drop(i.part)
        fileEvent(i.peer, true, id, i.name, i.size, "cancelled")
        return true
    }
    /** The sender took back a file that is not moving right now. */
    internal fun forgetPart(p: String, id: String) { state.incoming(p, id)?.let { i -> cfg.shelf.drop(i.part); change { it.without(i) } } }
    internal fun placed(i: In, p: Placed): Placed {
        change { it.without(i).remember(Past(i.id, i.peer, true, p.name, i.size, p.ref, now(), true)) }
        fileEvent(i.peer, true, i.id, p.name, i.size, "done", "place" to p.ref, "where" to p.where)
        return p
    }
    internal fun whereOf(@Suppress("UNUSED_PARAMETER") peer: String, p: Past): String =
        try { cfg.shelf.placed("", p.place, p.size)?.where ?: "" } catch (_: Exception) { "" }
    internal fun fileLock(p: String, id: String): Any = locks.computeIfAbsent("$p $id") { Any() }.also { if (locks.size > 5000) locks.clear() }

    internal fun fileBell(p: String) = rt(p).let { synchronized(it.fileLock) { it.files } }
    private fun ringFiles(p: String) = rt(p).let { synchronized(it.fileLock) { it.files++; it.fileLock.notifyAll() } }
    internal fun waitFiles(p: String, seen: Int, ms: Long) = rt(p).let { synchronized(it.fileLock) { if (it.files == seen) it.fileLock.wait(ms) } }
}

/** What a device says about itself, made harmless. */
internal fun peerFrom(v: JsonObject, fp: String, at: InetSocketAddress): Peer {
    fun word(k: String) = v.text(k).takeIf { it.length <= 16 && it.all { c -> c in 'a'..'z' } } ?: ""
    val port = v.count("port")?.takeIf { it in 1..65535 }?.toInt()
    return Peer(fp, Names.device(v.text("name"), "New device"), word("kind"), word("pic"), listOfNotNull(port?.let { InetSocketAddress(at.address, it).asText() }))
}

/** Own addresses another device in the same network could reach. */
fun addresses(): List<String> = NetworkInterface.getNetworkInterfaces().toList()
    .filter { it.isUp && !it.isLoopback }.flatMap { it.inetAddresses.toList() }
    .filter { !it.isLinkLocalAddress && !it.isLoopbackAddress }
    .sortedBy { if (it is java.net.Inet4Address) (if (it.isSiteLocalAddress) 0 else 1) else 2 }
    .take(4).map { it.hostAddress!!.substringBefore('%') }
