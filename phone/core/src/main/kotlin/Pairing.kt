// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.killroy2nd.pcinterlink

import kotlinx.serialization.json.JsonObject
import java.io.IOException
import java.security.MessageDigest
import java.util.concurrent.ArrayBlockingQueue
import java.util.concurrent.TimeUnit

/* Getting to know each other: secret from the QR code, then three words on both screens. */

internal class No(val why: String) : IOException(why)

object Words {
    private val list by lazy { Words::class.java.getResourceAsStream("/words.txt")!!.bufferedReader().readLines().also { check(it.size == 256) } }
    fun of(host: String, guest: String, b: ByteArray, a: ByteArray) =
        sha256("pcinterlink words".encodeToByteArray(), unhex(host)!!, unhex(guest)!!, b, a).take(3).map { list[it.toInt() and 255] }
}
fun commit(b: ByteArray) = sha256("pcinterlink commit".encodeToByteArray(), b).hex()

private const val STEP = 10_000L
private const val PERSON = 180_000L

private fun Call.expect(t: String): JsonObject {
    while (true) {
        val f = read.next() as? Msg ?: throw No("bad")
        when (f.t) {
            t -> return f.v
            "hello" -> continue // the host still knew us
            "pair_no", "bye" -> throw No(f.v.text("why").ifEmpty { "no" })
            else -> throw No("bad")
        }
    }
}
private fun nonce(v: JsonObject) = unhex(v.text("n"))?.takeIf { it.size == 32 } ?: throw No("bad")

/** Both screens show the words: waits for the person here and for the other side. */
private fun Call.bothYes(hub: Hub, guest: Boolean) {
    val events = ArrayBlockingQueue<Any>(16)
    val answers = hub.asked!!
    val listen = Thread {
        try { while (true) events.put(read.next()) } catch (e: Exception) { events.offer(e) }
    }.apply { isDaemon = true; start() }
    val person = Thread {
        try { events.put(answers.take()) } catch (_: InterruptedException) { }
    }.apply { isDaemon = true; start() }
    try {
        var here = false; var there = false; var stored = !guest
        val until = System.nanoTime() + PERSON * 1_000_000
        while (!(here && there && stored)) {
            when (val e = events.poll(until - System.nanoTime(), TimeUnit.NANOSECONDS)) {
                null -> throw No("too_late")
                true -> { here = true; send(msg("pair_ok")) }
                false -> throw No("refused_here")
                is Exception -> throw e
                is Msg -> when {
                    e.t == "pair_ok" -> there = true
                    e.t == "pair_done" && guest && here && there -> stored = true
                    e.t == "pair_no" -> throw No(e.v.text("why").ifEmpty { "no" })
                    else -> throw No("bad")
                }
                else -> throw No("bad")
            }
        }
    } finally { person.interrupt(); listen.interrupt() }
}

/** The side that scanned the code. */
internal fun Call.guest(hub: Hub, c: Code): Boolean = finish(hub, c.fp) {
    hub.deadline(this, STEP) {
        send(JsonObject(hub.hello() + msg("pair_start", "secret" to c.secret)))
        val promise = expect("pair_commit").text("c")
        val a = random(32)
        send(msg("pair_nonce", "n" to a.hex()))
        val b = nonce(expect("pair_reveal"))
        if (promise != commit(b)) throw No("bad")
        hub.event("pair", "step" to "words", "name" to c.name, "words" to Words.of(c.fp, hub.me.fp, b, a))
    }
    bothYes(hub, true)
    hub.addPeer(Peer(c.fp, c.name, addrs = listOf(at.asText())))
}

/** The side that shows the code: a phone helping another device in. */
internal fun Call.host(hub: Hub, guest: String, start: JsonObject) {
    val why = hub.checkInvite(unhex(start.text("secret")) ?: ByteArray(0))
    if (why != null) { try { send(msg("pair_no", "why" to why)) } catch (_: IOException) { }; lastWords(); return }
    val p = peerFrom(start, guest, at)
    finish(hub, guest) {
        hub.deadline(this, STEP) {
            val b = random(32)
            send(msg("pair_commit", "c" to commit(b)))
            val a = nonce(expect("pair_nonce"))
            send(msg("pair_reveal", "n" to b.hex()))
            hub.event("pair", "step" to "words", "name" to p.name, "words" to Words.of(hub.me.fp, guest, b, a))
        }
        bothYes(hub, false)
        hub.addPeer(p)
        send(msg("pair_done"))
    }
    lastWords()
}

private fun Call.finish(hub: Hub, other: String, f: Call.() -> Unit): Boolean {
    val mine = hub.askPerson()
    var why: String? = null
    try { if (mine == null) throw No("busy"); f() } catch (e: Exception) { why = (e as? No)?.why ?: "lost" }
    if (mine != null) hub.asked = null
    if (why != null) try { send(msg("pair_no", "why" to if (why == "refused_here") "refused" else why)); send(msg("bye", "why" to "bad")) } catch (_: IOException) { }
    if (why == null) hub.event("pair", "step" to "done", "peer" to other) else hub.event("pair", "step" to "failed", "why" to why)
    return why == null
}

internal fun sameBytes(a: ByteArray, b: ByteArray) = MessageDigest.isEqual(a, b)
