// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.killroy2nd.pcinterlink.app

import android.app.Application
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.SharedPreferences
import android.media.AudioAttributes
import android.media.MediaPlayer
import android.media.RingtoneManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.os.SystemClock
import android.provider.Settings
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import io.github.killroy2nd.pcinterlink.*
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonPrimitive
import java.net.Socket
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.PrivateKey
import java.security.cert.X509Certificate
import java.security.spec.ECGenParameterSpec
import java.util.Date
import java.util.concurrent.Executors
import javax.security.auth.x500.X500Principal

class App : Application() { override fun onCreate() { super.onCreate(); Link.start(this) } }

/** The phone was restarted, or this app was renewed: a line that was on comes back. The work is done by [Link.start]; this only
 *  keeps Android waiting until it is through. Lines that were turned off stay off, and without one nothing is started. */
class Boot : BroadcastReceiver() {
    override fun onReceive(c: Context, i: Intent) {
        if (i.action != Intent.ACTION_BOOT_COMPLETED && i.action != Intent.ACTION_MY_PACKAGE_REPLACED) return
        val open: PendingResult? = goAsync(); var left = 80
        fun look() { if (Link.hub != null || Link.broken || --left < 0) open?.finish() else Link.onMainLater(100, ::look) }
        look()
    }
}

/** The key lives in the phone's key store and cannot be read out, not even by this app. */
private fun fromKeyStore(): Identity {
    val s = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
    if (!s.containsAlias("me")) KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, "AndroidKeyStore").apply {
        initialize(KeyGenParameterSpec.Builder("me", KeyProperties.PURPOSE_SIGN).setAlgorithmParameterSpec(ECGenParameterSpec("secp256r1"))
            .setDigests(KeyProperties.DIGEST_NONE, KeyProperties.DIGEST_SHA256, KeyProperties.DIGEST_SHA384, KeyProperties.DIGEST_SHA512)
            .setCertificateSubject(X500Principal("CN=pcinterlink")).setCertificateNotBefore(Date(0)).setCertificateNotAfter(Date(4102444800000)).build())
        generateKeyPair()
    }
    return Identity(s.getCertificate("me") as X509Certificate, s.getKey("me", null) as PrivateKey)
}

/** How a file is doing right now. */
class Moving(val peer: String, val incoming: Boolean, val at: Long, val size: Long)
/** Said at the bottom of the screen for a moment. */
class Word(val text: String, val button: String? = null, val press: () -> Unit = {})
/** What the pairing screen shows. */
data class Pairing(val step: Int = 1, val words: List<String> = emptyList(), val yes: Boolean = false, val peer: String = "", val name: String = "", val why: String? = null, val busy: Boolean = false)

/** The one place where the line, the screens and the service meet. */
object Link {
    lateinit var app: Context; private set
    lateinit var shelf: PhoneShelf; private set
    lateinit var prefs: SharedPreferences; private set
    private val main = Handler(Looper.getMainLooper())
    private val io = Executors.newSingleThreadExecutor { Thread(it, "orders") }
    private val wide = Executors.newCachedThreadPool()

    var hub by mutableStateOf<Hub?>(null); private set
    /** the key store did not work: nothing can be done without it */ var broken by mutableStateOf(false); private set
    private var beat by mutableIntStateOf(0)
    val moving = mutableStateMapOf<String, Moving>()
    var pairing by mutableStateOf<Pairing?>(null)
    var word by mutableStateOf<Word?>(null)
    var clip by mutableStateOf<Pair<String, String>?>(null)
    var ringing by mutableStateOf(false); private set
    var screenOn = false; private set
    @Volatile var socket: () -> Socket = ::Socket
    /** the tests have no key store */ var identity: () -> Identity = ::fromKeyStore

    fun start(c: Context) {
        app = c; shelf = PhoneShelf(c); prefs = c.getSharedPreferences("look", Context.MODE_PRIVATE)
        c.getSystemService(NotificationManager::class.java).createNotificationChannels(listOf(
            NotificationChannel("line", "Connection", NotificationManager.IMPORTANCE_LOW).apply { description = "Shows that the line is on"; setShowBadge(false) },
            NotificationChannel("files", "Files and copied text", NotificationManager.IMPORTANCE_DEFAULT), NotificationChannel("pc", "Notices from programs on your PC", NotificationManager.IMPORTANCE_DEFAULT), NotificationChannel("ring", "Ringing", NotificationManager.IMPORTANCE_HIGH).apply { setSound(null, null) }))
        io.execute {
            try {
                val name = Settings.Global.getString(c.contentResolver, "device_name") ?: Build.MODEL
                val h = Hub(Config(c.filesDir.resolve("line"), shelf, name, clock = SystemClock::elapsedRealtime, socket = { socket() }, version = c.getString(R.string.version), renews = Updates.on), identity()) { e -> main.post { heard(e) } }
                shelf.tidy(h.state.outs)
                // this app's own renewal is asked for anew, not continued; 0.2.3 and older left a half at each try
                h.tidy { it.part.startsWith("/") && it.placing == null }
                Updates.start(); main.post { hub = h; h.attentive = screenOn; if (h.state.peers.any { it.line }) LineService.wanted(c) }
            } catch (e: Exception) { android.util.Log.e("PCInterlink", "cannot start", e); main.post { broken = true } }
        }
    }

    /** Everything known. Reading this in a screen draws it again when something changes. */
    fun state(): State { beat; return hub?.state ?: State() }
    fun isOn(p: String): Boolean { beat; return hub?.isOn(p) == true }
    fun why(p: String): Lost? { beat; return hub?.why(p) }
    fun touch() { beat++ }
    fun touched() { beat }

    /** Orders go one after the other, off the screen's thread: each one is written to the disk. */
    fun order(f: (Hub) -> Unit) { val h = hub ?: return; io.execute { try { f(h) } catch (e: Exception) { android.util.Log.w("PCInterlink", "order", e) }; main.post(::touch) } }
    /** For what may take long. */
    fun aside(f: () -> Unit) = wide.execute(f)
    fun onMain(f: () -> Unit) = main.post(f)
    fun onMainLater(ms: Long, f: () -> Unit) { main.postDelayed(f, ms) }
    fun newerCode() = say("This code needs a newer PC Interlink.")
    fun say(text: String, button: String? = null, press: () -> Unit = {}) = main.post { word = Word(text, button, press) }

    fun seen(on: Boolean) { screenOn = on; hub?.attentive = on; LineService.search() }
    fun pref(k: String, or: Boolean): Boolean { beat; return prefs.getBoolean(k, or) }
    /** Writes. Not called pref: with a Boolean the reading one above would be taken without a word. */
    fun keep(k: String, v: Any) { prefs.edit().apply { if (v is Boolean) putBoolean(k, v) else if (v is String) putString(k, v) else @Suppress("UNCHECKED_CAST") putStringSet(k, v as Set<String>) }.apply(); touch() }

    // ---- what happens on the line ----

    private fun name(p: String) = hub?.state?.peer(p)?.name ?: "The PC"

    private fun heard(e: JsonObject) {
        val p = e.text("peer")
        when (e.text("ev")) {
            "file" -> file(e, p)
            "pair" -> when (e.text("step")) {
                "words" -> pairing = Pairing(2, (e["words"] as JsonArray).map { it.jsonPrimitive.content }, name = e.text("name"))
                "done" -> { pairing = Pairing(3, peer = p); LineService.wanted(app) }
                "failed" -> if (pairing?.step != 3) pairing = pairing?.copy(step = 1, why = e.text("why"), busy = false)
            }
            "line" -> if (e.text("state") == "on") { LineService.it?.battery(p); Notes.it?.sendAll(p) } else { LineService.search(); Far.state.remove(p); Far.media.remove(p); if (Far.count?.peer == p) Far.count = null }
            "want" -> { Notes.it?.sendAll(p); if (Texts.on()) Texts.set() else Texts.tell(p) }
            "clip" -> { clip = p to e.text("text"); if (!screenOn) notify(2, "files", "Copied text from ${name(p)}", "Tap to put it into your clipboard", open()) }
            "msg" -> (e["msg"] as JsonObject).let { v -> if (v.text("t") == "notice") Notices.show(p, name(p), v) else if (!Texts.heard(p, v)) Far.heard(p, name(p), v) }
            "ring" -> ring(e.yes("on"), name(p))
            "note_answer" -> Notes.it?.answer(e.text("id"), e.text("text"))
            "note_close" -> Notes.it?.close(e.text("id"))
        }
        LineService.it?.show(); touch()
    }

    private fun file(e: JsonObject, p: String) {
        val id = e.text("id"); val mine = e.yes("in"); val f = e.text("name")
        if (mine && (e.text("place") == Updates.file.path || hub?.state?.incoming(p, id)?.part?.startsWith("/") == true || id == renewing || e.yes("app"))) {
            val st = e.text("state"); renewing = if (st == "moving") id else null
            return Updates.heard(p, st, if (st == "moving") (e.count("at") ?: 0).toFloat() / maxOf(1, e.count("size") ?: 1) else null, e.text("place"), e.text("why"))
        }
        when (e.text("state")) {
            "moving" -> { moving[id] = Moving(p, mine, e.count("at") ?: 0, e.count("size") ?: 0); LineService.it?.awake(); return }
            "done" -> if (mine) {
                val to = e.text("where").replace("/", " / ")
                if (pref("tell", true)) {
                    say("$f went to $to", "Open") { open(e.text("place")) }
                    if (!screenOn) notify(id.hashCode(), "files", f, "From ${name(p)}, went to $to", view(e.text("place")))
                }
            } else say("$f is on ${name(p)}" + e.text("where").let { if (it.isEmpty()) "" else ", in " + it.replace("/", " / ") })
            "failed" -> say("$f: " + problem(e.text("why"), if (mine) "this phone" else name(p)))
        }
        if (e.text("state") != "waiting") { moving.remove(id); if (!mine) hub?.let { h -> io.execute { shelf.tidy(h.state.outs) } } }
    }

    /** the file that will be a newer copy of this app */ private var renewing: String? = null
    fun told(title: String, text: String) { if (!screenOn) notify(4, "files", title, text, open()) }

    // ---- files ----

    fun send(p: String, what: List<android.net.Uri>, mayComeBack: Boolean, then: () -> Unit = {}) = aside {
        for (u in what) try { val ref = shelf.keepFor(u, mayComeBack); hub?.send(p, ref) } catch (e: Exception) { say(problem((e as? Trouble)?.why ?: "unreadable", "this phone")) }
        onMain { touch(); if (!isOn(p)) say("Goes by itself once ${name(p)} is there"); then() }
    }
    private fun view(ref: String): PendingIntent = PendingIntent.getActivity(app, ref.hashCode(), viewer(ref), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
    private fun viewer(ref: String): Intent { val u = android.net.Uri.parse(ref); return Intent(Intent.ACTION_VIEW).setDataAndType(u, app.contentResolver.getType(u) ?: "*/*").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_GRANT_READ_URI_PERMISSION) }
    fun open(ref: String) { if (ref.startsWith("/")) return; try { app.startActivity(viewer(ref)) } catch (_: Exception) { say("No app on this phone opens this file") } }
    fun show(where: String) {
        fun go(i: Intent) = try { app.startActivity(i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); true } catch (_: Exception) { false }
        val u = android.provider.DocumentsContract.buildDocumentUri("com.android.externalstorage.documents", "primary:$where")
        if (!go(Intent(Intent.ACTION_VIEW).setDataAndType(u, android.provider.DocumentsContract.Document.MIME_TYPE_DIR)) && !go(Intent(android.app.DownloadManager.ACTION_VIEW_DOWNLOADS))) say("It is in $where")
    }

    // ---- telling ----

    fun open(): PendingIntent = PendingIntent.getActivity(app, 0, Intent(app, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
    private fun notify(id: Int, channel: String, title: String, text: String, tap: PendingIntent) =
        app.getSystemService(NotificationManager::class.java).notify(id, Notification.Builder(app, channel).setSmallIcon(R.drawable.small).setContentTitle(title).setContentText(text).setContentIntent(tap).setAutoCancel(true).build())

    private var player: MediaPlayer? = null
    private val quiet = Runnable { ring(false, "") }
    fun ring(on: Boolean, who: String) {
        main.removeCallbacks(quiet); player?.run { try { stop() } catch (_: IllegalStateException) { }; release() }; player = null; ringing = on
        val n = app.getSystemService(NotificationManager::class.java)
        if (!on) return n.cancel(3)
        main.postDelayed(quiet, 60_000)
        notify(3, "ring", "$who is looking for this phone", "Tap to stop ringing", open())
        // as an alarm: also heard when the phone is set to silent
        try { player = MediaPlayer().apply { setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ALARM).build()); setDataSource(app, RingtoneManager.getActualDefaultRingtoneUri(app, RingtoneManager.TYPE_ALARM) ?: Settings.System.DEFAULT_RINGTONE_URI); isLooping = true; prepare(); start() } }
        catch (_: Exception) { }
    }

    fun staysAwake(): Boolean { beat; return app.getSystemService(PowerManager::class.java).isIgnoringBatteryOptimizations(app.packageName) }
}

fun problem(why: String, n: String) = when (why) {
    "space" -> "Not enough room on $n"; "folder" -> "The folder on $n is not there"; "denied" -> "$n may not write into that folder"; "checksum" -> "It arrived damaged several times"
    "missing" -> "The file is not here any more"; "unreadable" -> "This file may not be read"; "changing" -> "The file keeps changing"; else -> "$n did not accept it"
}
