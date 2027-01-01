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
}
