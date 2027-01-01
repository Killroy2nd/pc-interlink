// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.killroy2nd.pcinterlink

import java.net.InetSocketAddress
import java.net.URLDecoder
import java.util.Base64

/** What the QR code says. */
class Code(val fp: String, val secret: String, val at: List<InetSocketAddress>, val name: String) {
    companion object {
        private const val START = "pcinterlink://pair?"
        private val ADDRESS = Regex("[0-9]{1,3}(\\.[0-9]{1,3}){3}|[0-9a-fA-F:]*:[0-9a-fA-F:.]*")

        fun parse(s: String): Code? = try {
            require(s.length <= 2000 && s.trim().startsWith(START))
            val q = s.trim().removePrefix(START).split('&').mapNotNull { p -> p.split('=', limit = 2).takeIf { it.size == 2 } }.associate { it[0] to it[1] }
            require(q["v"] == "1")
            val b = { k: String, n: Int -> Base64.getUrlDecoder().decode(q[k]!!).also { require(it.size == n) }.hex() }
            val port = q["p"]!!.toInt().also { require(it in 1..65535) }
            // only plain addresses: a name would make the phone ask around in the network
            val at = q["a"]!!.split(',').filter(ADDRESS::matches).take(8).map { InetSocketAddress(it, port) }
            Code(b("f", 32), b("s", 16), at, Names.device(URLDecoder.decode(q["n"] ?: "", "UTF-8"), "PC"))
        } catch (e: Exception) { null }

        /** One of ours, but of a kind that came later: nothing in it is believed, it is only worth a sentence. */
        fun newer(s: String) = s.length <= 2000 && s.trim().startsWith(START) && s.trim().removePrefix(START).split('&').any { Regex("v=[1-9][0-9]{0,8}").matches(it) && it != "v=1" }
    }
}
