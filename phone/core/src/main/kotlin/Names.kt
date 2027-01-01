// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.killroy2nd.pcinterlink

/* A file name from the other side is only a wish. Here it becomes harmless. */
object Names {
    private const val MAX = 200

    /** Cuts at a character border so that at most [max] bytes stay. */
    fun cut(s: String, max: Int): String {
        var n = 0; var i = 0
        while (i < s.length) {
            val c = s.codePointAt(i)
            n += when { c < 0x80 -> 1; c < 0x800 -> 2; c < 0x10000 -> 3; else -> 4 }
            if (n > max) return s.substring(0, i)
            i += Character.charCount(c)
        }
        return s
    }

    /** Control characters, marks that turn or hide text, and halves of characters. */
    private fun hidden(c: Int) = Character.isISOControl(c) || c in 0x200b..0x200f || c in 0x2028..0x202e || c in 0x2060..0x206f ||
        c == 0xfeff || c in 0xfff9..0xfffb || c in 0xd800..0xdfff

    private fun plain(s: String) = buildString { s.codePoints().forEach { if (!hidden(it)) appendCodePoint(it) } }

    fun clean(wish: String): String {
        val s = plain(wish).map { if (it in "/\\:*?\"<>|") '_' else it }.joinToString("").trim { it == '.' || it.isWhitespace() }
        if (s.isEmpty()) return "file"
        if (s.encodeToByteArray().size <= MAX) return s
        val (stem, e) = split(s)
        val ext = if (e.encodeToByteArray().size > 20) "" else e
        return cut(stem, MAX - ext.encodeToByteArray().size).trimEnd() + ext
    }

    private fun split(n: String): Pair<String, String> {
        val i = n.lastIndexOf('.')
        return if (i > 0) n.substring(0, i) to n.substring(i) else n to ""
    }

    /** name.ext, name (2).ext, name (3).ext, ... */
    fun nth(name: String, n: Int): String = if (n < 2) name else split(name).let { (a, b) -> "$a ($n)$b" }

    /** A name people give to a device. */
    fun device(wish: String, or: String) = cut(plain(wish).trim(), 80).trimEnd().ifEmpty { or }
}
