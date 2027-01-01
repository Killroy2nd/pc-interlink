// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.killroy2nd.pcinterlink.app

import android.app.Notification
import android.app.NotificationManager
import android.os.SystemClock
import io.github.killroy2nd.pcinterlink.*
import kotlinx.serialization.json.JsonObject

/** Short words from a program on the PC, as a notification of their own kind, which Android's settings can silence. */
object Notices {
    const val A_MINUTE = 6
    private val times = HashMap<String, ArrayDeque<Long>>(); private var next = 0
    private fun clean(s: String, max: Int) = s.map { if (it.isISOControl()) ' ' else it }.joinToString("").trim().take(max)

    fun show(p: String, from: String, v: JsonObject) {
        val title = clean(v.text("title"), 80); val text = clean(v.text("text"), 400); val now = SystemClock.elapsedRealtime()
        val n = Link.app.getSystemService(NotificationManager::class.java); val mine = times.getOrPut(p) { ArrayDeque() }; while (mine.isNotEmpty() && mine.first() <= now - 60_000) mine.removeFirst()
        val state = if (!n.areNotificationsEnabled() || n.getNotificationChannel("pc")?.importance == NotificationManager.IMPORTANCE_NONE) "off" else if (title.isEmpty() || mine.size >= A_MINUTE) "many" else "shown"
        if (state == "shown") {
            mine.addLast(now); next = (next + 1) % 20 // at most twenty beside each other, then the oldest gives way
            n.notify(100 + next, Notification.Builder(Link.app, "pc").setSmallIcon(R.drawable.small).setContentTitle(title).setContentText(text).setSubText(from).setStyle(Notification.BigTextStyle().bigText(text)).setContentIntent(Link.open()).setAutoCancel(true).build())
        }
        Link.order { it.say(p, msg("notice_done", "id" to v.text("id").take(40), "state" to state)) }
    }
}
