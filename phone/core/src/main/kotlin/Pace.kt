// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.killroy2nd.pcinterlink

/**
 * How much of a file may be under way. A file could fill every queue between the two devices, and
 * the touchpad would wait behind it. So we watch how long a piece takes until it is confirmed: if
 * that grows, queues are filling, and we send less. Same rule as on the PC (pc/src/pace.rs).
 */
internal class Pace(private val max: Long, private val nano: () -> Long = System::nanoTime) {
    private val least = 48.0 * 1024
    private val target = 0.012
    private val memory = 8_000_000_000L
    private var size = 128.0 * 1024
    private val sent = ArrayDeque<LongArray>()
    private var best = Double.MAX_VALUE; private var before = Double.MAX_VALUE
    private var span = nano(); private var cut = span; private var searching = true

    val window get() = size.toLong()
    val piece get() = if (size < 512 * 1024) 16 * 1024 else 64 * 1024

    fun sent(end: Long) { sent.addLast(longArrayOf(end, nano())) }
    fun confirmed(at: Long) {
        var t = -1L; var n = 0
        while (sent.isNotEmpty() && sent.first()[0] <= at) { t = sent.removeFirst()[1]; n++ }
        if (n == 0) return
        val now = nano(); val took = (now - t) / 1e9
        if (now - span > memory) { before = best; best = Double.MAX_VALUE; span = now }
        best = minOf(best, took)
        val b = minOf(best, before); val waiting = took - b; val p = piece.toDouble()
        if (waiting > target) {
            searching = false
            if ((now - cut) / 1e9 > took) { cut = now; size *= ((b + target) / took).coerceIn(0.5, 0.95) } // once per round
        } else size += if (searching) n * p else n * p * (1 - waiting / target) * minOf(1.0, 2 * p / size)
        size = size.coerceIn(least, max.toDouble())
    }
}
