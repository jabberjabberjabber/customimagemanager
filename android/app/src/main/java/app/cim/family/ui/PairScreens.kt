package app.cim.family.ui

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.size
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.FileProvider
import app.cim.family.ApiException
import app.cim.family.PairLink
import app.cim.family.PairRefused
import app.cim.family.Prefs
import app.cim.family.QrScan
import app.cim.family.QuickPair
import app.cim.family.R
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File

/**
 * @brief Scan the server's QR with the phone's own camera app (the system camera takes a
 * picture; no camera permission, no camera of our own), or pick an image of it. Pointing
 * the camera app at the code also works on its own: its QR reader opens this app.
 * @param onText the text found in the QR (a cimfamily:// link or a pairing code)
 */
@Composable
fun ScanQrButtons(onText: (String) -> Unit, onError: (String) -> Unit) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    var scanning by remember { mutableStateOf(false) }
    val shot = remember { File(ctx.cacheDir, "media").also { it.mkdirs() }.resolve("pairing-qr.jpg") }
    val read: (android.net.Uri) -> Unit = { uri ->
        scanning = true
        scope.launch {
            val txt = withContext(Dispatchers.IO) { runCatching { QrScan.decode(ctx, uri) }.getOrNull() }
            scanning = false
            if (shot.exists()) shot.delete()
            if (txt != null) onText(txt) else onError(ctx.getString(R.string.setup_no_qr))
        }
    }
    val takePhoto = rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()) { ok ->
        if (ok) read(FileProvider.getUriForFile(ctx, "app.cim.family.files", shot))
    }
    val pickImage = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri -> if (uri != null) read(uri) }
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
        Button(onClick = {
            try { takePhoto.launch(FileProvider.getUriForFile(ctx, "app.cim.family.files", shot)) }
            catch (e: Exception) { onError(ctx.getString(R.string.setup_no_camera, e.message)) }
        }, enabled = !scanning) { Text(stringResource(R.string.setup_scan_qr)) }
        OutlinedButton(onClick = { pickImage.launch("image/*") }, enabled = !scanning) { Text(stringResource(R.string.setup_from_image)) }
        if (scanning) CircularProgressIndicator(Modifier.size(20.dp))
    }
}

/**
 * @brief Quick pairing with a server's QR link (cimfamily://pair?s=...): reach the server,
 * show the four words, and once the person says they match (here and on the server) the
 * phone is paired. Works over an existing pairing too (pairing again with the same server
 * after a reinstall, or with another one).
 */
@Composable
fun QuickPairPanel(prefs: Prefs, link: PairLink, onPaired: () -> Unit, onCancel: () -> Unit) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    val qp = remember(link) { QuickPair(prefs, link) }
    var claimed by remember(link) { mutableStateOf<QuickPair.Claimed?>(null) }
    var status by remember(link) { mutableStateOf(ctx.getString(R.string.pair_contacting, link.urls.joinToString(", "))) }
    var bad by remember(link) { mutableStateOf(false) }
    var busy by remember(link) { mutableStateOf(true) }
    LaunchedEffect(link) {
        val r = withContext(Dispatchers.IO) { runCatching { qp.claim() } }
        busy = false
        r.onSuccess { claimed = it; status = "" }
            .onFailure { status = it.message ?: ctx.getString(R.string.pair_failed); bad = true }
    }
    val answer: (Boolean) -> Unit = { match ->
        busy = true; bad = false
        status = ctx.getString(if (match) R.string.pair_waiting_server else R.string.pair_cancelled)
        scope.launch {
            val r = withContext(Dispatchers.IO) { runCatching { qp.finish(match) } }
            busy = false
            r.onSuccess { done -> if (done) { status = ctx.getString(R.string.pair_done, prefs.serverName); onPaired() } else onCancel() }
                .onFailure { status = when (it) { is PairRefused, is ApiException -> it.message ?: ""; else -> ctx.getString(R.string.pair_failed) }; bad = true }
        }
    }
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        val c = claimed
        if (c != null) {
            Text(stringResource(R.string.pair_compare, c.serverName.ifEmpty { c.url }), fontSize = 15.sp)
            Row(horizontalArrangement = Arrangement.spacedBy(16.dp)) {
                c.words.forEach { (w, pic) ->
                    Column(horizontalAlignment = Alignment.CenterHorizontally) {
                        Text(pic, fontSize = 34.sp)
                        Text(w, fontSize = 16.sp, fontWeight = FontWeight.Bold)
                    }
                }
            }
            if (!busy && !bad) Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(onClick = { answer(true) }) { Text(stringResource(R.string.pair_match)) }
                OutlinedButton(onClick = { answer(false) },
                    colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.error)) { Text(stringResource(R.string.pair_no_match)) }
            }
        }
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            if (busy) CircularProgressIndicator(Modifier.size(18.dp))
            if (status.isNotEmpty()) Text(status, color = if (bad) MaterialTheme.colorScheme.error else Color.LightGray, fontSize = 13.sp)
        }
        if (bad || (claimed == null && !busy)) OutlinedButton(onClick = onCancel) { Text(stringResource(R.string.common_close)) }
    }
}

/** @brief Settings -> Server -> Pair again: scan the server's new QR (My devices -> Pair). */
@Composable
fun PairAgain(prefs: Prefs, onDone: () -> Unit) {
    var link by remember { mutableStateOf<PairLink?>(null) }
    var err by remember { mutableStateOf("") }
    val ctx = LocalContext.current
    Text(stringResource(R.string.pair_again_help), color = Color.LightGray, fontSize = 13.sp)
    val l = link
    if (l == null) {
        ScanQrButtons({ txt ->
            val p = PairLink.parse(txt)
            if (p != null && p.quick) { link = p; err = "" } else err = ctx.getString(R.string.pair_need_new_qr)
        }, { err = it })
        if (err.isNotEmpty()) Text(err, color = MaterialTheme.colorScheme.error)
    } else QuickPairPanel(prefs, l, onPaired = onDone, onCancel = { link = null })
}
