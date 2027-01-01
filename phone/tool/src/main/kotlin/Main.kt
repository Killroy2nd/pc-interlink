// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.killroy2nd.pcinterlink.tool

import io.github.killroy2nd.pcinterlink.*
import kotlinx.serialization.json.*
import java.io.BufferedReader
import java.io.File
import java.net.StandardProtocolFamily
import java.net.UnixDomainSocketAddress
import java.nio.channels.Channels
import java.nio.channels.ServerSocketChannel
import java.nio.channels.SocketChannel
import java.nio.file.Path
import java.security.KeyStore
import java.security.PrivateKey
import java.security.cert.X509Certificate
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.LinkedBlockingQueue
import kotlin.concurrent.thread

/* Speaks the same orders as the PC's background program, so that one set of tests fits both. */

private fun identity(dir: File): Identity {
    val f = File(dir, "id.store")
    if (!f.exists()) {
        val r = ProcessBuilder(System.getProperty("java.home") + "/bin/keytool", "-genkeypair", "-alias", "me", "-keyalg", "EC", "-groupname", "secp256r1", "-validity", "36500",
            "-dname", "CN=pcinterlink", "-ext", "ku:critical=digitalSignature", // like the ones from Android's key store
             "-keystore", f.path, "-storetype", "PKCS12", "-storepass", "only-for-tests").redirectErrorStream(true).start()
        r.inputStream.readAllBytes(); check(r.waitFor() == 0)
        f.setReadable(false, false); f.setReadable(true, true)
    }
    val k = KeyStore.getInstance("PKCS12").apply { f.inputStream().use { load(it, "only-for-tests".toCharArray()) } }
    return Identity(k.getCertificate("me") as X509Certificate, k.getKey("me", "only-for-tests".toCharArray()) as PrivateKey)
}

fun main(args: Array<String>) {
    // Android's own TLS, as far as it exists for a PC (tests only)
    if (System.getenv("ANDROID_TLS") != null) java.security.Security.insertProviderAt(Class.forName("org.conscrypt.OpenSSLProvider").getDeclaredConstructor().newInstance() as java.security.Provider, 1)
    val a = args.toList().filter { it != "--no-mdns" }.chunked(2).associate { it[0] to it[1] }
    fun ms(k: String, or: Long) = a[k]?.toLong() ?: or
    val dir = File(a["--dir"]!!).apply { mkdirs() }
    val watchers = CopyOnWriteArrayList<LinkedBlockingQueue<String>>()
    val d = Timing()
    val hub = Hub(Config(dir, DiskShelf(Path.of(a["--downloads"]!!), Path.of(System.getenv("HOME"))), a["--name"]!!, a["--kind"]!!, a["--port"]!!.toInt(),
        Timing(ms("--idle-ms", d.idle), ms("--answer-ms", d.answer), ms("--probe-ms", d.probe), d.connect, ms("--back-ms", d.back), ms("--back-max-ms", d.backMax))), identity(dir)) { e -> watchers.forEach { it.add(e.toString()) } }
    val sock = File(a["--socket"]!!).apply { delete() }
    Runtime.getRuntime().addShutdownHook(thread(start = false) { hub.close(); sock.delete() })
    val l = ServerSocketChannel.open(StandardProtocolFamily.UNIX).bind(UnixDomainSocketAddress.of(sock.path))
    while (true) { val c = l.accept(); thread(isDaemon = true) { try { window(hub, c, watchers) } catch (_: java.io.IOException) { } finally { c.close() } } }
}

private fun window(hub: Hub, c: SocketChannel, watchers: MutableList<LinkedBlockingQueue<String>>) {
    val r = BufferedReader(Channels.newReader(c, "UTF-8")); val w = Channels.newWriter(c, "UTF-8")
    while (true) {
        val v = Json.parseToJsonElement(r.readLine() ?: return).jsonObject
        val q = if (v.text("do") == "watch") LinkedBlockingQueue<String>().also(watchers::add) else null
        w.write(buildJsonObject { put("is", order(hub, v)) }.toString() + "\n"); w.flush()
        if (q != null) try { while (true) { w.write(q.take() + "\n"); w.flush() } } finally { watchers.remove(q) }
    }
}

private fun status(hub: Hub): JsonObject = hub.state.let { s ->
    JsonObject(s.toJson() + mapOf("me" to json(buildJsonObject { put("fp", hub.me.fp); put("name", s.name); put("pic", s.pic); put("port", hub.port) }),
        "peers" to JsonArray(s.peers.map { p ->
            val why = hub.why(p.fp)
            buildJsonObject { put("fp", p.fp); put("name", p.name); put("line", p.line); put("keep", p.keep); put("pic", p.pic); put("why", why?.word); put("addrs", json(p.addrs))
                put("state", if (hub.isOn(p.fp)) "on" else if (!p.line || why != null && why != Lost.Replaced && why != Lost.Closed) "off" else "trying") }
        })))
}

private fun order(hub: Hub, v: JsonObject): JsonElement {
    val p = hub.state.peer(v.text("peer"))?.fp
    fun error(s: String?) = buildJsonObject { put("error", s) }
    fun done(f: () -> Unit): JsonElement { f(); return JsonPrimitive(true) }
    return when (v.text("do")) {
        "status", "watch" -> status(hub)
        "invite" -> buildJsonObject { put("code", hub.openInvite()) }
        "uninvite" -> done { hub.closeInvite() }
        "answer" -> JsonPrimitive(hub.answer(v["yes"]!!.jsonPrimitive.boolean))
        "join" -> Code.parse(v.text("code"))?.let { c -> done { thread(isDaemon = true) { hub.join(c) } } } ?: error("code")
        "send" -> try { buildJsonObject { put("id", hub.send(p!!, v.text("path")).id) } } catch (e: java.io.IOException) { error(e.message) }
        "cancel" -> JsonPrimitive(hub.cancel(v.text("id")))
        "retry" -> JsonPrimitive(hub.retry(v.text("id")))
        "line" -> done { hub.setLine(p!!, v["on"]!!.jsonPrimitive.boolean) }
        "nudge" -> done { if (p != null) hub.nudge(p) else hub.nudgeAll() }
        "folder" -> if (File(v.text("path")).isDirectory) done { hub.change { s -> s.edit(p!!) { it.copy(folder = v.text("path")) } } } else error("folder")
        "found" -> done { hub.found(v.text("tag"), listOf(java.net.InetSocketAddress(v.text("ip"), v["port"]!!.jsonPrimitive.int))) }
        "rename" -> done { if (p != null) hub.rename(p, v.text("name"), v.text("pic")) else hub.setMe(v.text("name"), v.text("pic")) }
        "keep" -> done { hub.setKeep(p!!, v.text("mode")) }
        "forget" -> done { hub.forget(p!!) }
        "say" -> JsonPrimitive(hub.say(p!!, v["msg"]!!.jsonObject))
        else -> error("unknown order")
    }
}
