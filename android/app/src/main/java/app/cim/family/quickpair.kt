package app.cim.family

import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import java.util.concurrent.TimeUnit

/** @brief The server ended the pairing (it expired, another phone took it, the words
 *  didn't match): trying again needs a new QR code. */
class PairRefused(msg: String) : ApiException(msg)

/**
 * @brief Quick pairing (modules/family_share/pairing.py), the phone's side:
 *   claim()   sends this phone's half (public key, name, id, secret) to the first of the
 *             QR's addresses that answers and returns the words to show ([Sas])
 *   finish()  passes on the person's verdict and waits for the server's; once both said
 *             the words match, the pairing code arrives sealed to this phone's key and
 *             is applied (the server has this phone's key pinned by then)
 */
class QuickPair(private val prefs: Prefs, val link: PairLink) {
    class Claimed(val url: String, val serverName: String, val serverPub: ByteArray, val words: List<Pair<String, String>>)

    private val http = OkHttpClient.Builder().connectTimeout(5, TimeUnit.SECONDS).readTimeout(20, TimeUnit.SECONDS).build()
    private var claimed: Claimed? = null

    private fun post(url: String, body: JSONObject) = http.newCall(Request.Builder().url(url)
        .post(body.toString().toRequestBody(JSON)).build()).execute()

    private fun refused(j: JSONObject, code: Int): PairRefused = PairRefused(when (j.optString("error_code")) {
        "expired" -> prefs.str(R.string.pair_expired)
        "taken" -> prefs.str(R.string.pair_taken)
        else -> j.optString("error").ifEmpty { prefs.str(R.string.error_server_answered, code, "") }
    })

    /** @brief Blocking. @throws PairRefused (the server said no) or ApiException (no address answered). */
    fun claim(): Claimed {
        var last = ""
        for (u in link.urls) {
            val body = JSONObject().put("s", link.session).put("pub", Crypto.b64e(prefs.publicKey))
                .put("name", prefs.deviceName).put("id", prefs.deviceId).put("key", prefs.keyIn)
            try {
                post("$u/api/family_share/inbound/pair_claim", body).use { r ->
                    val j = try { JSONObject(r.body?.string() ?: "") } catch (e: Exception) { JSONObject() }
                    if (r.code == 409 || r.code == 410) throw refused(j, r.code)
                    if (!r.isSuccessful || !j.optBoolean("ok")) { last = "$u: " + j.optString("error").ifEmpty { "HTTP ${r.code}" }; return@use }
                    val pub = Crypto.b64d(j.getString("pub"))
                    return Claimed(u, j.optString("name"), pub, Sas.words(link.session, pub, prefs.publicKey)).also { claimed = it }
                }
            } catch (e: PairRefused) { throw e } catch (e: Exception) { last = "$u: " + (e.message ?: e.javaClass.simpleName) }
        }
        throw ApiException(prefs.str(R.string.pair_unreachable, last))
    }

    /**
     * @brief Blocking: say whether the words match, then (on a match) wait up to [waitMs]
     * for the server's side. @return true once paired; false when [match] is false.
     * @param waiting called while the server side has not confirmed yet
     */
    fun finish(match: Boolean, waitMs: Long = 180_000, waiting: () -> Unit = {}): Boolean {
        val c = claimed ?: throw IllegalStateException("claim() first")
        val until = System.currentTimeMillis() + waitMs
        var verdictSent = false
        while (true) {
            val body = JSONObject().put("s", link.session).put("pub", Crypto.b64e(prefs.publicKey))
            if (!verdictSent) body.put("ok", match)
            post("${c.url}/api/family_share/inbound/pair_result", body).use { r ->
                verdictSent = true
                val env = r.header("X-Family-Env")
                if (r.isSuccessful && env != null) {
                    // sealed by the key the words were made from: it is the server we checked
                    val pt = Crypto.Opener(prefs.privateKey, c.serverPub, JSONObject(env)).openBytes(r.body?.bytes() ?: ByteArray(0))
                    apply(JSONObject(String(pt, Charsets.UTF_8)).getString("code"), c)
                    return true
                }
                val j = try { JSONObject(r.body?.string() ?: "") } catch (e: Exception) { JSONObject() }
                if (r.code == 410 || r.code == 409) throw refused(j, r.code)
                if (!r.isSuccessful) throw ApiException(prefs.str(R.string.error_server_answered, r.code, j.optString("error")))
                if (!match) return false
                if (j.optString("state") == "rejected") throw PairRefused(prefs.str(R.string.pair_rejected))
            }
            if (System.currentTimeMillis() > until) throw PairRefused(prefs.str(R.string.pair_expired))
            waiting()
            Thread.sleep(1500)
        }
    }

    private fun apply(code: String, c: Claimed) {
        if (!Crypto.parsePairingCode(code).pub.contentEquals(c.serverPub))
            throw PairRefused(prefs.str(R.string.pair_rejected))
        prefs.applyPairing(code)
        // the addresses from the QR: the home one and the public one, each in its slot
        for (u in link.urls) prefs.adoptAddress(u)
        prefs.remotePaired = prefs.remotePaired || link.urls.isEmpty()
        Remote.recheck()
    }

    companion object {
        private val JSON = "application/json".toMediaType()
    }
}
