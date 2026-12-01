package app.cim.family

import org.json.JSONObject
import java.io.File
import java.security.MessageDigest

/**
 * @brief The last answer of every library list the app read (ApiV2.getJson), kept in
 * the app's private files dir, so a screen shows what it showed last time while the
 * server is still being reached (or can't be), instead of a spinner.
 *
 * A screen's loader runs its load once inside [cacheOnly] (getJson answers from here or
 * throws [Miss]), shows that, then runs it again against the server.
 */
object JsonCache {
    /** Set while a load runs from the cache only (the loader's first, instant pass). */
    val cacheOnly = ThreadLocal<Boolean>()
    class Miss : Exception("not cached")

    private const val DIR = "json_cache"
    private const val MAX_FILES = 400

    private fun file(dir: File, key: String): File {
        val h = MessageDigest.getInstance("SHA-1").digest(key.toByteArray()).joinToString("") { "%02x".format(it) }
        return File(File(dir, DIR), "$h.json")
    }

    fun read(dir: File, key: String): JSONObject? = try {
        file(dir, key).takeIf { it.exists() }?.let { JSONObject(it.readText()) }
    } catch (e: Exception) { null }

    fun write(dir: File, key: String, j: JSONObject) {
        try {
            val f = file(dir, key)
            f.parentFile?.mkdirs()
            val tmp = File(f.path + ".tmp")
            tmp.writeText(j.toString())
            tmp.renameTo(f)
            prune(f.parentFile ?: return)
        } catch (e: Exception) { }
    }

    /** @brief Keep the newest MAX_FILES answers. */
    private fun prune(d: File) {
        val all = d.listFiles { f -> f.name.endsWith(".json") } ?: return
        if (all.size <= MAX_FILES) return
        all.sortedBy { it.lastModified() }.take(all.size - MAX_FILES).forEach { it.delete() }
    }

    fun clear(dir: File) { File(dir, DIR).deleteRecursively() }

    /** @brief Run block answering every getJson from the cache (a miss throws). */
    fun <T> fromCache(block: () -> T): T {
        cacheOnly.set(true)
        try { return block() } finally { cacheOnly.remove() }
    }
}
