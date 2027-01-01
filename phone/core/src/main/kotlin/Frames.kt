// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.killroy2nd.pcinterlink

import kotlinx.serialization.json.*
import java.io.EOFException
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream

/* Cutting the stream into messages. Lengths are checked before memory is taken. See docs/protocol.md. */

const val MAX_JSON = 256 * 1024
const val MAX_JSON_STRANGER = 4 * 1024
const val MAX_PIECE = 64 * 1024
private const val PIECE_HEAD = 24

sealed interface Frame
class Msg(val v: JsonObject) : Frame { val t get() = v.text("t") }
class Piece(val id: String, val at: Long, val data: ByteArray) : Frame

/** The other side does not speak our language. */
class Broken(why: String) : IOException(why)

fun msg(t: String, vararg more: Pair<String, Any?>) = buildJsonObject {
    put("t", t)
    for ((k, v) in more) put(k, json(v))
}

fun json(v: Any?): JsonElement = when (v) {
    null -> JsonNull
    is JsonElement -> v
    is Boolean -> JsonPrimitive(v)
    is Number -> JsonPrimitive(v)
    is List<*> -> JsonArray(v.map(::json))
    else -> JsonPrimitive(v.toString())
}

fun JsonObject.text(k: String): String = (this[k] as? JsonPrimitive)?.takeIf { it.isString }?.content ?: ""
/** A whole number that is not negative, or null. */
fun JsonObject.count(k: String): Long? = (this[k] as? JsonPrimitive)?.takeIf { !it.isString }?.content?.toLongOrNull()?.takeIf { it >= 0 }

private val ID = Regex("[0-9a-f]{32}")
fun isId(s: String) = ID.matches(s)
fun ByteArray.hex() = joinToString("") { "%02x".format(it) }
fun unhex(s: String): ByteArray? =
    if (s.length % 2 != 0 || s.any { Character.digit(it, 16) < 0 || it.code > 127 }) null
    else ByteArray(s.length / 2) { s.substring(2 * it, 2 * it + 2).toInt(16).toByte() }

/** Deeply nested nonsense would otherwise eat the stack. */
private fun tooDeep(b: ByteArray): Boolean {
    var d = 0; var quoted = false; var i = 0
    while (i < b.size) {
        when (b[i].toInt()) {
            '\\'.code -> if (quoted) i++
            '"'.code -> quoted = !quoted
            '['.code, '{'.code -> if (!quoted && ++d > 64) return true
            ']'.code, '}'.code -> if (!quoted) d--
        }
        i++
    }
    return false
}

class FrameReader(private val io: InputStream, @Volatile var maxJson: Int = MAX_JSON_STRANGER, @Volatile var pieces: Boolean = false) {
    private fun fill(b: ByteArray, heard: () -> Unit) {
        var n = 0
        while (n < b.size) {
            val r = io.read(b, n, b.size - n)
            if (r < 0) throw EOFException()
            n += r
            heard()
        }
    }

    fun next(heard: () -> Unit = {}): Frame {
        val head = ByteArray(5); fill(head, heard)
        val len = (0..3).fold(0L) { a, i -> a shl 8 or (head[i].toLong() and 255) } - 1
        val ok = when (head[4].toInt()) {
            1 -> len in 1..maxJson
            2 -> pieces && len > PIECE_HEAD && len <= PIECE_HEAD + MAX_PIECE
            else -> false
        }
        if (!ok) throw Broken("not a message of ours")
        if (head[4].toInt() == 1) {
            val b = ByteArray(len.toInt()); fill(b, heard)
            if (tooDeep(b)) throw Broken("broken message")
            val v = try { Json.parseToJsonElement(b.decodeToString(throwOnInvalidSequence = true)) } catch (e: Exception) { throw Broken("broken message") }
            if (v !is JsonObject || v.text("t") == "") throw Broken("message without a name")
            return Msg(v)
        }
        val h = ByteArray(PIECE_HEAD); fill(h, heard)
        val data = ByteArray(len.toInt() - PIECE_HEAD); fill(data, heard)
        return Piece(h.copyOf(16).hex(), (16..23).fold(0L) { a, i -> a shl 8 or (h[i].toLong() and 255) }, data)
    }
}

fun OutputStream.put(f: Frame) {
    val body = when (f) {
        is Msg -> f.v.toString().encodeToByteArray().also { if (it.size > MAX_JSON) throw Broken("message too long") }
        is Piece -> unhex(f.id)!! + ByteArray(8) { (f.at shr (56 - 8 * it)).toByte() } + f.data
    }
    val n = body.size + 1
    write(byteArrayOf((n shr 24).toByte(), (n shr 16).toByte(), (n shr 8).toByte(), n.toByte(), if (f is Msg) 1 else 2))
    write(body)
}
