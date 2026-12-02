package app.cim.family

import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONObject
import java.net.ConnectException
import java.net.Inet4Address
import java.net.InetSocketAddress
import java.net.NetworkInterface
import java.net.Socket
import java.net.SocketTimeoutException
import java.net.URI
import java.net.UnknownHostException
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

/**
 * @brief Picks how the app reaches its server, for every request (Api asks base()):
 * the ways switched on in Settings -> Connection, in this order (reach.kt):
 *   local     the home-network address; when it stops answering, the server is looked
 *             for on the network the phone is on (its new DHCP address: [LanScan])
 *   url       the address that works from anywhere (your domain)
 *   indirect  the cimlink link (link.kt) found through the gateways and the DHT
 * The rest of the app never knows which one it got. When none works the error says
 * what each one ran into ("can't find photos.example.com", "no answer", ...).
 */
object Remote {
    /** Gateways a fresh install tries before it has heard the server's own list
     *  (host:port of machines running modules/remote_access/gateway.py). */
    val DEFAULT_GATEWAYS: List<String> = emptyList()
    val DEFAULT_STUN = listOf("stun.l.google.com:19302", "stun.cloudflare.com:3478")
    /** How long a verdict on an address (answers / doesn't) is trusted. */
    private const val VERDICT_TTL_MS = 60_000L
    /** The network is searched for a moved server at most this often. */
    private const val SCAN_EVERY_MS = 2 * 60_000L
    private const val CONFIG_TTL_MS = 6 * 3600_000L
    /** How often to re-read the server's config while the phone has no way out (no gateway,
     *  DHT off): turning the DHT on at the server should reach the phone before it leaves. */
    private const val CONFIG_TTL_NO_ROUTE_MS = 10 * 60_000L
    private const val LINK_IDLE_MS = 3 * 60_000L

    private var link: Link? = null
    /** The prefs the current link was made with (to save its DHT state when it closes). */
    private var linkPrefs: Prefs? = null
    /** url -> (when, null = it answers / why it doesn't) */
    private val verdicts = HashMap<String, Pair<Long, String?>>()
    private var lastScan = 0L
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

    /** @brief The base URL for the next request (blocking: may search the network or set up
     *  the link first). @throws ApiException saying why each way that is on failed. */
    @Synchronized fun base(prefs: Prefs): String {
        val now = System.currentTimeMillis()
        val why = ArrayList<String>()
        for (way in Reach.order(prefs.localOn, prefs.urlOn, prefs.indirectOn)) {
            when (way) {
                Reach.LOCAL -> localBase(prefs, now, why)?.let { u ->
                    prefs.linkStatus = prefs.str(R.string.conn_using_local, u)
                    if (now - prefs.remoteConfigAt > configTtl(prefs)) fetchConfig(prefs, u)
                    return u
                }
                Reach.URL -> {
                    val u = prefs.remoteUrl.trimEnd('/')
                    if (u.isEmpty()) { why += prefs.str(R.string.conn_url_none); continue }
                    val bad = verdict(u, now)
                    if (bad == null) {
                        prefs.linkStatus = prefs.str(R.string.conn_using_url, u)
                        if (now - prefs.remoteConfigAt > configTtl(prefs)) fetchConfig(prefs, u)
                        return u
                    }
                    why += prefs.str(R.string.conn_url_failed, u, bad)
                }
                Reach.INDIRECT -> try {
                    return "http://127.0.0.1:" + ensureLink(prefs).localPort
                } catch (e: ApiException) { why += prefs.str(R.string.conn_indirect_failed, e.message) }
            }
        }
        if (why.isEmpty()) throw ApiException(prefs.str(R.string.conn_none_on))
        prefs.linkStatus = why.joinToString("\n")
        throw ApiException(prefs.str(R.string.conn_all_failed, why.joinToString("; ")))
    }

    /** @brief The home address when it answers; else, on a home network, the server's new
     *  address found by asking the neighbours (at most every [SCAN_EVERY_MS]). */
    private fun localBase(prefs: Prefs, now: Long, why: MutableList<String>): String? {
        val u = prefs.localUrl.trimEnd('/')
        if (u.isNotEmpty()) {
            val bad = verdict(u, now)
            if (bad == null) return u
            why += prefs.str(R.string.conn_local_failed, u, bad)
        }
        val me = LanScan.myIpv4() ?: run { why += prefs.str(R.string.conn_local_off_network); return null }
        if (now - lastScan < SCAN_EVERY_MS) return null
        lastScan = now
        val found = LanScan.find(prefs, me, if (u.isEmpty()) 8000 else Reach.portOf(u), Reach.hostOf(u))
        if (found == null) { why += prefs.str(R.string.conn_local_not_found); return null }
        prefs.localUrl = found
        verdicts[found] = now to null
        return found
    }

    /** @brief Forget every verdict (the network changed, a request failed). */
    @Synchronized fun recheck() { verdicts.clear(); lastScan = 0L }

    /** @brief null when something answers at `url` (a TCP connect), else why not, in words. */
    private fun verdict(url: String, now: Long): String? {
        verdicts[url]?.let { (at, v) -> if (now - at < VERDICT_TTL_MS) return v }
        val v = probe(url)
        verdicts[url] = now to v
        return v
    }

    fun probe(url: String): String? = try {
        val u = URI(url)
        Socket().use { it.connect(InetSocketAddress(u.host, Reach.portOf(url)), 2500) }
        null
    } catch (e: UnknownHostException) { "can't find ${Reach.hostOf(url)} (DNS)" }
    catch (e: SocketTimeoutException) { "no answer" }
    catch (e: ConnectException) { "refused" }
    catch (e: Exception) { e.message ?: e.javaClass.simpleName }

    /** @brief Settings -> "Test": every way that is on, one line each (ok / why not). */
    fun testAll(ctx: android.content.Context, prefs: Prefs): Pair<String, Boolean> {
        recheck()
        val lines = ArrayList<String>()
        var anyOk = false
        if (prefs.localOn) {
            val why = ArrayList<String>()
            val u = synchronized(this) { localBase(prefs, System.currentTimeMillis(), why) }
            if (u != null) {
                val name = runCatching { Api(prefs, u).ping().optString("name") }
                lines += if (name.isSuccess) ctx.getString(R.string.conn_test_ok, ctx.getString(R.string.conn_local), u + " (" + name.getOrNull() + ")")
                         else ctx.getString(R.string.conn_test_bad, ctx.getString(R.string.conn_local), name.exceptionOrNull()?.message)
                anyOk = anyOk || name.isSuccess
            } else lines += ctx.getString(R.string.conn_test_bad, ctx.getString(R.string.conn_local), why.joinToString("; "))
        }
        if (prefs.urlOn) {
            val u = prefs.remoteUrl.trimEnd('/')
            val bad = if (u.isEmpty()) ctx.getString(R.string.conn_url_none) else probe(u)
            if (bad == null) {
                val name = runCatching { Api(prefs, u).ping().optString("name") }
                lines += if (name.isSuccess) ctx.getString(R.string.conn_test_ok, ctx.getString(R.string.conn_url), u)
                         else ctx.getString(R.string.conn_test_bad, ctx.getString(R.string.conn_url), name.exceptionOrNull()?.message)
                anyOk = anyOk || name.isSuccess
            } else lines += ctx.getString(R.string.conn_test_bad, ctx.getString(R.string.conn_url), bad)
        }
        if (prefs.indirectOn) {
            val r = runCatching { test(ctx, prefs) }
            lines += if (r.isSuccess) ctx.getString(R.string.conn_test_ok, ctx.getString(R.string.conn_indirect), r.getOrNull()!!.first)
                     else ctx.getString(R.string.conn_test_bad, ctx.getString(R.string.conn_indirect), r.exceptionOrNull()?.message)
            anyOk = anyOk || r.isSuccess
        }
        if (lines.isEmpty()) return ctx.getString(R.string.conn_none_on) to true
        return lines.joinToString("\n") to !anyOk
    }

    /** @brief The remote link, even at home: build it and ping through it. */
    fun test(ctx: android.content.Context, prefs: Prefs): Pair<String, Boolean> {
        // re-read the server's gateways / DHT setting first (when an address answers)
        listOf(prefs.localUrl, prefs.remoteUrl).map { it.trimEnd('/') }.firstOrNull { it.isNotEmpty() && probe(it) == null }
            ?.let { fetchConfig(prefs, it) }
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

    /** @brief The server's gateways and the ones added on this phone. */
    fun gateways(prefs: Prefs): List<String> = (lines(prefs.remoteGateways) + lines(prefs.myGateways)).distinct()

    private fun ensureLink(prefs: Prefs): Link {
        link?.let { if (it.alive) return it; keepState(prefs, it); it.close() }
        link = null
        val gw = gateways(prefs)
        if (gw.isEmpty() && !prefs.remoteDht) {
            prefs.linkStatus = prefs.str(R.string.remote_no_link, prefs.str(R.string.remote_no_gateway))
            throw ApiException(prefs.str(R.string.remote_unreachable_no_gateway))
        }
        val cfg = LinkConfig(prefs.privateKey, prefs.serverPub ?: throw ApiException(prefs.str(R.string.error_not_paired)),
            gateways = gw, stun = lines(prefs.remoteStun), dht = prefs.remoteDht,
            dhtState = prefs.dhtState, lastServer = lastServer(prefs))
        val l = Link(cfg)
        try {
            // DHT only (no gateway): a knock plus a lookup take ~40 s on a cold table; allow two rounds
            try { l.connect(if (gw.isEmpty()) 90_000 else 45_000) }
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
        if (gateways(prefs).isEmpty() && !prefs.remoteDht) CONFIG_TTL_NO_ROUTE_MS else CONFIG_TTL_MS

    /** @brief The server's gateway / STUN list, read while an address answers. The
     *  gateways added on this phone (myGateways) are kept apart and never overwritten. */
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

/**
 * @brief Finds the paired server on the home network when its address changed (the
 * router handed it a new one): every other address of this phone's /24 that has the
 * server's port open is asked inbound/ping with this phone's credentials, and only the
 * paired server (same id) answers yes. Plain java.net: no Android permission needed.
 */
object LanScan {
    private val http = OkHttpClient.Builder().connectTimeout(1, TimeUnit.SECONDS).readTimeout(3, TimeUnit.SECONDS).build()

    /** @brief This phone's IPv4 on a home network (Wi-Fi / Ethernet), or null (mobile data). */
    fun myIpv4(): String? = try {
        NetworkInterface.getNetworkInterfaces().toList()
            .filter { it.isUp && !it.isLoopback && !it.isVirtual }
            .sortedBy { if (it.name.startsWith("wlan") || it.name.startsWith("eth")) 0 else 1 }
            .flatMap { it.inetAddresses.toList() }
            .filterIsInstance<Inet4Address>()
            .map { it.hostAddress ?: "" }
            .firstOrNull { Reach.isLocalHost(it) && !it.startsWith("127.") && !it.startsWith("169.254.") }
    } catch (e: Exception) { null }

    /** @brief "http://<ip>:<port>" of the paired server on this network, or null. */
    fun find(prefs: Prefs, myIp: String, port: Int, lastHost: String = ""): String? {
        val hosts = Reach.subnetHosts(myIp, lastHost)
        if (hosts.isEmpty()) return null
        val pool = Executors.newFixedThreadPool(48)
        try {
            val open = hosts.map { h -> pool.submit<String?> {
                try { Socket().use { it.connect(InetSocketAddress(h, port), 350) }; h } catch (e: Exception) { null }
            } }.mapNotNull { runCatching { it.get(5, TimeUnit.SECONDS) }.getOrNull() }
            for (h in open) {
                val url = "http://$h:$port"
                if (isOurServer(prefs, url)) return url
            }
        } finally { pool.shutdownNow() }
        return null
    }

    private fun isOurServer(prefs: Prefs, url: String): Boolean = try {
        http.newCall(Request.Builder().url("$url/api/family_share/inbound/ping")
            .header("X-Family-Peer", prefs.deviceName).header("X-Family-Key", prefs.serverKey).build()).execute().use { r ->
            if (!r.isSuccessful) return false
            val j = JSONObject(r.body?.string() ?: return false)
            j.optBoolean("ok") && (prefs.serverId.isEmpty() || j.optString("id") == prefs.serverId)
        }
    } catch (e: Exception) { false }
}
