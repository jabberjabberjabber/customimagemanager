@file:OptIn(ExperimentalMaterial3Api::class)

package app.cim.family.ui

import android.app.Activity
import android.content.Intent
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.IntentSenderRequest
import androidx.activity.result.contract.ActivityResultContracts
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

// -- settings / status -------------------------------------------------------
@Composable
fun SettingsScreen(prefs: Prefs, db: Db, onUnpair: () -> Unit) {
    val ctx = LocalContext.current
    var wifi by remember { mutableStateOf(prefs.wifiOnly) }
    var charging by remember { mutableStateOf(prefs.chargingOnly) }
    var videos by remember { mutableStateOf(prefs.uploadVideos) }
    var paused by remember { mutableStateOf(prefs.paused) }
    var tick by remember { mutableStateOf(0) }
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
    val counts = remember(tick) { db.counts() }
    val purgeable = remember(tick) { db.purgeCandidates() }
    var pendingPurge by remember { mutableStateOf<List<Long>>(emptyList()) }
    val purgeLauncher = rememberLauncherForActivityResult(ActivityResultContracts.StartIntentSenderForResult()) { res ->
        if (res.resultCode == Activity.RESULT_OK) { db.markPurged(pendingPurge); tick++ }
        pendingPurge = emptyList()
    }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text(stringResource(R.string.settings_server), fontSize = 18.sp, fontWeight = FontWeight.Bold)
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
            OutlinedButton(onClick = onUnpair, colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.error)) { Text(stringResource(R.string.settings_unpair)) }
        }
        if (pingMsg.isNotEmpty()) Text(pingMsg, color = if (pingBad) MaterialTheme.colorScheme.error else Ok, fontSize = 13.sp)

        if (c != null && c.v2) {
            HorizontalDivider()
            MediaSettings(prefs)
        }

        HorizontalDivider()
        Text(stringResource(R.string.settings_backup), fontSize = 18.sp, fontWeight = FontWeight.Bold)
        val reverify = remember(tick) { db.unverifiedCount() }
        if (reverify > 0) Text(pluralRes(R.plurals.settings_reverify, reverify),
            color = Warn, fontSize = 12.sp)
        Text(stringResource(R.string.settings_backup_status, counts.first, counts.second,
            if (prefs.lastRun > 0) SimpleDateFormat("d MMM HH:mm", Locale.getDefault()).format(Date(prefs.lastRun)) else stringResource(R.string.settings_never)), color = Color.LightGray, fontSize = 13.sp)
        if (prefs.lastError.isNotEmpty()) Text(prefs.lastError, color = MaterialTheme.colorScheme.error, fontSize = 12.sp)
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
        val fails = remember(tick) { db.failures() }
        if (fails.isNotEmpty()) {
            Text(stringResource(R.string.settings_failing), fontWeight = FontWeight.SemiBold)
            fails.forEach { (id, n, e) -> Text(stringResource(R.string.settings_failing_item, id, n, e), fontSize = 11.sp, color = Color.Gray) }
        }

        HorizontalDivider()
        Text(stringResource(R.string.settings_away), fontSize = 18.sp, fontWeight = FontWeight.Bold)
        var remote by remember { mutableStateOf(prefs.remoteEnabled) }
        var linkMsg by remember { mutableStateOf(prefs.linkStatus) }
        var linkBad by remember { mutableStateOf(false) }
        Text(stringResource(R.string.settings_away_help, prefs.serverUrl), color = Color.Gray, fontSize = 12.sp)
        ToggleRow(stringResource(R.string.settings_remote), remote) { remote = it; prefs.remoteEnabled = it; Remote.recheck() }
        if (linkMsg.isNotEmpty()) Text(linkMsg, color = if (linkBad) MaterialTheme.colorScheme.error else Color.LightGray, fontSize = 12.sp)
        OutlinedButton(onClick = { scope.launch {
            linkMsg = ctx.getString(R.string.settings_connecting); linkBad = false
            val (msg, bad) = withContext(Dispatchers.IO) {
                runCatching { Remote.test(ctx, prefs) }.getOrElse { ctx.getString(R.string.common_failed, it.message) to true } }
            linkMsg = msg; linkBad = bad } }, enabled = remote) { Text(stringResource(R.string.settings_test_remote)) }

        HorizontalDivider()
        OnDeviceSearchSettings(prefs)

        HorizontalDivider()
        Text(stringResource(R.string.settings_pairing_code), fontSize = 18.sp, fontWeight = FontWeight.Bold)
        Text(stringResource(R.string.settings_pairing_help), color = Color.Gray, fontSize = 12.sp)
        SelectionContainer { Text(prefs.myPairingCode(), fontFamily = FontFamily.Monospace, fontSize = 9.sp) }
        OutlinedButton(onClick = { ctx.startActivity(Intent.createChooser(Intent(Intent.ACTION_SEND).setType("text/plain")
            .putExtra(Intent.EXTRA_TEXT, prefs.myPairingCode()), ctx.getString(R.string.settings_send_code))) }) { Text(stringResource(R.string.settings_share_code)) }
        OutlinedButton(onClick = { ThumbCache.clear(ctx); Images.clear(ctx) }) { Text(stringResource(R.string.settings_clear_cached)) }
        Spacer(Modifier.height(24.dp))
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
    Text(stringResource(R.string.ondevice_title), fontSize = 18.sp, fontWeight = FontWeight.Bold)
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
    val scope = rememberCoroutineScope()
    var audioMin by remember { mutableStateOf(prefs.audioAheadMin.toFloat()) }
    var videoMin by remember { mutableStateOf(prefs.videoAheadMin.toFloat()) }
    var cacheMb by remember { mutableStateOf(prefs.cacheMb) }
    var cellStream by remember { mutableStateOf(prefs.cellularStreaming) }
    var cellPrefetch by remember { mutableStateOf(prefs.cellularPrefetch) }
    var dlWifi by remember { mutableStateOf(prefs.downloadsWifiOnly) }
    var usage by remember { mutableStateOf("") }
    var tick by remember { mutableStateOf(0) }
    LaunchedEffect(tick) {
        usage = withContext(Dispatchers.IO) {
            try { ctx.getString(R.string.media_usage, formatBytes(MediaCache.lruBytes(ctx)), formatBytes(MediaCache.offlineBytes(ctx))) }
            catch (e: Exception) { "" }
        }
    }
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text(stringResource(R.string.media_title), fontSize = 18.sp, fontWeight = FontWeight.Bold)
        Text(stringResource(R.string.media_ahead_music, audioMin.toInt()), fontSize = 14.sp)
        Slider(value = audioMin, onValueChange = { audioMin = it }, valueRange = 0f..120f, steps = 23,
            onValueChangeFinished = { prefs.audioAheadMin = audioMin.toInt() })
        Text(stringResource(R.string.media_ahead_video, videoMin.toInt()), fontSize = 14.sp)
        Slider(value = videoMin, onValueChange = { videoMin = it }, valueRange = 0f..60f, steps = 11,
            onValueChangeFinished = { prefs.videoAheadMin = videoMin.toInt() })
        Text(stringResource(R.string.media_ahead_help), color = Color.Gray, fontSize = 12.sp)
        Text(stringResource(R.string.media_cache_size), fontSize = 14.sp)
        val gb = stringResource(R.string.unit_gb); val mb = stringResource(R.string.unit_mb)
        ChipRow(listOf(256, 512, 1024, 2048, 4096).map { it.toString() to (if (it >= 1024) gb.format(it / 1024) else mb.format(it)) },
            cacheMb.toString()) { v -> val n = v.toIntOrNull() ?: 1024; cacheMb = n; prefs.cacheMb = n }
        ToggleRow(stringResource(R.string.media_stream_cellular), cellStream) { cellStream = it; prefs.cellularStreaming = it }
        ToggleRow(stringResource(R.string.media_ahead_cellular), cellPrefetch) { cellPrefetch = it; prefs.cellularPrefetch = it }
        ToggleRow(stringResource(R.string.media_downloads_wifi), dlWifi) { dlWifi = it; prefs.downloadsWifiOnly = it; Downloads.start(ctx, replace = true) }
        if (usage.isNotEmpty()) Text(usage, color = Color.LightGray, fontSize = 12.sp)
        OutlinedButton(onClick = {
            scope.launch {
                withContext(Dispatchers.IO) { try { MediaCache.clearLru(ctx) } catch (e: Exception) { } }
                Images.clear(ctx)
                tick++
            }
        }) { Text(stringResource(R.string.media_clear_cache)) }
    }
}