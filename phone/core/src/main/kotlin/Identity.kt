// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.killroy2nd.pcinterlink

import java.net.Socket
import java.security.MessageDigest
import java.security.Principal
import java.security.PrivateKey
import java.security.SecureRandom
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import javax.net.ssl.*

fun sha256(vararg parts: ByteArray): ByteArray = MessageDigest.getInstance("SHA-256").run { parts.forEach(::update); digest() }
fun random(n: Int) = ByteArray(n).also(SecureRandom()::nextBytes)
fun tagOf(fp: String) = sha256("pcinterlink tag".encodeToByteArray(), unhex(fp)!!).copyOf(8).hex()

/**
 * Who this phone is: one certificate. On the phone the key lives in Android's key store and
 * cannot be read out. All cryptography is done by the system's own TLS 1.3.
 */
class Identity(private val cert: X509Certificate, private val key: PrivateKey) {
    /** SHA-256 of the certificate, as hex. This is the device. */
    val fp = sha256(cert.encoded).hex()

    private val keys = object : X509ExtendedKeyManager() {
        override fun chooseClientAlias(t: Array<String>?, i: Array<Principal>?, s: Socket?) = "me"
        override fun chooseEngineClientAlias(t: Array<String>?, i: Array<Principal>?, e: SSLEngine?) = "me"
        override fun chooseServerAlias(t: String?, i: Array<Principal>?, s: Socket?) = if (t == null || t.startsWith("EC")) "me" else null
        override fun chooseEngineServerAlias(t: String?, i: Array<Principal>?, e: SSLEngine?) = chooseServerAlias(t, i, null)
        override fun getClientAliases(t: String?, i: Array<Principal>?) = arrayOf("me")
        override fun getServerAliases(t: String?, i: Array<Principal>?) = arrayOf("me")
        override fun getCertificateChain(a: String?) = arrayOf(cert)
        override fun getPrivateKey(a: String?) = key
    }

    /** TLS over an open connection. [expect]: the one right device when calling; null when called. */
    fun wrap(raw: Socket, expect: String?): SSLSocket {
        val ctx = SSLContext.getInstance("TLSv1.3")
        ctx.init(arrayOf(keys), arrayOf(Trust(expect)), null)
        val s = ctx.socketFactory.createSocket(raw, raw.inetAddress.hostAddress, raw.port, true) as SSLSocket
        s.useClientMode = expect != null
        val p = s.sslParameters
        p.protocols = arrayOf("TLSv1.3")
        p.applicationProtocols = arrayOf("pcinterlink/1")
        if (expect == null) p.needClientAuth = true
        s.sslParameters = p
        s.startHandshake()
        return s
    }

    /**
     * Called: any certificate may come in, its owner must hold the key (TLS checks the signature);
     * who it is, is decided afterwards. Calling: exactly one certificate is right.
     */
    private class Trust(val expect: String?) : X509ExtendedTrustManager() {
        private fun look(chain: Array<X509Certificate>?) {
            val c = chain?.firstOrNull() ?: throw CertificateException("no certificate")
            if (expect != null && sha256(c.encoded).hex() != expect) throw NotTheOne()
        }
        override fun checkClientTrusted(c: Array<X509Certificate>?, a: String?) = look(c)
        override fun checkClientTrusted(c: Array<X509Certificate>?, a: String?, s: Socket?) = look(c)
        override fun checkClientTrusted(c: Array<X509Certificate>?, a: String?, e: SSLEngine?) = look(c)
        override fun checkServerTrusted(c: Array<X509Certificate>?, a: String?) = look(c)
        override fun checkServerTrusted(c: Array<X509Certificate>?, a: String?, s: Socket?) = look(c)
        override fun checkServerTrusted(c: Array<X509Certificate>?, a: String?, e: SSLEngine?) = look(c)
        override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
    }

    class NotTheOne : CertificateException("another device")
}

fun SSLSocket.peerFp(): String? = try { sha256(session.peerCertificates[0].encoded).hex() } catch (e: SSLException) { null }
