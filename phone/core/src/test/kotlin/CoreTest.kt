// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.killroy2nd.pcinterlink

import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import kotlin.test.*

class CoreTest {
    private val turn = "\u202e"

    @Test fun namesBecomeHarmless() {
        for ((a, b) in listOf("photo.jpg" to "photo.jpg", "Ä ö 漢字 🙂.txt" to "Ä ö 漢字 🙂.txt", "../../.ssh/authorized_keys" to "_.._.ssh_authorized_keys",
            "/etc/passwd" to "_etc_passwd", ".bashrc" to "bashrc", "..." to "file", "" to "file", "a\u0000b\nc.txt" to "abc.txt", "photo${turn}gpj.exe" to "photogpj.exe", "name. " to "name"))
            assertEquals(b, Names.clean(a))
        for (s in listOf("x".repeat(5000), "漢".repeat(300), "🙂".repeat(99))) Names.clean("$s.jpeg").let { assertTrue(it.encodeToByteArray().size <= 200 && it.endsWith(".jpeg"), it) }
        val parts = listOf("..", "/", "\\", ".", "\u0000", "a", turn, " ", "~", "漢")
        for (i in 0 until 10_000) { var n = i; val s = buildString { repeat(4) { append(parts[n % 10]); n /= 10 } }; val c = Names.clean(s); assertTrue(c.isNotEmpty() && '/' !in c && c[0] != '.', "$s $c") }
    }

    @Test fun theSmallerVersionCounts() {
        for ((v, n) in listOf<Pair<Any?, Long>>(1 to 1L, 2 to minOf(SPEAKS, 2L), 999_999 to SPEAKS, 0 to 1L, -3 to 1L, 1.5 to 1L, "2" to 1L, null to 1L)) assertEquals(n, agreed(json(v)), "$v")
        assertEquals(1L, agreed(null)); assertEquals(1L, agreed(json(listOf<Int>())))
    }

    @Test fun framesThereAndBack() {
        val o = ByteArrayOutputStream()
        o.put(Msg(msg("offer", "name" to "Ä 漢字 🙂\n"))); o.put(Piece("07".repeat(16), 1L shl 40, ByteArray(MAX_PIECE) { 5 }))
        val r = FrameReader(ByteArrayInputStream(o.toByteArray()), MAX_JSON, true)
        assertEquals("Ä 漢字 🙂\n", (r.next() as Msg).v.text("name"))
        (r.next() as Piece).let { assertEquals(1L shl 40, it.at); assertEquals("07".repeat(16), it.id); assertEquals(MAX_PIECE, it.data.size) }
    }

    @Test fun nonsenseIsRefused() {
        for (h in listOf("ffffffff01", "0000000001", "0000000101", "0000001402", "0002000002", "0000000903", "4745542f20"))
            assertFailsWith<Broken>(h) { FrameReader(ByteArrayInputStream(unhex(h)!!), MAX_JSON, true).next() }
        assertFailsWith<Broken> { FrameReader(ByteArrayInputStream(unhex("0000200001")!!)).next() }
        val deep = "[".repeat(100_000).encodeToByteArray()
        assertFailsWith<Broken> { FrameReader(ByteArrayInputStream(byteArrayOf(0, 1, 0x86.toByte(), 0xa1.toByte(), 1) + deep), MAX_JSON).next() }
    }

    @Test fun sameWordsAsThePc() = assertEquals(javaClass.getResource("/words.check")!!.readText().trim(),
        Words.of("01".repeat(32), "02".repeat(32), ByteArray(32) { 3 }, ByteArray(32) { 4 }).joinToString(" "))

    private val dir = java.nio.file.Files.createTempDirectory("core").toFile()
    @AfterTest fun tidy() { dir.deleteRecursively() }
    private fun me(): Identity {
        val f = java.io.File(dir, "me.p12"); val w = "only-for-tests"
        ProcessBuilder(System.getProperty("java.home") + "/bin/keytool", "-genkeypair", "-alias", "me", "-keyalg", "EC", "-groupname", "secp256r1", "-dname", "CN=pcinterlink", "-keystore", f.path, "-storetype", "PKCS12", "-storepass", w).redirectErrorStream(true).start().apply { inputStream.readAllBytes(); check(waitFor() == 0) }
        val k = java.security.KeyStore.getInstance("PKCS12").apply { f.inputStream().use { load(it, w.toCharArray()) } }
        return Identity(k.getCertificate("me") as java.security.cert.X509Certificate, k.getKey("me", w.toCharArray()) as java.security.PrivateKey)
    }

    /** Android says no to things a PC answers, with exceptions no file ever throws here. One file fails then, and nothing else. */
    @Test fun noFailureWhileReceivingLeavesItsFile() {
        val disk = DiskShelf(dir.toPath().resolve("down"), dir.toPath())
        fun no(): Nothing = throw SecurityException("getFileStore")
        val shelves = mapOf("free" to object : Shelf by disk { override fun free(part: String) = no() }, "begin" to object : Shelf by disk { override fun begin(peer: Peer, id: String, name: String) = no() },
            "place" to object : Shelf by disk { override fun place(part: String, name: String, about: (String) -> Unit) = no() }, "nothing" to disk)
        val id = me(); val p = "ab".repeat(32); val sha = java.security.MessageDigest.getInstance("SHA-256").digest().hex()
        for ((what, shelf) in shelves) {
            val seen = ArrayList<String>(); val said = ArrayList<kotlinx.serialization.json.JsonObject>()
            val hub = Hub(Config(java.io.File(dir, what), shelf, "Pocket", port = 0, renews = true), id) { e -> synchronized(seen) { if (e.text("ev") == "file") seen += e.text("state") + if (e.text("state") == "failed" && e.yes("app")) ", the app" else "" } }
            try {
                hub.change { it.copy(peers = listOf(Peer(p, "Workbench", line = false))) }
                val r = Receiver(hub, p, "07".repeat(16), "empty.bin", 0, true) { said += it }; r.end(sha)
                r.run()
                if (what == "nothing") assertEquals("done", said.last().text("t")) else { assertEquals("fail", said.last().text("t"), what); assertEquals("failed, the app", seen.last(), what) }
                assertTrue(hub.state.ins.isEmpty() || what == "place", "$what ${hub.state.ins}")
            } finally { hub.close() }
        }
        assertTrue(disk.free(java.io.File(dir, "x").path) > 0)
    }

    /** These work on a PC and never on Android, so that no other test here can notice them. */
    @Test fun nothingThatAndroidRefuses() {
        val src = generateSequence(java.io.File("").absoluteFile) { it.parentFile }.map { java.io.File(it, "phone") }.first { it.isDirectory }
        val no = Regex("getFileStore|getFileStores|FileSystems\\.newFileSystem|ProcessHandle|UserPrincipal|AclFile|WatchService|newWatchService|SecurityManager|java\\.awt|javax\\.naming")
        val files = listOf("core", "app").flatMap { java.io.File(src, "$it/src/main/kotlin").walk().filter { f -> f.extension == "kt" } }; assertTrue(files.size > 15)
        for (f in files) for ((i, l) in f.readLines().withIndex()) if (!l.trimStart().startsWith("/**")) assertFalse(no.containsMatchIn(l), "${f.name}:${i + 1} $l")
    }
}
