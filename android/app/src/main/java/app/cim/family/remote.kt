package app.cim.family

import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONObject
import java.net.InetSocketAddress
import java.net.Socket
import java.net.URI
import java.util.concurrent.TimeUnit

/**
 * @brief Picks how the app reaches its server: the paired URL when it answers
 * (home network, or a server with a public address), otherwise the direct
 * cimlink link (Link.kt) found through the server's gateways and the DHT. Api
 * asks base() for every request, so the rest of the app never knows which.
 */
object Remote {
    /** Gateways a fresh install tries before it has heard the server's own list
     *  (host:port of machines running modules/remote_access/gateway.py). */
    val DEFAULT_GATEWAYS: List<String> = emptyList()
    val DEFAULT_STUN = listOf("stun.l.google.com:19302", "stun.cloudflare.com:3478")
    private const val DIRECT_TTL_MS = 60_000L
    private const val CONFIG_TTL_MS = 6 * 3600_000L
    /** How often to re-read the server's config while the phone has no way out (no gateway,
     *  DHT off): turning the DHT on at the server should reach the phone before it leaves. */
    private const val CONFIG_TTL_NO_ROUTE_MS = 10 * 60_000L
    private const val LINK_IDLE_MS = 3 * 60_000L

    private var link: Link? = null
    /** The prefs the current link was made with (to save its DHT state when it closes). */
    private var linkPrefs: Prefs? = null
    private var directAt = 0L
    private var directOk = false
    private val http = OkHttpClient.Builder().connectTimeout(4, TimeUnit.SECONDS).readTimeout(6, TimeUnit.SECONDS).build()

    init {
        Thread({
            while (true) {
                try { Thread.sleep(30_000) } catch (e: InterruptedException) { break }
                synchronized(this) {
                    val l = link
                    if (l != null) linkPrefs?.let { keepState(it, l) }   // a warm table for whatever comes next
                    if (l != null && (!l.alive || l.idleMillis > LINK_IDLE_MS)) { l.close(); link = null }
                }
            }
        }, "cimlink-idle").apply { isDaemon = true; start() }
    }

    /** @brief The base URL for the next request (blocking: may set up the link first). */
    @Synchronized fun base(prefs: Prefs): String {
        val url = prefs.serverUrl.trimEnd('/')
        val now = System.currentTimeMillis()
        // paired for remote access without a URL: there is nothing to try directly
        if (url.isEmpty()) {
            if (!prefs.remoteEnabled) throw ApiException(prefs.str(R.string.remote_no_address))
            return "http://127.0.0.1:" + ensureLink(prefs).localPort
        }
        if (!prefs.remoteEnabled) {
            // still learn, now and then, whether the server offers it (that turns it on here)
            if (now - prefs.remoteConfigAt > configTtl(prefs)) fetchConfig(prefs, url)
            if (!prefs.remoteEnabled) return url
        }
        if (now - directAt > DIRECT_TTL_MS) { directOk = reachable(url); directAt = now }
        if (directOk) {
            if (now - prefs.remoteConfigAt > configTtl(prefs)) fetchConfig(prefs, url)
            prefs.linkStatus = prefs.str(R.string.remote_direct, url)
            return url
        }
        return "http://127.0.0.1:" + ensureLink(prefs).localPort
    }

    /** @brief Forget the direct-reachability verdict (the network changed, a request failed). */
    @Synchronized fun recheck() { directAt = 0L }

    /** @brief Settings -> "Test remote link": build the link even at home and ping through it.
     *  @return the message to show, and whether it is an error */
    fun test(ctx: android.content.Context, prefs: Prefs): Pair<String, Boolean> {
        // re-read the server's gateways / DHT setting first (when its URL answers), so a
        // change made at the server is what gets tested
        val url = prefs.serverUrl.trimEnd('/')
        if (url.isNotEmpty() && reachable(url)) fetchConfig(prefs, url)
        val l = synchronized(this) { ensureLink(prefs) }
        val j = Api(prefs, "http://127.0.0.1:" + l.localPort).ping()
        return ctx.getString(R.string.remote_linked, l.pathNote, j.optString("name")) to false
    }

    /** @brief Keep what this link learnt for the next one: the DHT nodes (merged with the
     *  saved ones, so a session that reached nothing doesn't wipe a good table) and where
     *  the server answered. */
    private fun keepState(prefs: Prefs, l: Link) {
        val fresh = l.dhtState()
        if (fresh.isNotEmpty()) prefs.dhtState = Dht.mergeState(prefs.dhtState, fresh)
        if (l.alive) l.serverAddrs().takeIf { it.isNotEmpty() }?.let { prefs.lastServerAddrs = it.joinToString("\n") }
    }

    private fun lastServer(prefs: Prefs): List<InetSocketAddress> =
        lines(prefs.lastServerAddrs).mapNotNull { LinkProto.splitHostPort(it, 0) }
            .filter { it.second > 0 }.mapNotNull { LinkProto.resolve(it.first, it.second).firstOrNull() }

    private fun ensureLink(prefs: Prefs): Link {
        link?.let { if (it.alive) return it; keepState(prefs, it); it.close() }
        link = null
        if (lines(prefs.remoteGateways).isEmpty() && !prefs.remoteDht) {
            prefs.linkStatus = prefs.str(R.string.remote_no_link, prefs.str(R.string.remote_no_gateway))
            throw ApiException(prefs.str(R.string.remote_unreachable_no_gateway))
        }
        val cfg = LinkConfig(prefs.privateKey, prefs.serverPub ?: throw ApiException(prefs.str(R.string.error_not_paired)),
            gateways = lines(prefs.remoteGateways), stun = lines(prefs.remoteStun), dht = prefs.remoteDht,
            dhtState = prefs.dhtState, lastServer = lastServer(prefs))
        val l = Link(cfg)
        try {
            // DHT only (no gateway): a knock plus a lookup take ~40 s on a cold table; allow two rounds
            try { l.connect(if (lines(prefs.remoteGateways).isEmpty()) 90_000 else 45_000) }
            finally { keepState(prefs, l) }   // warm next time (merged: a failed attempt keeps the old table)
            l.serveLocal()
        } catch (e: Exception) {
            l.close()
            prefs.linkStatus = prefs.str(R.string.remote_no_link, e.message)
            throw ApiException(prefs.str(R.string.remote_unreachable_failed, e.message))
        }
        prefs.linkStatus = prefs.str(R.string.remote_link, l.pathNote)
        link = l
        linkPrefs = prefs
        return l
    }

    private fun lines(s: String) = s.split('\n', ',').map { it.trim() }.filter { it.isNotEmpty() }

    private fun configTtl(prefs: Prefs): Long =
        if (lines(prefs.remoteGateways).isEmpty() && !prefs.remoteDht) CONFIG_TTL_NO_ROUTE_MS else CONFIG_TTL_MS

    private fun reachable(url: String): Boolean = if (url.isEmpty()) false else try {
        val u = URI(url)
        val port = if (u.port > 0) u.port else if (u.scheme == "https") 443 else 80
        Socket().use { it.connect(InetSocketAddress(u.host, port), 2500) }
        true
    } catch (e: Exception) { false }

    /** @brief The server's gateway / STUN list, read while it is directly reachable. */
    private fun fetchConfig(prefs: Prefs, url: String) {
        prefs.remoteConfigAt = System.currentTimeMillis()          // once per period, answered or not
        try {
            http.newCall(Request.Builder().url("$url/api/remote_access/pub/client").build()).execute().use { r ->
                if (!r.isSuccessful) return
                val j = JSONObject(r.body?.string() ?: return)
                val gw = j.optJSONArray("gateways"); val st = j.optJSONArray("stun")
                if (gw != null) prefs.remoteGateways = (0 until gw.length()).joinToString("\n") { gw.getString(it) }
                if (st != null && st.length() > 0) prefs.remoteStun = (0 until st.length()).joinToString("\n") { st.getString(it) }
                if (j.has("dht")) prefs.remoteDht = j.optBoolean("dht", false)
                prefs.remoteServerOn = j.optBoolean("enabled", false)
                prefs.remoteConfigAt = System.currentTimeMillis()
            }
        } catch (e: Exception) { }
    }
}