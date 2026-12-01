@file:OptIn(ExperimentalMaterial3Api::class)

package app.cim.family.ui

import android.graphics.Bitmap
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ArrowBack
import androidx.compose.material.icons.filled.Photo
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.TextButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import app.cim.family.Images
import app.cim.family.JsonCache
import kotlinx.coroutines.asContextElement
import app.cim.family.R
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

val CardBg = Color(0xFF1C1C24)
val TileBg = Color(0xFF202028)
val Ok = Color(0xFF7BD88F)
val Warn = Color(0xFFE0B060)

@Composable
fun ToggleRow(label: String, value: Boolean, onChange: (Boolean) -> Unit) {
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Text(label, Modifier.weight(1f)); Switch(checked = value, onCheckedChange = onChange)
    }
}

@Composable
fun SectionTitle(text: String, modifier: Modifier = Modifier) {
    Text(text, modifier.padding(16.dp, 14.dp, 16.dp, 6.dp), fontSize = 18.sp, fontWeight = FontWeight.Bold)
}

@Composable
fun ErrorText(msg: String, modifier: Modifier = Modifier) {
    if (msg.isNotEmpty()) Text(msg, modifier.padding(12.dp), color = MaterialTheme.colorScheme.error, fontSize = 13.sp)
}

@Composable
fun Spinner(modifier: Modifier = Modifier) {
    Box(modifier.fillMaxWidth().height(64.dp), contentAlignment = Alignment.Center) {
        CircularProgressIndicator(Modifier.size(28.dp))
    }
}

/** @brief A header with a back arrow, for pushed screens. */
@Composable
fun BackHeader(title: String, subtitle: String = "", onBack: () -> Unit) {
    Row(Modifier.fillMaxWidth().padding(4.dp, 4.dp, 12.dp, 4.dp), verticalAlignment = Alignment.CenterVertically) {
        IconButton(onClick = onBack) { Icon(Icons.Default.ArrowBack, contentDescription = stringResource(R.string.common_back)) }
        Column(Modifier.weight(1f)) {
            Text(title, fontSize = 18.sp, fontWeight = FontWeight.Bold, maxLines = 1, overflow = TextOverflow.Ellipsis)
            if (subtitle.isNotEmpty()) Text(subtitle, fontSize = 12.sp, color = Color.Gray, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
    }
}

/** @brief A horizontal row of single-choice chips. */
@Composable
fun ChipRow(options: List<Pair<String, String>>, selected: String, onSelect: (String) -> Unit) {
    Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(horizontal = 12.dp, vertical = 4.dp),
        horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        for ((value, label) in options) {
            FilterChip(selected = selected == value, onClick = { onSelect(value) }, label = { Text(label) })
        }
    }
}

/** @brief A decrypted cover / poster from [Images], or a placeholder icon. */
@Composable
fun Cover(key: String?, modifier: Modifier = Modifier, placeholder: ImageVector = Icons.Default.Photo) {
    val ctx = LocalContext.current
    val bmp: Bitmap? by produceState<Bitmap?>(initialValue = if (key == null) null else Images.cached(key), key) {
        value = if (key == null) null else Images.load(ctx, key)
    }
    Box(modifier.background(TileBg), contentAlignment = Alignment.Center) {
        val b = bmp
        if (b != null) Image(b.asImageBitmap(), contentDescription = null, modifier = Modifier.fillMaxSize(), contentScale = ContentScale.Crop)
        else Icon(placeholder, contentDescription = null, tint = Color(0xFF55555F))
    }
}

/** @brief A clickable list row: leading content, two lines, trailing content. */
@Composable
fun Row2(title: String, subtitle: String, onClick: () -> Unit,
         leading: @Composable () -> Unit = {}, trailing: @Composable () -> Unit = {}) {
    Row(Modifier.fillMaxWidth().clickable(onClick = onClick).padding(horizontal = 12.dp, vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        leading()
        Column(Modifier.weight(1f)) {
            Text(title, maxLines = 1, overflow = TextOverflow.Ellipsis)
            if (subtitle.isNotEmpty()) Text(subtitle, fontSize = 12.sp, color = Color.Gray, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
        trailing()
    }
}

/**
 * @brief Runs `load` off the main thread (again when `key` changes or on Retry) and
 * shows a spinner, the error with a Retry button, or `content(result)`.
 *
 * What the screen showed last time comes first: `load` runs once answering every
 * ApiV2.getJson from the saved answers (JsonCache), then against the server. While the
 * server is being reached the saved copy shows with a thin progress line; if it can't be
 * reached the saved copy stays, with a note and Retry, instead of an error page.
 */
@Composable
fun <T> Loader(key: Any?, load: suspend () -> T, content: @Composable (T) -> Unit) {
    var attempt by remember(key) { mutableStateOf(0) }
    var result by remember(key) { mutableStateOf<Result<T>?>(null) }
    var stale by remember(key) { mutableStateOf(false) }          // showing the saved copy
    var staleError by remember(key) { mutableStateOf("") }        // ... because this failed
    LaunchedEffect(key, attempt) {
        staleError = ""
        if (result == null || stale) {
            val saved = try {
                withContext(Dispatchers.IO + JsonCache.cacheOnly.asContextElement(true)) { load() }
            } catch (e: CancellationException) { throw e } catch (e: Exception) { null }
            if (saved != null) { result = Result.success(saved); stale = true }
        }
        val fresh = try {
            Result.success(withContext(Dispatchers.IO) { load() })
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            Result.failure(e)
        }
        if (fresh.isSuccess || !stale) { result = fresh; stale = false }
        else staleError = fresh.exceptionOrNull()?.let { it.message ?: it.toString() } ?: ""
    }
    val r = result
    when {
        r == null -> Spinner()
        r.isFailure -> Column(Modifier.fillMaxWidth().padding(12.dp)) {
            val e = r.exceptionOrNull()
            ErrorText(e?.message ?: e?.toString() ?: stringResource(R.string.common_failed_plain))
            Button(onClick = { attempt++ }) { Text(stringResource(R.string.common_retry)) }
        }
        else -> Column(Modifier.fillMaxSize()) {
            if (stale && staleError.isEmpty()) LinearProgressIndicator(Modifier.fillMaxWidth().height(2.dp))
            if (stale && staleError.isNotEmpty()) Row(Modifier.fillMaxWidth().padding(8.dp, 4.dp), verticalAlignment = Alignment.CenterVertically) {
                Text(stringResource(R.string.common_saved_copy, staleError), Modifier.weight(1f), color = Color.Gray, fontSize = 12.sp)
                TextButton(onClick = { attempt++ }) { Text(stringResource(R.string.common_retry)) }
            }
            Box(Modifier.weight(1f)) {
                @Suppress("UNCHECKED_CAST")
                content(r.getOrNull() as T)
            }
        }
    }
}

fun formatBytes(n: Long): String = when {
    n >= 1L shl 30 -> "%.1f GB".format(n / (1024.0 * 1024 * 1024))
    n >= 1L shl 20 -> "%.0f MB".format(n / (1024.0 * 1024))
    n >= 1L shl 10 -> "%.0f KB".format(n / 1024.0)
    else -> "$n B"
}

/** @brief A count from res/values/strings.xml <plurals>, with the count as its %1$d.
 *  (Plain resources rather than pluralStringResource, which older Compose marks experimental.) */
@Composable
fun pluralRes(id: Int, n: Int): String {
    LocalConfiguration.current   // read so a language change recomposes this
    return LocalContext.current.resources.getQuantityString(id, n, n)
}
