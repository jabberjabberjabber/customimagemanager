@file:OptIn(ExperimentalMaterial3Api::class)

package app.cim.family.ui

import android.Manifest
import android.content.pm.PackageManager
import android.os.Build
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.LibraryMusic
import androidx.compose.material.icons.filled.PhotoLibrary
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Tab
import androidx.compose.material3.TabRow
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.core.content.ContextCompat
import app.cim.family.Api
import app.cim.family.Caps
import app.cim.family.CapsStore
import app.cim.family.Db
import app.cim.family.Prefs
import app.cim.family.R
import app.cim.family.Remote
import app.cim.family.UploadWorker
import app.cim.family.media.PlayerConnection
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

private data class TabDef(val id: String, val label: Int, val icon: ImageVector)

/** @brief Gallery (the server's photos and videos outside the libraries: family videos,
 *  phone backups), Library (music, movies, TV, books: whichever the server has), Settings. */
private fun tabsFor(caps: Caps): List<TabDef> {
    val out = ArrayList<TabDef>()
    out.add(TabDef("gallery", R.string.tab_gallery, Icons.Default.PhotoLibrary))
    if (librariesFor(caps).isNotEmpty()) out.add(TabDef("library", R.string.tab_library, Icons.Default.LibraryMusic))
    out.add(TabDef("settings", R.string.tab_settings, Icons.Default.Settings))
    return out
}

/** @brief The libraries this server offers the phone's account, in the Library tab's order. */
private fun librariesFor(caps: Caps): List<Pair<String, Int>> {
    if (!caps.v2) return emptyList()
    val out = ArrayList<Pair<String, Int>>()
    if (caps.has("music")) out.add("music" to R.string.tab_music)
    if (caps.has("movies")) out.add("movies" to R.string.video_movies)
    if (caps.has("tv")) out.add("tv" to R.string.video_tv)
    if (caps.has("books")) out.add("books" to R.string.tab_books)
    return out
}

/** @brief Taps on an overlay stay there: the screen it covers is still composed (so it
 *  keeps its scroll position) but must not get the clicks. */
private fun Modifier.blockTouches(): Modifier = pointerInput(Unit) {
    awaitPointerEventScope { while (true) awaitPointerEvent().changes.forEach { it.consume() } }
}

/** @brief Pairing, then the tabbed app: one tab per server module the account may use. */
@Composable
fun App(prefs: Prefs) {
    var paired by remember { mutableStateOf(prefs.paired) }
    if (!paired) { SetupScreen(prefs) { paired = true }; return }
    val ctx = LocalContext.current
    val db = remember { Db(ctx) }
    val api = remember { Api(prefs) }
    val initialCaps = remember { CapsStore.current(ctx) }
    val capsState by CapsStore.flow.collectAsState()
    val caps: Caps = capsState ?: initialCaps
    val stack = remember { mutableStateListOf<Route>() }
    var tab by rememberSaveable { mutableStateOf("gallery") }
    var library by rememberSaveable { mutableStateOf("") }
    // opened from the server's QR link while already paired: a quick-pairing link pairs
    // again right here (after a reinstall, or a new key on the server); an old long code
    // needs Unpair first (Settings -> Server)
    val linked by app.cim.family.PendingPairing.code.collectAsState()
    var repair by remember { mutableStateOf<app.cim.family.PairLink?>(null) }
    LaunchedEffect(linked) {
        val l = linked ?: return@LaunchedEffect
        app.cim.family.PendingPairing.code.value = null
        val quick = app.cim.family.PairLink.parse(l)?.takeIf { it.quick }
        if (quick != null) repair = quick
        else android.widget.Toast.makeText(ctx, ctx.getString(R.string.pairing_already, prefs.serverName), android.widget.Toast.LENGTH_LONG).show()
    }
    repair?.let { l ->
        androidx.compose.material3.AlertDialog(onDismissRequest = { },
            title = { Text(stringResource(R.string.pair_again)) },
            text = { QuickPairPanel(prefs, l, onPaired = { repair = null; Remote.recheck() }, onCancel = { repair = null }) },
            confirmButton = { })
    }
    var askedNotify by remember { mutableStateOf(false) }
    val notifyLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { }

    LaunchedEffect(Unit) {
        UploadWorker.schedule(ctx, prefs)
        app.cim.family.EmbedWorker.schedule(ctx, prefs)
        withContext(Dispatchers.IO) { try { CapsStore.refresh(ctx) } catch (e: Exception) { } }
    }
    LaunchedEffect(caps.v2) {
        if (caps.v2) {
            PlayerConnection.connect(ctx)
            if (Build.VERSION.SDK_INT >= 33 && !askedNotify &&
                ContextCompat.checkSelfPermission(ctx, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
                askedNotify = true
                notifyLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
            }
        }
    }

    val tabs = tabsFor(caps)
    val current = if (tabs.any { it.id == tab }) tab else tabs.first().id
    fun push(r: Route) { stack.add(r) }
    fun pop() { if (stack.isNotEmpty()) stack.removeAt(stack.size - 1) }
    // Android convention: back pops a pushed screen, then returns to the first tab, then exits.
    BackHandler(enabled = stack.isNotEmpty()) { pop() }
    BackHandler(enabled = stack.isEmpty() && current != tabs.first().id) { tab = tabs.first().id }

    val top: Route? = stack.lastOrNull()
    // the pushed screen shown inside the tabs (an album, a show); a full-screen one (the
    // photo viewer, the video player) goes over everything. Neither replaces what is
    // under it: the tab stays composed, so closing a photo comes back to the same place
    // in the grid instead of the top.
    val under: Route? = stack.lastOrNull { !it.fullScreen }
    val pushFn: (Route) -> Unit = { r -> push(r) }
    val popFn: () -> Unit = { pop() }
    Box(Modifier.fillMaxSize()) {
    Scaffold(bottomBar = {
        Column {
            if (caps.v2) MiniPlayer { push(Route.NowPlaying) }
            NavigationBar {
                for (t in tabs) {
                    NavigationBarItem(
                        selected = current == t.id,
                        onClick = { tab = t.id; stack.clear() },
                        icon = { Icon(t.icon, contentDescription = null) },
                        label = { Text(stringResource(t.label)) },
                    )
                }
            }
        }
    }) { pad ->
        Box(Modifier.padding(pad).fillMaxSize()) {
            when (current) {
                "gallery" -> GalleryTab(prefs, api, caps.has("gallery") || !caps.v2, { tab = "settings" }) { item ->
                    if (item.video && caps.v2) push(Route.Video(VideoSpec(item.path, item.path.substringAfterLast('/'), "", null, emptyList(), "")))
                    else push(Route.Viewer(item))
                }
                "library" -> LibraryTab(caps, librariesFor(caps), library, { library = it }, pushFn)
                else -> SettingsScreen(prefs, db) {
                    PlayerConnection.clear()
                    prefs.unpair(); CapsStore.clear(ctx); stack.clear(); paired = false
                }
            }
            if (under != null) Box(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background).blockTouches()) {
                RouteScreen(under, pushFn, popFn)
            }
        }
    }
    if (top != null && top.fullScreen) Box(Modifier.fillMaxSize().background(Color.Black).blockTouches()) {
        when (top) {
            is Route.Viewer -> ViewerScreen(api, top.item) { pop() }
            is Route.Video -> VideoPlayerScreen(top.spec) { pop() }
            is Route.NowPlaying -> NowPlayingScreen { pop() }
            else -> {}
        }
    }
    }
}

/** @brief The Library tab: one row of the server's libraries (music, movies, TV, books),
 *  then that library's own screens. */
@Composable
private fun LibraryTab(caps: Caps, libs: List<Pair<String, Int>>, selected: String, onSelect: (String) -> Unit, push: (Route) -> Unit) {
    if (libs.isEmpty()) return
    val cur = libs.firstOrNull { it.first == selected }?.first ?: libs.first().first
    Column(Modifier.fillMaxSize()) {
        if (libs.size > 1) {
            TabRow(selectedTabIndex = libs.indexOfFirst { it.first == cur }) {
                for ((id, label) in libs) Tab(selected = id == cur, onClick = { onSelect(id) }, text = { Text(stringResource(label)) })
            }
        }
        Box(Modifier.weight(1f)) {
            when (cur) {
                "music" -> MusicTab(caps, push)
                "movies" -> MoviesSection(push)
                "tv" -> TvSection(push)
                else -> BooksTab(push)
            }
        }
    }
}

/** @brief The pushed (non-full-screen) screens. */
@Composable
private fun RouteScreen(r: Route, push: (Route) -> Unit, pop: () -> Unit) {
    when (r) {
        is Route.AlbumR -> AlbumScreen(r.album, pop)
        is Route.ArtistR -> ArtistScreen(r.name, push, pop)
        is Route.GenreR -> GenreScreen(r.name, pop)
        is Route.PlaylistR -> PlaylistScreen(r.id, r.name, pop)
        is Route.OfflineR -> OfflineGroupScreen(r.id, r.name, pop)
        is Route.ShowR -> ShowScreen(r.show, push, pop)
        is Route.SeasonR -> SeasonScreen(r.show, r.season, push, pop)
        is Route.MovieR -> MovieScreen(r.movie, push, pop)
        is Route.BookR -> BookScreen(r.book, pop)
        else -> {}
    }
}