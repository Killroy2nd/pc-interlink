// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.killroy2nd.pcinterlink.app

import android.app.Notification
import android.app.RemoteInput
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.provider.Settings
import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification
import io.github.killroy2nd.pcinterlink.*

/** Passes notifications on: only when the user allowed it in Android, turned it on here, and the PC wants them. */
class Notes : NotificationListenerService() {
    companion object {
        var it: Notes? = null; private set
        /** what the PCs have been told, with the app it is from */ private val told = java.util.concurrent.ConcurrentHashMap<String, String>()
        /** what has made itself heard there already: it must not do so again after every break of the line */ private val heard: MutableSet<String> = java.util.concurrent.ConcurrentHashMap.newKeySet()
        private fun takeBack(gone: Set<String>) { told.keys.removeAll(gone); Link.order { h -> h.state.peers.forEach { p -> gone.forEach { id -> h.say(p.fp, msg("note_gone", "id" to id)) } } } }
        /** After every change of the switches: take back what may not be shown any more, send what may be shown again. */
        fun set() {
            val on = Link.prefs.getBoolean("notes", false); val quiet = Link.prefs.getStringSet("quiet", emptySet())!!
            takeBack(told.filter { !on || it.value in quiet }.keys.toSet())
            if (on) Link.state().peers.forEach { p -> it?.sendAll(p.fp) }
        }
        fun allowed(c: Context) = Settings.Secure.getString(c.contentResolver, "enabled_notification_listeners").orEmpty().split(':').any { it.startsWith(c.packageName + "/") }
        fun ask(c: Context) { try { c.startActivity(Intent(Settings.ACTION_NOTIFICATION_LISTENER_DETAIL_SETTINGS).putExtra(Settings.EXTRA_NOTIFICATION_LISTENER_COMPONENT_NAME, ComponentName(c, Notes::class.java).flattenToString()).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
            catch (_: Exception) { c.startActivity(Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) } }
        fun label(c: Context, p: String): String = try { c.packageManager.run { getApplicationLabel(getApplicationInfo(p, 0)).toString() } } catch (_: Exception) { p.substringAfterLast('.').replaceFirstChar(Char::uppercase) }
    }
    override fun onListenerConnected() { it = this; Link.hub?.state?.peers?.forEach { p -> sendAll(p.fp) } }
    override fun onListenerDisconnected() { it = null; takeBack(told.keys.toSet()) }
    override fun onDestroy() { it = null; super.onDestroy() }

    private fun active() = try { activeNotifications.orEmpty() } catch (_: Exception) { emptyArray() }
    private fun fits(n: StatusBarNotification): Boolean {
        if (n.packageName == packageName || n.isOngoing || n.notification.flags and Notification.FLAG_GROUP_SUMMARY != 0 || n.notification.visibility == Notification.VISIBILITY_SECRET) return false
        val seen = Link.prefs.getStringSet("seen", emptySet())!!
        if (n.packageName !in seen) Link.onMain { Link.keep("seen", seen + n.packageName) }
        return n.packageName !in Link.prefs.getStringSet("quiet", emptySet())!!
    }
    private fun on(p: String) = Link.prefs.getBoolean("notes", false) && Link.hub?.wantsNotes(p) == true
    private fun words(n: StatusBarNotification) = n.notification.extras.let { x ->
        msg("note", "id" to sha256(n.key.encodeToByteArray()).hex(), "app" to label(this, n.packageName), "title" to x.getCharSequence(Notification.EXTRA_TITLE)?.toString().orEmpty().take(300),
            "text" to (x.getCharSequence(Notification.EXTRA_BIG_TEXT) ?: x.getCharSequence(Notification.EXTRA_TEXT))?.toString().orEmpty().take(4000), "answer" to (field(n) != null))
    }
    fun sendAll(p: String) { if (on(p)) active().filter(::fits).sortedBy { it.postTime }.takeLast(30).forEach { send(it, listOf(p)) } }
    private fun send(n: StatusBarNotification, to: List<String>) {
        val m = words(n); val id = m.text("id"); val now = System.currentTimeMillis(); told[id] = n.packageName
        Link.order { h -> to.forEach { p -> val k = "$p $id ${n.postTime}"; if (heard.size > 3000) heard.clear()
            if (h.say(p, kotlinx.serialization.json.JsonObject(m + msg("note", "old" to (k in heard || n.postTime < now - 60_000))))) heard.add(k) } }
    }

    override fun onNotificationPosted(n: StatusBarNotification) {
        if (!fits(n)) return
        val l = Link.hub?.state?.peers.orEmpty().filter { on(it.fp) }; if (l.isEmpty()) return
        send(n, l.map { it.fp })
    }
    override fun onNotificationRemoved(n: StatusBarNotification) {
        val l = Link.hub?.state?.peers.orEmpty().filter { on(it.fp) }; if (l.isEmpty()) return
        val id = sha256(n.key.encodeToByteArray()).hex(); told.remove(id); val m = msg("note_gone", "id" to id); Link.order { h -> l.forEach { h.say(it.fp, m) } }
    }

    private fun find(id: String) = if (Link.prefs.getBoolean("notes", false)) active().find { sha256(it.key.encodeToByteArray()).hex() == id && fits(it) } else null
    private fun field(n: StatusBarNotification) = n.notification.actions.orEmpty().firstNotNullOfOrNull { a -> a.remoteInputs?.firstOrNull { it.allowFreeFormInput }?.let { a to it } }
    fun answer(id: String, text: String) {
        val (a, f) = find(id)?.let(::field) ?: return
        try { a.actionIntent.send(this, 0, Intent().also { RemoteInput.addResultsToIntent(arrayOf(f), it, Bundle().apply { putCharSequence(f.resultKey, text.take(4000)) }) }) } catch (_: Exception) { }
    }
    fun close(id: String) { find(id)?.let { cancelNotification(it.key) } }
}
