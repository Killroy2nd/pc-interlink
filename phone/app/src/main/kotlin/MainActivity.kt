// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.killroy2nd.pcinterlink.app

import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import io.github.killroy2nd.pcinterlink.Code

class MainActivity : ComponentActivity() {
    private val here = Here("home")
    override fun onCreate(b: Bundle?) { super.onCreate(b); enableEdgeToEdge(); if (b == null) taken(intent); setContent { Root(here) } }
    override fun onNewIntent(i: Intent) { super.onNewIntent(i); taken(i) }
    /** A code read by the phone's camera app. It only starts the comparing of words; without a "yes" on both sides nothing is linked. */
    private fun taken(i: Intent) {
        if (i.action != Intent.ACTION_VIEW || Link.pairing != null) return
        val s = i.dataString.orEmpty(); val c = Code.parse(s)
        if (c != null) whenReady { join(c) } else if (Code.newer(s)) whenReady { Link.newerCode() }
    }
    private fun whenReady(f: () -> Unit) { if (Link.hub != null) f() else if (!Link.broken) window.decorView.postDelayed({ whenReady(f) }, 100) }
    override fun onStart() { super.onStart(); Link.seen(true); if (Link.state().peers.any { it.line }) LineService.wanted(this); Link.touch() }
    /** The volume keys belong to the PC while its remote is on the screen. */
    override fun dispatchKeyEvent(e: android.view.KeyEvent): Boolean {
        val up = when (e.keyCode) { android.view.KeyEvent.KEYCODE_VOLUME_UP -> true; android.view.KeyEvent.KEYCODE_VOLUME_DOWN -> false; else -> return super.dispatchKeyEvent(e) }
        if (Far.keys == null || Link.ringing || Link.pairing != null) return super.dispatchKeyEvent(e)
        return if (e.action == android.view.KeyEvent.ACTION_DOWN) Far.key(up) else true
    }
    override fun onResume() { super.onResume(); Setup.back(); Updates.back(); Updates.daily() }
    override fun onStop() { super.onStop(); Link.seen(false) }
}

/** "Share" in any other app: to which device? With one device there is nothing to ask. */
class ShareActivity : ComponentActivity() {
    override fun onCreate(b: Bundle?) { super.onCreate(b); enableEdgeToEdge(); ready() }
    private fun ready() {
        if (isFinishing) return
        if (Link.hub == null && !Link.broken) { window.decorView.postDelayed(::ready, 100); return }
        val l = Link.state().peers
        when (l.size) {
            0 -> { startActivity(Intent(this, MainActivity::class.java)); finish() }
            1 -> go(l[0].fp)
            else -> setContent { CompositionLocalProvider(LocalColors provides Dark) { Column(Modifier.fillMaxSize().background(C.bg).safeDrawingPadding().verticalScroll(rememberScrollState()).padding(20.dp), Arrangement.spacedBy(14.dp)) {
                H("Send to", size = 34.sp); l.forEach { p -> Choice(p.name, if (Link.isOn(p.fp)) "Connected" else "Goes by itself once it is there", false) { go(p.fp) } }; Btn("Cancel", Modifier.fillMaxWidth(), kind = "line") { finish() } } } }
        }
    }
    @Suppress("DEPRECATION") private fun go(p: String) {
        val i = intent
        val files = if (i.action == Intent.ACTION_SEND_MULTIPLE) i.getParcelableArrayListExtra<Uri>(Intent.EXTRA_STREAM).orEmpty() else listOfNotNull(i.getParcelableExtra<Uri>(Intent.EXTRA_STREAM))
        // never a way to our own private files
        val good = files.filter { it.scheme == "content" && it.authority?.startsWith(packageName) != true }
        val text = i.getStringExtra(Intent.EXTRA_TEXT)
        if (good.isNotEmpty()) {
            val app = applicationContext
            android.widget.Toast.makeText(app, "On its way to " + (Link.state().peer(p)?.name ?: ""), android.widget.Toast.LENGTH_SHORT).show()
            // the right to read the shared files ends with this window, therefore it closes only when they are ours
            LineService.wanted(this); Link.send(p, good, false) { finish() }; moveTaskToBack(true)
        } else if (text != null) Link.order { Link.say(if (it.say(p, io.github.killroy2nd.pcinterlink.msg("clip", "text" to text.take(30_000)))) "Sent" else "Not connected") }
        if (good.isEmpty()) finish()
    }
}
