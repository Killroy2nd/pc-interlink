// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.killroy2nd.pcinterlink.app

import android.Manifest
import android.app.Activity
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import android.database.ContentObserver
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.provider.ContactsContract
import android.telephony.SmsManager
import io.github.killroy2nd.pcinterlink.*
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import java.util.concurrent.Executors

/**
 * Text messages (SMS) on the PC: only when the user turned it on here, Android allows it, and the PC wants it.
 * The PC can read and answer what is there. It names a conversation, never a number, so it cannot write to strangers.
 */
object Texts {
    private val SMS = Uri.parse("content://sms"); private val NEED = arrayOf(Manifest.permission.READ_SMS, Manifest.permission.SEND_SMS)
    private const val TALKS = 50; private const val ROWS = 3000; private const val PAGE = 50; private const val ROOM = 150_000; private const val LONGEST = 1500; private const val MANY = 20; private const val SPELL = 10 * 60_000L
    private val work = Executors.newSingleThreadExecutor { Thread(it, "texts") }; private val main = Handler(Looper.getMainLooper())
    private val c get() = Link.app
    private fun has(p: String) = c.checkSelfPermission(p) == PackageManager.PERMISSION_GRANTED
    val need get() = NEED.clone()
    fun there() = c.packageManager.hasSystemFeature(PackageManager.FEATURE_TELEPHONY)
    fun allowed() = NEED.all(::has)
    fun on() = Link.pref("texts", false) && allowed()
    fun names() = Link.pref("names", false) && has(Manifest.permission.READ_CONTACTS)
    private fun may(p: String) = Link.hub?.wantsTexts(p) == true

    // ---- watching ----

    private var watching = false
    private val changed = Runnable { tellAll() }
    private val eye = object : ContentObserver(main) { override fun onChange(self: Boolean) { main.removeCallbacks(changed); main.postDelayed(changed, 400) } }
    /** After every change of the switches; also when a PC connects. */
    fun set() = Link.onMain {
        val want = on()
        if (want != watching) { try { if (want) c.contentResolver.registerContentObserver(SMS, true, eye) else c.contentResolver.unregisterContentObserver(eye); watching = want } catch (_: SecurityException) { } }
        who.clear(); tellAll()
    }
    private fun tellAll() = Link.hub?.state?.peers.orEmpty().forEach { tell(it.fp) }
    fun tell(p: String) { if (may(p)) work.execute { Link.hub?.say(p, list()) } }

    fun heard(p: String, v: JsonObject): Boolean { when (v.text("t")) {
        "texts_open" -> if (may(p) && on()) work.execute { talk(v.text("id"), v.count("before"))?.let { Link.hub?.say(p, it) } }
        "text_send" -> work.execute { send(p, v.text("ref").take(40), v.text("id"), v.text("text")) }
        else -> return false
    }; return true }

    // ---- reading ----

    private class Row(val id: String, val talk: String, val number: String, val at: Long, val text: String, val type: Int, val read: Boolean, val sim: Int)
    private fun rows(where: String?, args: Array<String>?, each: (Row) -> Boolean) {
        val cols = arrayOf("_id", "thread_id", "address", "date", "body", "type", "read", "sub_id")
        val q = try { c.contentResolver.query(SMS, cols, where, args, "date DESC") } catch (_: IllegalArgumentException) { c.contentResolver.query(SMS, cols.copyOf(7).requireNoNulls(), where, args, "date DESC") }
        q?.use { k -> var n = 0; while (k.moveToNext() && n++ < ROWS) { val r = Row(k.getString(0).orEmpty(), k.getString(1).orEmpty(), k.getString(2).orEmpty(), k.getLong(3), k.getString(4).orEmpty(), k.getInt(5), k.getInt(6) != 0, if (k.columnCount > 7 && !k.isNull(7)) k.getInt(7) else -1); if (r.type != 3 && !each(r)) break } }
    }
    private val who = java.util.concurrent.ConcurrentHashMap<String, String>()
    private fun name(number: String): String = if (!names()) number else who.getOrPut(number) {
        try { c.contentResolver.query(Uri.withAppendedPath(ContactsContract.PhoneLookup.CONTENT_FILTER_URI, Uri.encode(number)), arrayOf(ContactsContract.PhoneLookup.DISPLAY_NAME), null, null, null)?.use { if (it.moveToFirst()) it.getString(0) else null } } catch (_: Exception) { null } ?: number }
    /** Banks and shops often send under a name; nobody can answer that. */
    private fun answerable(numbers: Set<String>) = numbers.size == 1 && numbers.first().let { n -> n.any(Char::isDigit) && n.none(Char::isLetter) }
    /** Without what a screen cannot show; the other side does not take it either. */
    private fun clean(s: String) = s.filter { !it.isISOControl() || it == '\n' }

    private fun list(): JsonObject {
        if (!Link.pref("texts", false)) return msg("texts", "state" to "off")
        if (!allowed()) return msg("texts", "state" to "denied")
        return try {
            val first = LinkedHashMap<String, Row>(); val numbers = HashMap<String, MutableSet<String>>(); val new = HashSet<String>()
            rows(null, null) { r -> if (r.talk in first || first.size < TALKS) { first.getOrPut(r.talk) { r }; if (r.number.isNotEmpty()) numbers.getOrPut(r.talk) { LinkedHashSet() }.add(r.number); if (r.type == 1 && !r.read) new.add(r.talk) }; true }
            msg("texts", "state" to "ready", "list" to JsonArray(first.values.map { r -> val n = numbers[r.talk].orEmpty()
                row("id" to r.talk, "who" to n.take(4).joinToString(", ", transform = ::name).ifEmpty { "Unknown" }.take(120), "at" to r.at / 1000, "last" to clean(r.text).take(200), "me" to (r.type != 1), "new" to (r.talk in new), "answer" to answerable(n)) }))
        } catch (_: SecurityException) { msg("texts", "state" to "denied") } catch (e: Exception) { android.util.Log.w("PCInterlink", "texts: " + e.javaClass.simpleName); msg("texts", "state" to "trouble") }
    }
    private fun talk(id: String, before: Long?): JsonObject? = try {
        val l = ArrayList<JsonObject>(); var room = ROOM; var more = false
        rows(if (before == null) "thread_id=?" else "thread_id=? AND date<?", if (before == null) arrayOf(id) else arrayOf(id, "${(before + 1) * 1000}")) { r ->
            val x = row("id" to r.id, "at" to r.at / 1000, "me" to (r.type != 1), "text" to clean(r.text).take(4000), "state" to when (r.type) { 4, 6 -> "sending"; 5 -> "failed"; else -> "" })
            room -= x.toString().encodeToByteArray().size; if (l.size >= PAGE || room < 0) { more = true; false } else l.add(x) }
        msg("talk", "id" to id, "list" to JsonArray(l.reversed()), "more" to more, "before" to before)
    } catch (_: Exception) { null }

    // ---- answering ----

    private val done = ArrayDeque<String>(); private val times = ArrayDeque<Long>()
    private fun send(p: String, ref: String, id: String, text: String) {
        fun say(state: String, why: String = "") { Link.hub?.say(p, msg("text_sent", "ref" to ref, "state" to state, "why" to why)) }
        if (!may(p) || !on()) return say("failed", "off")
        // the same order twice is still one message
        if (ref.isEmpty() || ref in done) return
        val t = clean(text).trim(); if (t.isEmpty() || t.length > LONGEST) return say("failed", "long")
        val now = android.os.SystemClock.elapsedRealtime(); while (times.isNotEmpty() && times.first() < now - SPELL) times.removeFirst()
        // texts can cost money: a PC in wrong hands must not send hundreds
        if (times.size >= MANY) return say("failed", "many")
        val numbers = LinkedHashSet<String>(); var sim = -1
        try { rows("thread_id=?", arrayOf(id)) { r -> if (r.number.isNotEmpty()) numbers.add(r.number); if (sim < 0) sim = r.sim; true } } catch (_: Exception) { return say("failed", "off") }
        if (!answerable(numbers)) return say("failed", "nobody")
        done.addLast(ref); if (done.size > 200) done.removeFirst(); times.addLast(now)
        try {
            val m = if (Build.VERSION.SDK_INT >= 31) c.getSystemService(SmsManager::class.java).let { if (sim >= 0) it.createForSubscriptionId(sim) else it } else @Suppress("DEPRECATION") if (sim >= 0) SmsManager.getSmsManagerForSubscriptionId(sim) else SmsManager.getDefault()
            val parts = m.divideMessage(t); val what = c.packageName + ".SENT." + ref.filter(Char::isLetterOrDigit); var left = parts.size; var bad = ""
            val ear = object : BroadcastReceiver() { override fun onReceive(x: Context, i: Intent) {
                if (resultCode != Activity.RESULT_OK && bad.isEmpty()) bad = when (resultCode) { SmsManager.RESULT_ERROR_NO_SERVICE, SmsManager.RESULT_ERROR_RADIO_OFF -> "signal"; else -> "phone" }
                if (--left == 0) { c.unregisterReceiver(this); Link.aside { if (bad.isEmpty()) say("sent") else say("failed", bad) } } } }
            if (Build.VERSION.SDK_INT >= 33) c.registerReceiver(ear, IntentFilter(what), Context.RECEIVER_NOT_EXPORTED) else @Suppress("UnspecifiedRegisterReceiverFlag") c.registerReceiver(ear, IntentFilter(what))
            say("sending")
            m.sendMultipartTextMessage(numbers.first(), null, parts, ArrayList(parts.indices.map { PendingIntent.getBroadcast(c, it, Intent(what).setPackage(c.packageName), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_ONE_SHOT) }), null)
        } catch (e: Exception) { android.util.Log.w("PCInterlink", "text: " + e.javaClass.simpleName); say("failed", "phone") }
    }
}
/** One entry of a list: like a message, without its kind. */
private fun row(vararg v: Pair<String, Any?>) = JsonObject(v.associate { (k, x) -> k to json(x) })
