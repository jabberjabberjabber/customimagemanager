@file:OptIn(ExperimentalMaterial3Api::class)

package app.cim.family.ui

import android.app.Activity
import android.content.Intent
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.IntentSenderRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.clickable
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Slider
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import app.cim.family.AccountException
import app.cim.family.Api
import app.cim.family.CapsStore
import app.cim.family.Crypto
import app.cim.family.Db
import app.cim.family.EmbedWorker
import app.cim.family.LocalIndex
import app.cim.family.OnDevice
import app.cim.family.Images
import app.cim.family.Prefs
import app.cim.family.R
import app.cim.family.Remote
import app.cim.family.UploadWorker
import app.cim.family.media.Downloads
import app.cim.family.media.MediaCache
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

// -- settings: a list of sections, each its own page ------------------------
// The page is a plain string (rememberSaveable): "" = the list, else a section id;
// back goes to the list (or from a sub-page to its section).

/** @brief One row of the settings list: title, a one-line summary, opens its page. */
@Composable
private fun SectionRow(title: String, summary: String, summaryColor: Color = Color.Gray, onClick: () -> Unit) {
    Row(Modifier.fillMaxWidth().clickable(onClick = onClick).padding(16.dp, 12.dp), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text(title, fontSize = 16.sp, fontWeight = FontWeight.SemiBold)
            if (summary.isNotEmpty()) Text(summary, color = summaryColor, fontSize = 12.sp, maxLines = 2)
        }
        Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, null, tint = Color.Gray)
    }
    HorizontalDivider(color = Color(0xFF26262E))
}

/** @brief A section page: back arrow + title, then its content (scrolling unless `scroll` is off). */
@Composable
private fun SettingsPage(title: String, onBack: () -> Unit, scroll: Boolean = true, content: @Composable () -> Unit) {
    BackHandler { onBack() }
    Column(Modifier.fillMaxSize()) {
        Row(Modifier.fillMaxWidth().padding(4.dp), verticalAlignment = Alignment.CenterVertically) {
            IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, stringResource(R.string.common_back)) }
            Text(title, fontSize = 20.sp, fontWeight = FontWeight.Bold)
        }
        val m = if (scroll) Modifier.fillMaxSize().verticalScroll(rememberScrollState()) else Modifier.fillMaxSize()
        Column(m.padding(16.dp, 0.dp, 16.dp, 16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) { content() }
    }
}

@Composable
fun SettingsScreen(prefs: Prefs, db: Db, onUnpair: () -> Unit) {
    val ctx = LocalContext.current
    var page by rememberSaveable { mutableStateOf("") }
    val caps by CapsStore.flow.collectAsState()
    val v2 = caps?.v2 == true
    val back: () -> Unit = { page = when (page) { "failing", "folders" -> "backup"; "repair" -> "server"; else -> "" } }
    when (page) {
        "server" -> SettingsPage(stringResource(R.string.settings_server), back) { ServerSettings(prefs, onUnpair) { page = "repair" } }
        "repair" -> SettingsPage(stringResource(R.string.pair_again), back) { PairAgain(prefs) { page = "server" } }
        "backup" -> SettingsPage(stringResource(R.string.settings_backup), back) { BackupSettings(prefs, db) { page = it } }
        "folders" -> SettingsPage(stringResource(R.string.folders_title), back, scroll = false) { FoldersScreen(prefs, db) }
        "failing" -> SettingsPage(stringResource(R.string.settings_failing), back, scroll = false) { FailingItems(db) }
        "remote" -> SettingsPage(stringResource(R.string.conn_title), back) { ConnectionSettings(prefs) }
        "media" -> SettingsPage(stringResource(R.string.media_title), back) { MediaSettings(prefs) }
        "storage" -> SettingsPage(stringResource(R.string.settings_storage), back) { StorageSettings(prefs, v2) }
        "search" -> SettingsPage(stringResource(R.string.ondevice_title), back) { OnDeviceSearchSettings(prefs) }
        else -> {
            val counts = remember { db.counts() }
            val fails = counts.second
            Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())) {
                Text(stringResource(R.string.tab_settings), Modifier.padding(16.dp, 16.dp, 16.dp, 8.dp), fontSize = 22.sp, fontWeight = FontWeight.Bold)
                SectionRow(stringResource(R.string.settings_server), prefs.serverName.ifEmpty { prefs.serverUrl }) { page = "server" }
                SectionRow(stringResource(R.string.settings_backup),
                    if (prefs.paused) stringResource(R.string.settings_backup_paused)
                    else stringResource(R.string.settings_backup_summary, counts.first, fails),
                    if (fails > 0) Warn else Color.Gray) { page = "backup" }
                SectionRow(stringResource(R.string.conn_title), connSummary(prefs)) { page = "remote" }
                if (v2) SectionRow(stringResource(R.string.media_title), stringResource(R.string.settings_media_summary)) { page = "media" }
                SectionRow(stringResource(R.string.settings_storage), stringResource(R.string.settings_storage_summary)) { page = "storage" }
                SectionRow(stringResource(R.string.ondevice_title),
                    stringResource(if (prefs.onDeviceSearch) R.string.settings_search_on else R.string.settings_search_off)) { page = "search" }
            }
        }
    }
}

/** @brief Server, account, what it offers, keys; test, unpair; this phone's code. */
@Composable
private fun ServerSettings(prefs: Prefs, onUnpair: () -> Unit, onRepair: () -> Unit) {
    val ctx = LocalContext.current
    var pingMsg by remember { mutableStateOf("") }
    var pingBad by remember { mutableStateOf(false) }
    var account by remember { mutableStateOf(prefs.accountLabel()) }
    val caps by CapsStore.flow.collectAsState()
    val capsError by CapsStore.error.collectAsState()
    val scope = rememberCoroutineScope()
    LaunchedEffect(Unit) {
        val err = withContext(Dispatchers.IO) { runCatching { Api(prefs).ping() }.exceptionOrNull() }
        account = prefs.accountLabel()
        if (err is AccountException) { pingMsg = ctx.getString(R.string.common_failed, err.message); pingBad = true }
    }
    Text(stringResource(R.string.settings_server_line, prefs.serverName, prefs.serverUrl, prefs.deviceName), color = Color.LightGray)
    if (account.isNotEmpty()) Text(account, color = Color.LightGray)
    val c = caps
    if (c != null) {
        val mods = c.modules.filterValues { it }.keys.sorted().joinToString(", ")
        val known = CapsStore.known(ctx)
        Text(when {
                c.v2 -> stringResource(R.string.settings_caps, c.api, mods)
                known -> stringResource(R.string.settings_caps_old)
                capsError.isNotEmpty() -> stringResource(R.string.settings_caps_unknown_reason, capsError)
                else -> stringResource(R.string.settings_caps_unknown)
            }, color = if (c.v2 || known) Color.Gray else MaterialTheme.colorScheme.error, fontSize = 12.sp)
    }
    Text(stringResource(R.string.settings_keys, Crypto.fingerprint(prefs.serverPub ?: ByteArray(32)), Crypto.fingerprint(prefs.publicKey)), fontFamily = FontFamily.Monospace, fontSize = 11.sp, color = Color.Gray)
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        OutlinedButton(onClick = { scope.launch { val (msg, bad) = withContext(Dispatchers.IO) { runCatching {
            val j = Api(prefs).ping()
            runCatching { CapsStore.refresh(ctx) }
            val pub = j.optString("pub_key")
            if (pub.isNotEmpty() && !Crypto.b64d(pub).contentEquals(prefs.serverPub ?: ByteArray(0)))
                ctx.getString(R.string.settings_key_mismatch, j.optString("fingerprint")) to true
            else ctx.getString(R.string.settings_reached, j.optString("name")) to false
        }.getOrElse { ctx.getString(R.string.common_failed, it.message) to true } }
            pingMsg = msg; pingBad = bad; account = prefs.accountLabel() } }) { Text(stringResource(R.string.settings_test_connection)) }
        OutlinedButton(onClick = onRepair) { Text(stringResource(R.string.pair_again)) }
        OutlinedButton(onClick = onUnpair, colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.error)) { Text(stringResource(R.string.settings_unpair)) }
    }
    if (pingMsg.isNotEmpty()) Text(pingMsg, color = if (pingBad) MaterialTheme.colorScheme.error else Ok, fontSize = 13.sp)
    HorizontalDivider()
    Text(stringResource(R.string.settings_pairing_code), fontSize = 16.sp, fontWeight = FontWeight.Bold)
    Text(stringResource(R.string.settings_pairing_help), color = Color.Gray, fontSize = 12.sp)
    SelectionContainer { Text(prefs.myPairingCode(), fontFamily = FontFamily.Monospace, fontSize = 9.sp) }
    OutlinedButton(onClick = { ctx.startActivity(Intent.createChooser(Intent(Intent.ACTION_SEND).setType("text/plain")
        .putExtra(Intent.EXTRA_TEXT, prefs.myPairingCode()), ctx.getString(R.string.settings_send_code))) }) { Text(stringResource(R.string.settings_share_code)) }
}

/** @brief Backup: status, the folders (own page), when it runs, free up space, and the
 *  failing items as one line that opens their own page. */
@Composable
private fun BackupSettings(prefs: Prefs, db: Db, open: (String) -> Unit) {
    val ctx = LocalContext.current
    var wifi by remember { mutableStateOf(prefs.wifiOnly) }
    var charging by remember { mutableStateOf(prefs.chargingOnly) }
    var videos by remember { mutableStateOf(prefs.uploadVideos) }
    var paused by remember { mutableStateOf(prefs.paused) }
    var tick by remember { mutableStateOf(0) }
    val counts = remember(tick) { db.counts() }
    val purgeable = remember(tick) { db.purgeCandidates() }
    val policies = remember(tick) { db.policies() }
    var pendingPurge by remember { mutableStateOf<List<Long>>(emptyList()) }
    val purgeLauncher = rememberLauncherForActivityResult(ActivityResultContracts.StartIntentSenderForResult()) { res ->
        if (res.resultCode == Activity.RESULT_OK) { db.markPurged(pendingPurge); tick++ }
        pendingPurge = emptyList()
    }
    val reverify = remember(tick) { db.unverifiedCount() }
    if (reverify > 0) Text(pluralRes(R.plurals.settings_reverify, reverify), color = Warn, fontSize = 12.sp)
    Text(stringResource(R.string.settings_backup_status, counts.first, counts.second,
        if (prefs.lastRun > 0) SimpleDateFormat("d MMM HH:mm", Locale.getDefault()).format(Date(prefs.lastRun)) else stringResource(R.string.settings_never)), color = Color.LightGray, fontSize = 13.sp)
    if (prefs.lastError.isNotEmpty()) Text(prefs.lastError, color = MaterialTheme.colorScheme.error, fontSize = 12.sp)
    Column {
        val on = policies.values.count { it != "off" }
        SectionRow(stringResource(R.string.folders_title), pluralRes(R.plurals.settings_folders_on, on)) { open("folders") }
        if (counts.second > 0)
            SectionRow(stringResource(R.string.settings_failing), pluralRes(R.plurals.settings_failing_n, counts.second), Warn) { open("failing") }
    }
    ToggleRow(stringResource(R.string.settings_wifi_only), wifi) { wifi = it; prefs.wifiOnly = it; UploadWorker.schedule(ctx, prefs) }
    ToggleRow(stringResource(R.string.settings_charging_only), charging) { charging = it; prefs.chargingOnly = it; UploadWorker.schedule(ctx, prefs) }
    ToggleRow(stringResource(R.string.settings_include_videos), videos) { videos = it; prefs.uploadVideos = it }
    ToggleRow(stringResource(R.string.settings_pause_backup), paused) { paused = it; prefs.paused = it }
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Button(onClick = { UploadWorker.runNow(ctx); tick++ }) { Text(stringResource(R.string.settings_back_up_now)) }
        Button(onClick = {
            pendingPurge = purgeable
            val pi = UploadWorker.purgeIntent(ctx, purgeable)
            if (pi != null) purgeLauncher.launch(IntentSenderRequest.Builder(pi.intentSender).build()) else { db.markPurged(purgeable); tick++ }
        }, enabled = purgeable.isNotEmpty()) { Text(stringResource(R.string.settings_free_up, purgeable.size)) }
    }
    Text(stringResource(R.string.settings_free_up_help), color = Color.Gray, fontSize = 12.sp)
}

/** @brief The files that keep failing, grouped by what went wrong (one line per reason,
 *  however many files it hit), and "Retry all". */
@Composable
private fun FailingItems(db: Db) {
    val ctx = LocalContext.current
    var tick by remember { mutableStateOf(0) }
    val fails = remember(tick) { db.failures(5000) }
    val groups = remember(fails) { fails.groupBy { it.third.ifBlank { "?" } }.entries.sortedByDescending { it.value.size } }
    var openGroup by remember { mutableStateOf<String?>(null) }
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(pluralRes(R.plurals.settings_failing_n, fails.size), Modifier.weight(1f), color = Color.LightGray)
        Button(onClick = { db.clearFailures(); UploadWorker.runNow(ctx); tick++ }, enabled = fails.isNotEmpty()) { Text(stringResource(R.string.settings_retry_all)) }
    }
    LazyColumn(Modifier.fillMaxSize()) {
        items(groups, key = { it.key }) { g ->
            Column(Modifier.fillMaxWidth().clickable { openGroup = if (openGroup == g.key) null else g.key }.padding(vertical = 8.dp)) {
                Text(g.key, fontSize = 13.sp, maxLines = if (openGroup == g.key) 10 else 2)
                Text(pluralRes(R.plurals.settings_failing_n, g.value.size), color = Color.Gray, fontSize = 11.sp)
                if (openGroup == g.key) g.value.take(200).forEach { (id, n, _) ->
                    Text(stringResource(R.string.settings_failing_item_short, id, n), fontSize = 11.sp, color = Color.Gray)
                }
            }
            HorizontalDivider(color = Color(0xFF26262E))
        }
    }
}

/** @brief "Home network, your address" - the ways that are on, for the Settings list. */
@Composable
private fun connSummary(prefs: Prefs): String {
    val on = listOfNotNull(stringResource(R.string.conn_local).takeIf { prefs.localOn },
        stringResource(R.string.conn_url).takeIf { prefs.urlOn }, stringResource(R.string.conn_indirect).takeIf { prefs.indirectOn })
    return if (on.isEmpty()) stringResource(R.string.conn_none_on) else on.joinToString(", ")
}

/**
 * @brief Connection: the three ways to reach the server, each on or off and tried in this
 * order (reach.kt, remote.kt): the home network (by address, found again when it moves),
 * an address that works from anywhere (your domain), and indirect (gateways / the DHT).
 */
@Composable
private fun ConnectionSettings(prefs: Prefs) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    var localOn by remember { mutableStateOf(prefs.localOn) }
    var localUrl by remember { mutableStateOf(prefs.localUrl) }
    var urlOn by remember { mutableStateOf(prefs.urlOn) }
    var remoteUrl by remember { mutableStateOf(prefs.remoteUrl) }
    var indirect by remember { mutableStateOf(prefs.indirectOn) }
    var gws by remember { mutableStateOf(prefs.myGateways) }
    var msg by remember { mutableStateOf(prefs.linkStatus) }
    var bad by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    val run: (suspend () -> Pair<String, Boolean>) -> Unit = { work ->
        busy = true; bad = false; msg = ctx.getString(R.string.settings_connecting)
        scope.launch {
            val (m, b) = runCatching { work() }.getOrElse { ctx.getString(R.string.common_failed, it.message) to true }
            msg = m; bad = b; busy = false
        }
    }
    Text(stringResource(R.string.conn_intro), fontSize = 14.sp)

    // 1. home network
    ToggleRow(stringResource(R.string.conn_local_title), localOn) { localOn = it; prefs.localOn = it; Remote.recheck() }
    Text(stringResource(R.string.conn_local_help), color = Color.Gray, fontSize = 12.sp)
    if (localOn) {
        OutlinedTextField(localUrl, { localUrl = it }, label = { Text(stringResource(R.string.conn_address)) },
            placeholder = { Text("http://192.168.1.20:8000") }, singleLine = true, modifier = Modifier.fillMaxWidth())
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedButton(onClick = { prefs.localUrl = localUrl; Remote.recheck() }, enabled = localUrl.trim() != prefs.localUrl) { Text(stringResource(R.string.common_save)) }
            OutlinedButton(onClick = { run {
                val found = withContext(Dispatchers.IO) {
                    app.cim.family.LanScan.myIpv4()?.let { me ->
                        app.cim.family.LanScan.find(prefs, me, if (localUrl.isBlank()) 8000 else app.cim.family.Reach.portOf(localUrl),
                            app.cim.family.Reach.hostOf(localUrl))
                    }
                }
                if (found != null) { prefs.localUrl = found; localUrl = found; Remote.recheck(); ctx.getString(R.string.conn_found, found) to false }
                else ctx.getString(R.string.conn_local_not_found) to true
            } }, enabled = !busy) { Text(stringResource(R.string.conn_find)) }
        }
    }
    HorizontalDivider()

    // 2. an address that works from anywhere
    ToggleRow(stringResource(R.string.conn_url_title), urlOn) { urlOn = it; prefs.urlOn = it; Remote.recheck() }
    Text(stringResource(R.string.conn_url_help), color = Color.Gray, fontSize = 12.sp)
    if (urlOn) {
        OutlinedTextField(remoteUrl, { remoteUrl = it }, label = { Text(stringResource(R.string.conn_address)) },
            placeholder = { Text("https://photos.example.com") }, singleLine = true, modifier = Modifier.fillMaxWidth())
        OutlinedButton(onClick = { prefs.remoteUrl = remoteUrl; Remote.recheck() }, enabled = remoteUrl.trim() != prefs.remoteUrl) { Text(stringResource(R.string.common_save)) }
    }
    HorizontalDivider()

    // 3. indirect: the remote link
    ToggleRow(stringResource(R.string.conn_indirect_title), indirect) { indirect = it; prefs.indirectOn = it; Remote.recheck() }
    Text(stringResource(R.string.conn_indirect_help), color = Color.Gray, fontSize = 12.sp)
    Text(stringResource(R.string.settings_remote_why_off), color = Color.Gray, fontSize = 12.sp)
    if (indirect) {
        val server = prefs.remoteGateways.split('\n', ',').map { it.trim() }.filter { it.isNotEmpty() }
        Text(stringResource(R.string.conn_server_routes,
            if (server.isEmpty()) stringResource(R.string.conn_none) else server.joinToString(", "),
            stringResource(if (prefs.remoteDht) R.string.common_on else R.string.common_off)), color = Color.LightGray, fontSize = 12.sp)
        OutlinedTextField(gws, { gws = it }, label = { Text(stringResource(R.string.conn_my_gateways)) },
            placeholder = { Text("gateway.example.com:7777") }, minLines = 2, modifier = Modifier.fillMaxWidth())
        OutlinedButton(onClick = { prefs.myGateways = gws.trim(); Remote.recheck() }, enabled = gws.trim() != prefs.myGateways) { Text(stringResource(R.string.common_save)) }
    }
    HorizontalDivider()

    Button(onClick = { run { withContext(Dispatchers.IO) { Remote.testAll(ctx, prefs) } } }, enabled = !busy) { Text(stringResource(R.string.conn_test)) }
    if (busy) LinearProgressIndicator(Modifier.fillMaxWidth())
    if (msg.isNotEmpty()) Text(msg, color = if (bad) MaterialTheme.colorScheme.error else Color.LightGray, fontSize = 12.sp)
    Text(stringResource(R.string.settings_remote_backup_note), color = Color.Gray, fontSize = 12.sp)
}

/** @brief Cache size (a slider, like read-ahead), what is used, clear. */
@Composable
private fun StorageSettings(prefs: Prefs, v2: Boolean) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    var tick by remember { mutableStateOf(0) }
    var usage by remember { mutableStateOf("") }
    LaunchedEffect(tick) {
        usage = withContext(Dispatchers.IO) {
            try { ctx.getString(R.string.media_usage, formatBytes(MediaCache.lruBytes(ctx)), formatBytes(MediaCache.offlineBytes(ctx))) }
            catch (e: Exception) { "" }
        }
    }
    if (v2) {
        // log scale: 128 MB .. 32 GB, snapped to 64 MB below 1 GB and to 256 MB above
        var pos by remember { mutableStateOf(CacheSize.toPos(prefs.cacheMb)) }
        Text(stringResource(R.string.media_cache_size_value, formatBytes(CacheSize.fromPos(pos).toLong() shl 20)), fontSize = 14.sp)
        Slider(value = pos, onValueChange = { pos = it }, valueRange = CacheSize.MIN_POS..CacheSize.MAX_POS,
            onValueChangeFinished = { prefs.cacheMb = CacheSize.fromPos(pos) })
        val free = remember { ctx.cacheDir.usableSpace }
        Text(stringResource(R.string.media_cache_help, formatBytes(free)), color = Color.Gray, fontSize = 12.sp)
        if (usage.isNotEmpty()) Text(usage, color = Color.LightGray, fontSize = 12.sp)
        OutlinedButton(onClick = {
            scope.launch {
                withContext(Dispatchers.IO) { try { MediaCache.clearLru(ctx) } catch (e: Exception) { } }
                Images.clear(ctx)
                tick++
            }
        }) { Text(stringResource(R.string.media_clear_cache)) }
    }
    OutlinedButton(onClick = { ThumbCache.clear(ctx); Images.clear(ctx); app.cim.family.JsonCache.clear(ctx.filesDir) }) { Text(stringResource(R.string.settings_clear_cached)) }
}

/** @brief The cache size slider's scale: position = log2(MB). */
object CacheSize {
    const val MIN_POS = 7f       // 128 MB
    const val MAX_POS = 15f      // 32 GB
    fun toPos(mb: Int): Float = (kotlin.math.ln(maxOf(128, mb).toDouble()) / kotlin.math.ln(2.0)).toFloat().coerceIn(MIN_POS, MAX_POS)
    fun fromPos(p: Float): Int {
        val mb = Math.pow(2.0, p.toDouble())
        val step = if (mb < 1024) 64.0 else 256.0
        return (Math.round(mb / step) * step).toInt().coerceIn(128, 32768)
    }
}

/** @brief On-device semantic search: download the small model, index, delete. */
@Composable
private fun OnDeviceSearchSettings(prefs: Prefs) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    var on by remember { mutableStateOf(prefs.onDeviceSearch) }
    var charging by remember { mutableStateOf(prefs.embedChargingOnly) }
    var url by remember { mutableStateOf(prefs.embedModelUrl) }
    var msg by remember { mutableStateOf("") }
    var msgBad by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var tick by remember { mutableStateOf(0) }
    val installed = remember(tick) { OnDevice.installed(ctx) }
    // the first size() reads the whole index file: not on the main thread
    val indexed by produceState(0, tick) { value = if (installed) withContext(Dispatchers.IO) { LocalIndex.size(ctx) } else 0 }
    Text(stringResource(R.string.ondevice_help), color = Color.Gray, fontSize = 12.sp)
    ToggleRow(stringResource(R.string.ondevice_toggle), on) {
        on = it; prefs.onDeviceSearch = it; EmbedWorker.schedule(ctx, prefs)
    }
    if (on) {
        ToggleRow(stringResource(R.string.ondevice_charging_only), charging) { charging = it; prefs.embedChargingOnly = it; EmbedWorker.schedule(ctx, prefs) }
        androidx.compose.material3.OutlinedTextField(url, { url = it; prefs.embedModelUrl = it.trim() },
            label = { Text(stringResource(R.string.ondevice_model_url)) }, singleLine = true,
            modifier = Modifier.fillMaxWidth())
        Text(if (installed) stringResource(R.string.ondevice_installed, OnDevice.sizeOnDisk(ctx) / 1048576, indexed)
             else stringResource(R.string.ondevice_not_installed), color = Color.LightGray, fontSize = 12.sp)
        if (msg.isNotEmpty()) Text(msg, color = if (msgBad) MaterialTheme.colorScheme.error else Color.LightGray, fontSize = 12.sp)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            if (!installed) Button(onClick = {
                busy = true
                scope.launch {
                    msgBad = false
                    val (m, bad) = withContext(Dispatchers.IO) {
                        runCatching {
                            OnDevice.download(ctx, prefs.embedModelUrl) { f, n -> msg = ctx.getString(R.string.ondevice_downloading, f, n / 1048576) }
                            ctx.getString(R.string.ondevice_downloaded) to false
                        }.getOrElse { ctx.getString(R.string.common_failed, it.message) to true }
                    }
                    msg = m; msgBad = bad
                    busy = false; tick++
                    if (OnDevice.installed(ctx)) EmbedWorker.runNow(ctx)
                }
            }, enabled = !busy) { Text(stringResource(R.string.ondevice_download)) }
            else OutlinedButton(onClick = {
                busy = true
                scope.launch {
                    msgBad = false
                    val (m, bad) = withContext(Dispatchers.IO) {
                        runCatching {
                            val n = LocalIndex.update(ctx) { d, t -> msg = ctx.getString(R.string.ondevice_indexing, d, t) }
                            ctx.resources.getQuantityString(R.plurals.ondevice_indexed, n, n) to false
                        }.getOrElse { ctx.getString(R.string.common_failed, it.message) to true }
                    }
                    msg = m; msgBad = bad
                    busy = false; tick++
                }
            }, enabled = !busy) { Text(stringResource(R.string.ondevice_index_now)) }
            if (installed) OutlinedButton(onClick = {
                busy = true
                scope.launch {
                    withContext(Dispatchers.IO) { OnDevice.delete(ctx) }
                    msg = ctx.getString(R.string.ondevice_deleted); msgBad = false; busy = false; tick++
                }
            }, enabled = !busy) { Text(stringResource(R.string.ondevice_delete)) }
        }
    }
}

/** @brief Read-ahead, cache and download settings (v2 servers). */
@Composable
private fun MediaSettings(prefs: Prefs) {
    val ctx = LocalContext.current
    var audioMin by remember { mutableStateOf(prefs.audioAheadMin.toFloat()) }
    var videoMin by remember { mutableStateOf(prefs.videoAheadMin.toFloat()) }
    var cellStream by remember { mutableStateOf(prefs.cellularStreaming) }
    var cellPrefetch by remember { mutableStateOf(prefs.cellularPrefetch) }
    var dlWifi by remember { mutableStateOf(prefs.downloadsWifiOnly) }
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text(stringResource(R.string.media_ahead_music, audioMin.toInt()), fontSize = 14.sp)
        Slider(value = audioMin, onValueChange = { audioMin = it }, valueRange = 0f..120f, steps = 23,
            onValueChangeFinished = { prefs.audioAheadMin = audioMin.toInt() })
        Text(stringResource(R.string.media_ahead_video, videoMin.toInt()), fontSize = 14.sp)
        Slider(value = videoMin, onValueChange = { videoMin = it }, valueRange = 0f..60f, steps = 11,
            onValueChangeFinished = { prefs.videoAheadMin = videoMin.toInt() })
        Text(stringResource(R.string.media_ahead_help), color = Color.Gray, fontSize = 12.sp)
        ToggleRow(stringResource(R.string.media_stream_cellular), cellStream) { cellStream = it; prefs.cellularStreaming = it }
        ToggleRow(stringResource(R.string.media_ahead_cellular), cellPrefetch) { cellPrefetch = it; prefs.cellularPrefetch = it }
        ToggleRow(stringResource(R.string.media_downloads_wifi), dlWifi) { dlWifi = it; prefs.downloadsWifiOnly = it; Downloads.start(ctx, replace = true) }
    }
}