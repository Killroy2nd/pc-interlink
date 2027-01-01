// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.killroy2nd.pcinterlink.app

import android.app.Notification
import android.app.Service
import android.content.*
import android.content.pm.ServiceInfo
import android.net.ConnectivityManager
import android.net.LinkProperties
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import android.net.wifi.WifiManager
import android.os.BatteryManager
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.PowerManager
import io.github.killroy2nd.pcinterlink.*
import java.net.InetSocketAddress
import java.net.Socket

private const val TYPE = "_pcinterlink._tcp"

/** Keeps the line while nobody looks at the app. Android wants a small notification for that. */
class LineService : Service() {
    companion object {
        var it: LineService? = null; private set
        fun wanted(c: Context) { try { c.startForegroundService(Intent(c, LineService::class.java)) } catch (_: Exception) { /* not allowed from the background; comes with the next look at the app */ } }
        fun search() { it?.look() }
    }
    private val main = Handler(Looper.getMainLooper())
    private lateinit var net: ConnectivityManager; private lateinit var nsd: NsdManager
    private lateinit var wake: PowerManager.WakeLock; private lateinit var wifi: WifiManager.WifiLock; private lateinit var cast: WifiManager.MulticastLock
    private var home: Network? = null; private var said = ""; private var pct = -1; private var charging = false

    override fun onBind(i: Intent?): IBinder? = null
    override fun onStartCommand(i: Intent?, f: Int, id: Int): Int {
        try { startForeground(1, note(), ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE) } catch (_: Exception) { stopSelf() }
        return START_STICKY
    }
    override fun onCreate() {
        super.onCreate(); it = this
        net = getSystemService(ConnectivityManager::class.java); nsd = getSystemService(NsdManager::class.java)
        wake = getSystemService(PowerManager::class.java).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "pcinterlink:file").apply { setReferenceCounted(false) }
        getSystemService(WifiManager::class.java).let { w ->
            @Suppress("DEPRECATION") run { wifi = w.createWifiLock(WifiManager.WIFI_MODE_FULL_HIGH_PERF, "pcinterlink:file").apply { setReferenceCounted(false) } }
            cast = w.createMulticastLock("pcinterlink:search").apply { setReferenceCounted(false) }
        }
        Link.socket = { home?.socketFactory?.createSocket() ?: Socket() }
        Link.hub?.network = false
        net.registerNetworkCallback(NetworkRequest.Builder().addTransportType(NetworkCapabilities.TRANSPORT_WIFI).addTransportType(NetworkCapabilities.TRANSPORT_ETHERNET)
            .removeCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET).build(), atHome, main)
        registerReceiver(power, IntentFilter(Intent.ACTION_BATTERY_CHANGED))
        announce()
    }
    override fun onDestroy() {
        it = null; unregisterReceiver(power); net.unregisterNetworkCallback(atHome); main.removeCallbacksAndMessages(null); stopLooking()
        try { nsd.unregisterService(announced) } catch (_: IllegalArgumentException) { }
        letSleep.run(); super.onDestroy()
    }

    private val atHome = object : ConnectivityManager.NetworkCallback() {
        override fun onLinkPropertiesChanged(n: Network, p: LinkProperties) { home = n; Link.hub?.network = true; look() }
        override fun onLost(n: Network) { if (home == n) { home = null; Link.hub?.network = false }; Link.touch() }
    }

    // ---- the small notification ----

    private fun words(): String {
        val s = Link.hub?.state ?: return "Starting"
        val on = s.peers.filter { Link.hub!!.isOn(it.fp) }
        return if (on.isNotEmpty()) "Connected to " + on.joinToString(", ") { it.name } else if (s.peers.any { it.line }) "Waiting for " + s.peers.filter { it.line }.joinToString(", ") { it.name } else "Turned off"
    }
    private fun note(): Notification { said = words(); return Notification.Builder(this, "line").setSmallIcon(R.drawable.small).setContentTitle(said).setContentIntent(Link.open()).setOngoing(true).setShowWhen(false).build() }
    fun show() {
        if (Link.hub?.state?.peers?.none { it.line } == true) return stopSelf() // nothing to keep
        if (always()) { if (!wifi.isHeld) wifi.acquire() } else if (!wake.isHeld && wifi.isHeld) wifi.release()
        if (words() != said) getSystemService(android.app.NotificationManager::class.java).notify(1, note())
    }

    /** "Always": the Wi-Fi stays fully awake too, which costs a little battery. */
    private fun always() = Link.hub?.let { h -> h.state.peers.any { it.keep == "always" && h.isOn(it.fp) } } == true

    /** While a file moves the phone must not doze off in the middle. */
    private val letSleep = Runnable { if (wake.isHeld) wake.release(); if (wifi.isHeld && (it !== this || !always())) wifi.release() }
    fun awake() { wake.acquire(30_000); if (!wifi.isHeld) wifi.acquire(); main.removeCallbacks(letSleep); main.postDelayed(letSleep, 20_000) }

    // ---- battery ----

    private val power = object : BroadcastReceiver() {
        override fun onReceive(c: Context, i: Intent) {
            val n = i.getIntExtra(BatteryManager.EXTRA_LEVEL, -1) * 100 / maxOf(1, i.getIntExtra(BatteryManager.EXTRA_SCALE, 100)); val ch = i.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0) != 0
            if (n != pct || ch != charging) { pct = n; charging = ch; Link.hub?.state?.peers?.forEach { battery(it.fp) } }
        }
    }
    fun battery(p: String) { if (pct >= 0) Link.order { it.say(p, msg("battery", "pct" to pct, "charging" to charging)) } }

    // ---- finding each other ----

    private val announced = object : NsdManager.RegistrationListener {
        override fun onServiceRegistered(i: NsdServiceInfo) { }
        override fun onRegistrationFailed(i: NsdServiceInfo, e: Int) { }
        override fun onServiceUnregistered(i: NsdServiceInfo) { }
        override fun onUnregistrationFailed(i: NsdServiceInfo, e: Int) { }
    }
    /** Says "here I am" with a number that only paired devices can read as us. */
    private fun announce() {
        val h = Link.hub ?: return main.postDelayed(::announce, 500).let { }
        h.network = home != null
        try { nsd.registerService(NsdServiceInfo().apply { serviceName = tagOf(h.me.fp); serviceType = TYPE; port = h.port }, NsdManager.PROTOCOL_DNS_SD, announced) } catch (_: Exception) { }
        look()
    }

    private var looking: NsdManager.DiscoveryListener? = null
    private val enough = Runnable { stopLooking() }
    private val again = Runnable { look() }
    /** Half a minute at a time, and only while somebody is missing: searching costs battery. */
    fun look() {
        val s = Link.hub?.state ?: return
        main.removeCallbacks(again)
        if (home == null || s.peers.none { it.line && Link.hub?.isOn(it.fp) != true }) return
        main.removeCallbacks(enough); main.postDelayed(enough, 30_000); main.postDelayed(again, if (Link.screenOn) 35_000 else 600_000)
        if (looking != null) return
        val l = object : NsdManager.DiscoveryListener {
            override fun onDiscoveryStarted(t: String) { }
            override fun onDiscoveryStopped(t: String) { }
            override fun onStartDiscoveryFailed(t: String, e: Int) { if (looking === this) looking = null }
            override fun onStopDiscoveryFailed(t: String, e: Int) { }
            override fun onServiceLost(i: NsdServiceInfo) { }
            override fun onServiceFound(i: NsdServiceInfo) { if (Link.hub?.state?.peers?.any { tagOf(it.fp) == i.serviceName } == true) where(i, 3) }
        }
        looking = l
        try { cast.acquire(); nsd.discoverServices(TYPE, NsdManager.PROTOCOL_DNS_SD, l) } catch (_: Exception) { looking = null }
    }
    private fun stopLooking() { looking?.let { try { nsd.stopServiceDiscovery(it) } catch (_: Exception) { } }; looking = null; if (cast.isHeld) cast.release() }
    /** Older Androids answer only one such question at a time, hence the retries. */
    private fun where(i: NsdServiceInfo, tries: Int) {
        @Suppress("DEPRECATION") nsd.resolveService(i, object : NsdManager.ResolveListener {
            override fun onResolveFailed(x: NsdServiceInfo, e: Int) { if (tries > 0) main.postDelayed({ where(i, tries - 1) }, 700) }
            override fun onServiceResolved(x: NsdServiceInfo) { val at = InetSocketAddress(x.host ?: return, x.port); Link.order { it.found(x.serviceName, listOf(at)) } }
        })
    }
}
