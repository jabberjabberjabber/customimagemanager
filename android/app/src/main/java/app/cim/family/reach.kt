package app.cim.family

import java.net.URI
import java.security.MessageDigest

/**
 * @brief How the app reaches its server, as plain Kotlin (no Android: unit-tested on the JVM).
 *
 * Three ways, each switched on or off in Settings -> Connection, tried in this order:
 *   local     the server's address on the home network (http://192.168.1.20:8000); when it
 *             stops answering (the router gave the server a new address) the app looks for
 *             it on the network it is on ([subnetHosts], LanScan)
 *   url       an address that works from anywhere (http://photos.example.com, a domain you
 *             registered and forward to the server)
 *   indirect  the remote link: the server found through its gateways and the DHT (link.kt)
 */
object Reach {
    const val LOCAL = "local"
    const val URL = "url"
    const val INDIRECT = "indirect"

    /** @brief The ways to try, in order, for what is switched on. */
    fun order(local: Boolean, url: Boolean, indirect: Boolean): List<String> =
        listOfNotNull(LOCAL.takeIf { local }, URL.takeIf { url }, INDIRECT.takeIf { indirect })

    /** @brief A host only a home network knows: a private / link-local / loopback address,
     *  a .local / .lan / .home.arpa name, or a name without a dot (a computer's name). */
    fun isLocalHost(host0: String): Boolean {
        val host = host0.trim().trim('[', ']').lowercase().trimEnd('.')
        if (host.isEmpty()) return false
        if (host == "localhost" || host.endsWith(".local") || host.endsWith(".lan") ||
            host.endsWith(".home.arpa") || host.endsWith(".internal")) return true
        if (':' in host) {        // IPv6
            return host == "::1" || host.startsWith("fe80:") || host.startsWith("fc") || host.startsWith("fd")
        }
        val p = host.split('.')
        if (p.size == 4 && p.all { it.toIntOrNull() in 0..255 }) {
            val a = p[0].toInt(); val b = p[1].toInt()
            return a == 10 || a == 127 || (a == 172 && b in 16..31) || (a == 192 && b == 168) || (a == 169 && b == 254)
        }
        return '.' !in host
    }

    fun hostOf(url: String): String = try { URI(url.trim()).host ?: "" } catch (e: Exception) { "" }

    /** @brief Which slot an address from a pairing code belongs in: LOCAL or URL. */
    fun classify(url: String): String = if (isLocalHost(hostOf(url))) LOCAL else URL

    /** @brief `url` with its host swapped (scheme, port and path kept). */
    fun withHost(url: String, host: String): String {
        val u = URI(url.trim())
        val h = if (':' in host && !host.startsWith("[")) "[$host]" else host
        return u.scheme + "://" + h + (if (u.port > 0) ":" + u.port else "") + (u.rawPath ?: "").trimEnd('/')
    }

    /** @brief Port of a URL (80 / 443 by scheme when it has none). */
    fun portOf(url: String): Int = try {
        val u = URI(url.trim()); if (u.port > 0) u.port else if (u.scheme == "https") 443 else 80
    } catch (e: Exception) { 0 }

    /**
     * @brief The addresses to look at for a server that moved on this network: the
     * others in this phone's /24 (a bigger network is searched in its /24 only), the
     * ones nearest the server's last address first (routers hand out nearby addresses).
     * @param myIp      this phone's IPv4 on the network
     * @param lastHost  the server's last known IPv4 here ("" when none)
     */
    fun subnetHosts(myIp: String, lastHost: String = ""): List<String> {
        val p = myIp.split('.').mapNotNull { it.toIntOrNull() }
        if (p.size != 4 || !isLocalHost(myIp) || p[0] == 127) return emptyList()
        val prefix = "${p[0]}.${p[1]}.${p[2]}."
        val last = lastHost.takeIf { it.startsWith(prefix) }?.substringAfterLast('.')?.toIntOrNull()
        val all = (1..254).filter { it != p[3] }
        val sorted = if (last == null) all else all.sortedBy { kotlin.math.abs(it - last) }
        return sorted.map { prefix + it }
    }
}

/**
 * @brief The pairing link in the server's QR code.
 *   cimfamily://pair?s=<session>&u=<address>&u=<address>   quick pairing (a few dozen
 *       characters: a sparse QR any camera reads); the app asks the server at one of
 *       the addresses, both sides show the same words, you confirm they match
 *   cimfamily://pair?code=fs1....                             the whole pairing code (older servers)
 */
data class PairLink(val session: String, val urls: List<String>, val code: String) {
    val quick: Boolean get() = session.isNotEmpty()

    companion object {
        private val SESSION = Regex("^[a-z2-7]{16,64}$")

        /** @brief A scanned / pasted text -> the link, or null when it is neither form. */
        fun parse(text: String): PairLink? {
            val t = text.trim()
            if (t.startsWith("fs1.")) return PairLink("", emptyList(), t)
            val q = t.substringAfter("cimfamily://pair?", "").ifEmpty { return null }
            val params = q.split('&').mapNotNull {
                val k = it.substringBefore('=', ""); if (k.isEmpty()) null else k to decode(it.substringAfter('='))
            }
            params.firstOrNull { it.first == "code" }?.let { return PairLink("", emptyList(), it.second.trim()) }
            val s = params.firstOrNull { it.first == "s" }?.second?.lowercase() ?: return null
            if (!SESSION.matches(s)) return null
            val urls = params.filter { it.first == "u" }.map { it.second.trim().trimEnd('/') }
                .filter { it.startsWith("http://") || it.startsWith("https://") }.distinct()
            return if (urls.isEmpty()) null else PairLink(s, urls, "")
        }

        private fun decode(s: String): String = try { java.net.URLDecoder.decode(s, "UTF-8") } catch (e: Exception) { s }
    }
}

/**
 * @brief The words both screens show while pairing: four of [WORDS], from SHA-256 of the
 * session and both public keys. Someone in the middle swaps a key, so the words differ.
 * modules/family_share/pairing.py computes the same (tests pin a shared vector).
 */
object Sas {
    /** 64 short words, each with a picture (a word = 6 bits; four words = 24 bits). */
    val WORDS = listOf(
        "apple" to "🍎", "anchor" to "⚓", "bear" to "🐻", "bell" to "🔔", "bike" to "🚲", "bird" to "🐦",
        "boat" to "⛵", "book" to "📖", "bread" to "🍞", "bus" to "🚌", "cake" to "🎂", "camera" to "📷",
        "car" to "🚗", "carrot" to "🥕", "cat" to "🐱", "cheese" to "🧀", "cherry" to "🍒", "clock" to "⏰",
        "cloud" to "☁", "corn" to "🌽", "cow" to "🐮", "crab" to "🦀", "crown" to "👑", "dog" to "🐶",
        "drum" to "🥁", "duck" to "🦆", "egg" to "🥚", "fire" to "🔥", "fish" to "🐟", "flower" to "🌸",
        "fox" to "🦊", "frog" to "🐸", "gift" to "🎁", "grapes" to "🍇", "guitar" to "🎸", "hammer" to "🔨",
        "hat" to "🎩", "heart" to "❤", "horse" to "🐴", "house" to "🏠", "key" to "🔑", "kite" to "🪁",
        "lemon" to "🍋", "lion" to "🦁", "lock" to "🔒", "moon" to "🌙", "mouse" to "🐭", "mushroom" to "🍄",
        "owl" to "🦉", "panda" to "🐼", "pear" to "🍐", "pencil" to "✏", "pig" to "🐷", "pizza" to "🍕",
        "rabbit" to "🐰", "rocket" to "🚀", "shoe" to "👟", "snail" to "🐌", "star" to "⭐", "sun" to "☀",
        "tiger" to "🐯", "train" to "🚆", "tree" to "🌳", "whale" to "🐳")

    /** @brief The four (word, picture) pairs for a pairing session. */
    fun words(session: String, serverPub: ByteArray, devicePub: ByteArray): List<Pair<String, String>> {
        val md = MessageDigest.getInstance("SHA-256")
        md.update("cimfamily/pair/v1\n".toByteArray()); md.update(session.toByteArray()); md.update(serverPub); md.update(devicePub)
        val h = md.digest()
        val bits = ((h[0].toInt() and 0xff) shl 16) or ((h[1].toInt() and 0xff) shl 8) or (h[2].toInt() and 0xff)
        return (0 until 4).map { WORDS[(bits shr (18 - 6 * it)) and 63] }
    }
}
