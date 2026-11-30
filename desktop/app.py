"""! @file
@brief The desktop window (DearPyGui): library tree, gallery grid, viewer and
metadata editor, Settings and Modules drawn from the server's declared UI.

Threading: every HTTP call runs on a worker pool; its result comes back to the
GUI thread through a queue that the render loop drains each frame. DearPyGui
callbacks are run by that same loop (manual callback management), so all widget
work happens on one thread.
"""

import heapq
import json
import os
import queue
import subprocess
import sys
import tempfile
import time
import webbrowser
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

import dearpygui.dearpygui as dpg

import upload
from . import imaging, schema
from .client import AuthError, Client, SecondFactorRequired, path_url
from .server import ServerManager

DEFAULT_URL = "http://127.0.0.1:8000"
THUMB_SIZES = (96, 128, 160, 200, 256)
TEXTURE_CACHE = 800          # thumbnail textures kept across pages
PUMP_PER_FRAME = 40          # queued GUI updates applied per frame
LEFT_W, RIGHT_W = 240, 420
CONFIG_PATH = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~/.config"),
                           "cim-desktop", "config.json")
WARN, ERR, OK, MUTED = (252, 211, 77), (248, 113, 113), (74, 222, 128), (140, 146, 158)
SELECTED_BG = (59, 130, 246, 200)
FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/TTF/DejaVuSans.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    "/Library/Fonts/Arial Unicode.ttf",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
)


def load_config():
    """! @brief The remembered connection (server URL, username, start-local choice)."""
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            out = json.load(f)
        return out if isinstance(out, dict) else {}
    except (OSError, ValueError):
        return {}


def save_config(cfg):
    """! @brief Remember the connection. Passwords and keys are never written."""
    try:
        os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=1)
    except OSError:
        pass


def open_with_system(path):
    """! @brief Hand a local file to the OS's default application."""
    if os.name == "nt":
        os.startfile(path)  # noqa: S606 - the user asked to open their own file
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


def _short(text, n):
    """! @brief `text` cut to `n` characters (a trailing ~ marks the cut)."""
    text = str(text)
    return text if len(text) <= n else text[:max(1, n - 1)] + "~"


class Desktop:
    """! @brief The desktop app: one instance owns the window, the session and the server."""

    def __init__(self, url=None, start_local=None, username="", api_key="", keep_server=False):
        self.cfg = load_config()
        self.url = (url or self.cfg.get("url") or DEFAULT_URL).rstrip("/")
        self.start_local = self.cfg.get("start_local", True) if start_local is None else start_local
        self.username = username or self.cfg.get("username", "")
        self.api_key = api_key
        self.keep_server = keep_server
        self.server = ServerManager(self.url)
        self.client = None
        self.user = None
        self.pool = ThreadPoolExecutor(4, thread_name_prefix="cim-api")
        self.thumb_pool = ThreadPoolExecutor(6, thread_name_prefix="cim-thumb")
        self.q = queue.Queue()
        self.timers = []                      # heap of (when, seq, fn)
        self._seq = 0
        # library view
        self.query, self.folder, self.album, self.page = "", "", "", 0
        self.files, self.total, self.page_size = [], 0, 200
        self.selected, self.anchor = set(), None
        self.tiles = {}                       # entry key -> image button
        self.thumb_tiles = {}                 # thumbnail rel -> [image button]
        self.tex = OrderedDict()              # thumbnail rel -> texture
        self.gen = 0
        self.thumb = int(self.cfg.get("thumb", 160))
        self.cols = 0
        # server data
        self.state, self.module_ui, self.modules, self.albums = {}, {}, {}, []
        # viewer
        self.current, self.meta, self.view_tex, self.view_size = None, {}, None, (1, 1)
        # settings
        self.pages, self.page_id, self.pending, self.user_pending = [], None, {}, {}
        self.status_text = ""

    # -- plumbing ------------------------------------------------------------------
    def bg(self, fn, then=None, fail=None, pool=None):
        """! @brief Run fn() on a worker; then(result) / fail(exc) back on the GUI thread."""
        def job():
            try:
                r = fn()
            except Exception as e:      # reported in the window, never lost
                self.q.put(lambda e=e: (fail or self.fail)(e))   # bound now: `e` is cleared after except
                return
            if then:
                self.q.put(lambda: then(r))
        (pool or self.pool).submit(job)

    def ui(self, fn):
        """! @brief Queue fn for the GUI thread (from a worker)."""
        self.q.put(fn)

    def after(self, seconds, fn):
        """! @brief Run fn on the GUI thread in `seconds`."""
        self._seq += 1
        heapq.heappush(self.timers, (time.time() + seconds, self._seq, fn))

    def pump(self):
        """! @brief Apply queued GUI updates and due timers (once per frame)."""
        for _ in range(PUMP_PER_FRAME):
            try:
                fn = self.q.get_nowait()
            except queue.Empty:
                break
            self._call(fn)
        now = time.time()
        while self.timers and self.timers[0][0] <= now:
            _, _, fn = heapq.heappop(self.timers)
            self._call(fn)

    def _call(self, fn):
        """! @brief Run one queued GUI update; an exception becomes a status message."""
        try:
            fn()
        except Exception as e:
            self.notify("internal error: {}".format(e), ERR)

    def fail(self, e):
        """! @brief A failed call: back to the sign-in window when signed out, else a message."""
        if isinstance(e, AuthError):
            self.notify(str(e), ERR)
            self.show_login(str(e))
            return
        self.notify(str(e) or e.__class__.__name__, ERR)

    def notify(self, text, color=None):
        """! @brief The status bar's message."""
        if dpg.does_item_exist("sb_msg"):
            dpg.set_value("sb_msg", time.strftime("%H:%M:%S ") + str(text))
            dpg.configure_item("sb_msg", color=color or (220, 220, 220))

    def post(self, path, payload, then=None, refresh=False, label=None):
        """! @brief POST in the background; show the reply's message; optionally reload the page."""
        def work():
            r = self.client.post(path, payload)
            return self.client.await_job(r, lambda j: self.ui(lambda: self.notify(
                "{}: {}/{}".format(j.get("label") or label or "working", j.get("done", 0), j.get("total", 0)))))

        def done(r):
            if schema.reply_ok(r):
                self.notify(r.get("message") or r.get("note") or (label or "done") + ": ok", OK)
                if refresh:
                    self.load_page()
                if then:
                    then(r)
            else:
                self.notify("{} failed: {}".format(label or path, r.get("error", "")), ERR)
        self.bg(work, done)

    def confirm(self, text, on_yes):
        """! @brief A small yes / no dialog."""
        if dpg.does_item_exist("confirm_win"):
            dpg.delete_item("confirm_win")
        vw, vh = dpg.get_viewport_client_width(), dpg.get_viewport_client_height()
        with dpg.window(tag="confirm_win", label="Confirm", modal=True, no_resize=True,
                        width=420, pos=(vw // 2 - 210, vh // 2 - 80)):
            dpg.add_text(text, wrap=400)
            with dpg.group(horizontal=True):
                dpg.add_button(label="Yes", width=80,
                               callback=lambda: (dpg.delete_item("confirm_win"), on_yes()))
                dpg.add_button(label="Cancel", width=80, callback=lambda: dpg.delete_item("confirm_win"))

    # -- window --------------------------------------------------------------------
    def build(self):
        """! @brief Create the context, viewport, theme and every window."""
        dpg.create_context()
        dpg.configure_app(manual_callback_management=True)
        self._font()
        self._theme()
        with dpg.texture_registry(tag="texreg"):
            w, h, buf = imaging.placeholder(4, 4)
            dpg.add_static_texture(w, h, buf, tag="tex_blank")
        self._file_dialogs()
        self.build_main()
        self.build_login()
        dpg.create_viewport(title="CIM", width=1500, height=950, min_width=900, min_height=600)
        dpg.set_viewport_resize_callback(lambda: self.after(0.15, self.relayout))
        dpg.setup_dearpygui()
        dpg.show_viewport()
        dpg.set_primary_window("main", True)

    def _font(self):
        """! @brief Use a system TTF when one is found (the built-in font is ASCII only)."""
        path = next((p for p in FONT_CANDIDATES if os.path.isfile(p)), None)
        if not path:
            return
        with dpg.font_registry():
            f = dpg.add_font(path, 16)     # DearPyGui 2 loads glyph ranges as text needs them
        dpg.bind_font(f)

    def _theme(self):
        """! @brief The dark theme (close to the web page's) and the gallery tile theme."""
        with dpg.theme() as t:
            with dpg.theme_component(dpg.mvAll):
                dpg.add_theme_style(dpg.mvStyleVar_FrameRounding, 4)
                dpg.add_theme_style(dpg.mvStyleVar_WindowRounding, 6)
                dpg.add_theme_style(dpg.mvStyleVar_ChildRounding, 4)
                dpg.add_theme_style(dpg.mvStyleVar_ItemSpacing, 6, 6)
                dpg.add_theme_color(dpg.mvThemeCol_WindowBg, (17, 24, 39))
                dpg.add_theme_color(dpg.mvThemeCol_ChildBg, (24, 31, 46))
                dpg.add_theme_color(dpg.mvThemeCol_FrameBg, (31, 41, 55))
                dpg.add_theme_color(dpg.mvThemeCol_Button, (55, 65, 81))
                dpg.add_theme_color(dpg.mvThemeCol_ButtonHovered, (75, 85, 99))
                dpg.add_theme_color(dpg.mvThemeCol_Header, (37, 99, 235, 120))
        dpg.bind_theme(t)
        with dpg.theme(tag="theme_tile"):
            with dpg.theme_component(dpg.mvImageButton):
                dpg.add_theme_style(dpg.mvStyleVar_FramePadding, 2, 2)
                dpg.add_theme_color(dpg.mvThemeCol_Button, (31, 41, 55))

    def _file_dialogs(self):
        """! @brief The upload pickers: files, and a folder."""
        for tag, folders in (("dlg_files", False), ("dlg_folder", True)):
            with dpg.file_dialog(tag=tag, show=False, directory_selector=folders, width=760, height=480,
                                 file_count=0 if folders else 500, modal=True,
                                 callback=lambda s, a, u=folders: self.upload_chosen(a, u)):
                if not folders:
                    dpg.add_file_extension(".*")

    def build_main(self):
        """! @brief The primary window: menu bar, library tree, gallery, viewer, status bar."""
        with dpg.window(tag="main"):
            with dpg.menu_bar():
                with dpg.menu(label="File"):
                    dpg.add_menu_item(label="Upload files...", callback=lambda: self._pick("dlg_files"))
                    dpg.add_menu_item(label="Upload a folder...", callback=lambda: self._pick("dlg_folder"))
                    dpg.add_separator()
                    dpg.add_menu_item(label="Sign out", callback=self.sign_out)
                    dpg.add_menu_item(label="Quit", callback=dpg.stop_dearpygui)
                with dpg.menu(label="View"):
                    dpg.add_menu_item(label="Refresh", shortcut="F5", callback=self.reload_all)
                    with dpg.menu(label="Thumbnail size"):
                        for s in THUMB_SIZES:
                            dpg.add_menu_item(label=str(s), check=True, tag="thumb_{}".format(s),
                                              default_value=s == self.thumb,
                                              callback=lambda s_, a, u=s: self.set_thumb(u))
                    dpg.add_menu_item(label="Select all on page", callback=self.select_page)
                    dpg.add_menu_item(label="Clear selection", callback=self.clear_selection)
                with dpg.menu(label="Settings"):
                    dpg.add_menu_item(label="Settings...", callback=self.open_settings)
                    dpg.add_menu_item(label="Modules...", callback=self.open_modules)
                with dpg.menu(label="Server"):
                    dpg.add_menu_item(label="Open the web app", callback=lambda: webbrowser.open(self.url))
                    dpg.add_menu_item(label="Server log", callback=self.open_log)
                    dpg.add_menu_item(label="Restart local server", callback=self.restart_server)
                    dpg.add_menu_item(label="Keep the local server running on exit", check=True,
                                      default_value=self.keep_server,
                                      callback=lambda s, a: setattr(self, "keep_server", a))
                with dpg.menu(label="Help"):
                    dpg.add_menu_item(label="About", callback=self.about)
            with dpg.group(horizontal=True):
                with dpg.child_window(tag="left", width=LEFT_W, height=-30):
                    dpg.add_text("Library", color=MUTED)
                    dpg.add_selectable(label="All media", tag="nav_all", default_value=True,
                                       callback=lambda: self.navigate(folder="", album=""))
                    with dpg.collapsing_header(label="Folders", default_open=True):
                        dpg.add_group(tag="nav_folders")
                    with dpg.collapsing_header(label="Albums", default_open=True):
                        dpg.add_group(tag="nav_albums")
                    with dpg.collapsing_header(label="Sections", default_open=False):
                        dpg.add_group(tag="nav_sections")
                with dpg.child_window(tag="center", width=-(RIGHT_W + 8), height=-30):
                    with dpg.group(horizontal=True):
                        dpg.add_input_text(tag="search", hint="search: words, tag:x, date:2024, sem:...",
                                           width=-260, on_enter=True,
                                           callback=lambda s, a: self.search(a))
                        dpg.add_button(label="Search", callback=lambda: self.search(dpg.get_value("search")))
                        dpg.add_button(label="Clear", callback=lambda: (dpg.set_value("search", ""), self.search("")))
                        dpg.add_button(label="Upload", callback=lambda: self._pick("dlg_files"))
                    dpg.add_group(tag="quick_filters", horizontal=True)
                    with dpg.group(horizontal=True):
                        dpg.add_button(label="<", tag="pg_prev", callback=lambda: self.goto_page(self.page - 1))
                        dpg.add_text("", tag="pg_label")
                        dpg.add_button(label=">", tag="pg_next", callback=lambda: self.goto_page(self.page + 1))
                        dpg.add_text("", tag="where_label", color=MUTED)
                    with dpg.group(tag="bulk_bar", show=False):
                        with dpg.group(horizontal=True):
                            dpg.add_text("", tag="sel_label", color=(147, 197, 253))
                            dpg.add_input_text(tag="bulk_tags", hint="tags, comma separated", width=170)
                            dpg.add_button(label="Add tags", callback=lambda: self.bulk_tags(True))
                            dpg.add_button(label="Remove tags", callback=lambda: self.bulk_tags(False))
                            dpg.add_combo(tag="bulk_album", items=[], width=130)
                            dpg.add_button(label="Add to album", callback=self.bulk_album)
                            dpg.add_button(label="Delete", callback=self.bulk_delete)
                        # host.add_button(area="gallery_bulk" / "gallery_tools", needs="selection")
                        dpg.add_group(tag="bulk_declared", horizontal=True)
                    dpg.add_separator()
                    with dpg.child_window(tag="grid_scroll", border=False):
                        dpg.add_group(tag="grid")
                with dpg.child_window(tag="right", width=RIGHT_W, height=-30):
                    self.build_viewer()
            with dpg.group(horizontal=True):
                dpg.add_text("", tag="sb_msg")
                dpg.add_spacer(width=30)
                dpg.add_text("", tag="sb_status", color=MUTED)
                dpg.add_spacer(width=30)
                dpg.add_text("not connected", tag="sb_server", color=MUTED)
        with dpg.handler_registry():
            dpg.add_key_press_handler(dpg.mvKey_F5, callback=self.reload_all)

    def build_viewer(self):
        """! @brief The right-hand pane: image, actions, metadata editor, module tools."""
        dpg.add_text("Nothing open", tag="vw_name", wrap=RIGHT_W - 20)
        dpg.add_image("tex_blank", tag="vw_img", width=1, height=1)
        dpg.add_text("", tag="vw_info", color=MUTED, wrap=RIGHT_W - 20)
        with dpg.group(horizontal=True, tag="vw_actions", show=False):
            dpg.add_button(label="<", callback=lambda: self.step(-1))
            dpg.add_button(label=">", callback=lambda: self.step(1))
            dpg.add_button(label="Full size", callback=self.full_size)
            dpg.add_button(label="Open externally", callback=self.open_external)
        with dpg.group(tag="vw_edit", show=False):
            with dpg.group(horizontal=True):
                dpg.add_checkbox(label="Favorite", tag="vw_fav", callback=lambda s, a: self.set_favorite(a))
                dpg.add_slider_int(label="Stars", tag="vw_stars", min_value=0, max_value=5, width=120,
                                   callback=lambda s, a: self.set_stars(a))
            dpg.add_text("Description", color=MUTED)
            dpg.add_input_text(tag="vw_desc", multiline=True, width=-1, height=90)
            dpg.add_text("Tags", color=MUTED)
            dpg.add_input_text(tag="vw_tags", width=-1, hint="comma separated")
            dpg.add_button(label="Save", width=-1, callback=self.save_meta)
            with dpg.collapsing_header(label="Tools", default_open=True):
                dpg.add_group(tag="vw_tools")
            with dpg.collapsing_header(label="All metadata", default_open=False):
                dpg.add_group(tag="vw_all")

    def build_login(self):
        """! @brief The sign-in window (also where the server URL and local start are chosen)."""
        with dpg.window(tag="login", label="Connect to customimagemanager", no_close=True, no_collapse=True,
                        width=480, height=360, pos=(500, 200)):
            dpg.add_input_text(tag="lg_url", label="Server", default_value=self.url, width=320)
            dpg.add_checkbox(tag="lg_local", label="Start a local server when none is running",
                             default_value=self.start_local)
            dpg.add_text("", tag="lg_boot", color=WARN, wrap=450)
            dpg.add_input_text(tag="lg_user", label="Username", default_value=self.username, width=320)
            dpg.add_input_text(tag="lg_pass", label="Password", password=True, width=320, on_enter=True,
                               callback=self.do_login)
            dpg.add_input_text(tag="lg_totp", label="Code", width=160, show=False, on_enter=True,
                               callback=self.do_login, hint="authenticator code")
            with dpg.collapsing_header(label="Sign in with an API key instead"):
                dpg.add_input_text(tag="lg_key", label="API key", password=True, width=320,
                                   default_value=self.api_key, hint="cim_... (Settings > API keys)")
            with dpg.group(horizontal=True):
                dpg.add_button(label="Connect", tag="lg_go", width=120, callback=self.do_login)
                dpg.add_button(label="Server log", callback=self.open_log)
            dpg.add_text("", tag="lg_msg", wrap=450)

    def _pick(self, tag):
        """! @brief Show a file dialog once signed in."""
        if self.client:
            dpg.show_item(tag)

    def run(self):
        """! @brief Build, connect and run the render loop until the window closes."""
        self.build()
        self.start()
        try:
            while dpg.is_dearpygui_running():
                self.pump()
                dpg.run_callbacks(dpg.get_callback_queue())
                dpg.render_dearpygui_frame()
        finally:
            self.shutdown()

    def shutdown(self):
        """! @brief Close the session; stop the server this app started unless told to keep it."""
        if self.client:
            try:
                self.client.logout()
            except Exception:
                pass
        if not self.keep_server:
            self.server.stop()
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.thumb_pool.shutdown(wait=False, cancel_futures=True)
        dpg.destroy_context()

    # -- connecting ----------------------------------------------------------------
    def start(self):
        """! @brief First connect: reach the server, then sign in (straight in when auth is off
        or an API key was given)."""
        self.ensure_server(then=self._after_server)

    def ensure_server(self, then):
        """! @brief Reach (or start) the server in the sign-in window's URL, then run `then`."""
        url = dpg.get_value("lg_url").strip().rstrip("/") or DEFAULT_URL
        if url != self.server.url:
            if self.server.owned and not self.keep_server:
                self.server.stop()
            self.server = ServerManager(url)
        self.url = url
        start = dpg.get_value("lg_local")
        dpg.configure_item("lg_go", enabled=False)
        self._login_msg("looking for a server at " + url, MUTED)

        def work():
            ok = self.server.ensure(start=start, on_progress=lambda t: self.ui(lambda: self._login_msg(t, MUTED)))
            boot = False
            if ok:
                boot = Client(url).needs_bootstrap()
            return ok, boot

        def done(r):
            ok, boot = r
            dpg.configure_item("lg_go", enabled=True)
            self._server_label()
            if not ok:
                self._login_msg(self.server.message, ERR)
                return
            dpg.set_value("lg_boot", "This server has no accounts yet: the name and password you "
                                     "enter now become its first admin." if boot else "")
            self._login_msg(self.server.message, OK)
            then()
        self.bg(work, done)

    def _after_server(self):
        """! @brief Server reachable: sign straight in when auth is off or a key is set, else wait for the user."""
        if self.api_key or dpg.get_value("lg_key"):
            self.do_login()
            return

        def probe():
            return Client(self.url).probe()

        def done(cfg):
            if not cfg.get("enabled"):
                self.do_login()
            else:
                dpg.focus_item("lg_pass" if dpg.get_value("lg_user") else "lg_user")
        self.bg(probe, done)

    def _login_msg(self, text, color=None):
        """! @brief The sign-in window's message line."""
        dpg.set_value("lg_msg", text)
        dpg.configure_item("lg_msg", color=color or (220, 220, 220))

    def do_login(self, *_):
        """! @brief Sign in with what the sign-in window holds (reaching the server first if needed)."""
        url = dpg.get_value("lg_url").strip().rstrip("/") or DEFAULT_URL
        if url != self.server.url or self.server.state not in ("running", "attached", "remote"):
            self.ensure_server(then=self.do_login)
            return
        user, pw = dpg.get_value("lg_user").strip(), dpg.get_value("lg_pass")
        key, totp = dpg.get_value("lg_key").strip(), dpg.get_value("lg_totp").strip()
        client = Client(url, user, pw, api_key=key, totp=totp)
        self._login_msg("signing in...", MUTED)

        def done(u):
            self.client, self.user = client, u
            self.cfg.update(url=url, username=user, start_local=dpg.get_value("lg_local"), thumb=self.thumb)
            save_config(self.cfg)
            dpg.set_value("lg_pass", "")
            dpg.set_value("lg_totp", "")
            dpg.configure_item("lg_totp", show=False)
            dpg.hide_item("login")
            self._server_label()
            self.reload_all()
            self.after(1.0, self.poll_status)

        def failed(e):
            if isinstance(e, SecondFactorRequired):
                dpg.configure_item("lg_totp", show=True)
                dpg.focus_item("lg_totp")
                self._login_msg(str(e), WARN)
            else:
                self._login_msg(str(e), ERR)
        self.bg(client.connect, done, failed)

    def show_login(self, why=""):
        """! @brief Drop the session and show the sign-in window, saying why."""
        self.client = None
        dpg.show_item("login")
        dpg.focus_item("login")
        if why:
            self._login_msg(why, WARN)
        self._server_label()

    def sign_out(self):
        """! @brief End the server session and go back to the sign-in window."""
        if self.client:
            c = self.client
            self.bg(c.logout)
        self.show_login("signed out")

    def _server_label(self):
        """! @brief The status bar's server, its state and the signed-in user."""
        who = ""
        if self.user:
            who = " | " + (self.user.get("display_name") or self.user.get("username") or "")
        dpg.set_value("sb_server", "{} ({}){}".format(self.url, self.server.state, who))

    def restart_server(self):
        """! @brief Restart the local server this app started (module changes need it)."""
        if not self.server.owned:
            self.notify("only a server this app started can be restarted from here", WARN)
            return
        self.notify("restarting the local server...", WARN)

        def done(ok):
            self._server_label()
            if ok:
                self.notify("server restarted; signing in again", OK)
                self.show_login("the server restarted: sign in again")
            else:
                self.notify(self.server.message, ERR)
        self.bg(lambda: self.server.restart(lambda t: self.ui(lambda: self.notify(t, MUTED))), done)

    def poll_status(self):
        """! @brief Header status line (a long job's progress), every few seconds."""
        if not self.client:
            return

        def done(st):
            self.status_text = st.get("status_text") or ""
            dpg.set_value("sb_status", _short(self.status_text, 120))
            if st.get("thumb_v") and st.get("thumb_v") != self.state.get("thumb_v"):
                self.state["thumb_v"] = st["thumb_v"]
            self.after(4.0, self.poll_status)
        self.bg(lambda: self.client.get("/api/state"), done, lambda e: self.after(8.0, self.poll_status)
                if not isinstance(e, AuthError) else self.fail(e))

    # -- library navigation -----------------------------------------------------------
    def reload_all(self, *_):
        """! @brief Re-read what the page boots with, then the current gallery page."""
        if not self.client:
            return
        c = self.client

        def work():
            return {"state": c.get("/api/state"), "ui": c.get("/api/module_ui"),
                    "modules": c.get("/api/modules"), "folders": c.get("/api/folders", tree=1),
                    "albums": c.get("/api/albums"), "sections": c.get("/api/sections")}

        def done(d):
            self.state, self.module_ui = d["state"], d["ui"]
            self.modules = {m["id"]: m for m in d["modules"].get("modules", [])}
            self.albums = d["albums"].get("albums", [])
            self.build_nav(d["folders"], d["sections"].get("sections", []))
            self.build_quick_filters()
            self.build_declared_buttons()
            self.load_page()
        self.bg(work, done)

    def enabled(self, mid):
        """! @brief True when module `mid` is on and loaded on the server."""
        m = self.modules.get(mid)
        return bool(m and m.get("enabled") and m.get("registered", True) and not m.get("error"))

    def build_nav(self, folders, sections):
        """! @brief Fill the library tree: folders, albums, section folders."""
        dpg.delete_item("nav_folders", children_only=True)
        for depth, path, name, total in schema.folder_rows(folders.get("tree")):
            dpg.add_selectable(label="{}{} ({})".format("  " * depth, name, total), parent="nav_folders",
                               user_data=("folder", path), callback=self._nav_cb)
        dpg.delete_item("nav_albums", children_only=True)
        for a in self.albums:
            dpg.add_selectable(label="{} ({})".format(a["name"], a.get("count", 0)), parent="nav_albums",
                               user_data=("album", a["name"]), callback=self._nav_cb)
        if not self.albums:
            dpg.add_text("no albums", parent="nav_albums", color=MUTED)
        dpg.configure_item("bulk_album", items=[a["name"] for a in self.albums])
        dpg.delete_item("nav_sections", children_only=True)
        for s in sections:
            for f in s.get("folders") or []:
                dpg.add_selectable(label="{}: {}".format(s.get("label", s["id"]), f), parent="nav_sections",
                                   user_data=("folder", f), callback=self._nav_cb)
        if not any(s.get("folders") for s in sections):
            dpg.add_text("no section folders yet", parent="nav_sections", color=MUTED)

    def _nav_cb(self, sender, app_data, user_data):
        """! @brief A library tree entry was clicked."""
        kind, value = user_data
        self.navigate(folder=value if kind == "folder" else "", album=value if kind == "album" else "")

    def _mark_nav(self):
        """! @brief Highlight the tree entry of the folder / album on show."""
        for parent in ("nav_folders", "nav_albums", "nav_sections"):
            for item in dpg.get_item_children(parent, 1) or []:
                ud = dpg.get_item_user_data(item)
                if ud:
                    on = (ud[0] == "folder" and ud[1] == self.folder and not self.album) or \
                         (ud[0] == "album" and ud[1] == self.album)
                    dpg.set_value(item, on)
        dpg.set_value("nav_all", not self.folder and not self.album)

    def build_quick_filters(self):
        """! @brief The search quick-filter chips (the user's, else the admin default)."""
        dpg.delete_item("quick_filters", children_only=True)
        for f in self.state.get("search_quick_filters") or []:
            dpg.add_button(label=f.get("label", "?"), parent="quick_filters", small=True,
                           callback=lambda s, a, u=f.get("query", ""): (dpg.set_value("search", u), self.search(u)))

    def navigate(self, folder=None, album=None):
        """! @brief Show a folder or an album from its first page."""
        if folder is not None:
            self.folder = folder
        if album is not None:
            self.album = album
        self.page = 0
        self.load_page()

    def search(self, text):
        """! @brief Run a gallery search from its first page."""
        self.query = (text or "").strip()
        self.page = 0
        self.load_page()

    def goto_page(self, p):
        """! @brief Show page `p` when it exists."""
        pages = max(1, -(-self.total // max(1, self.page_size)))
        if 0 <= p < pages and p != self.page:
            self.page = p
            self.load_page()

    def load_page(self):
        """! @brief Fetch the current gallery page; a reply for an older request is dropped."""
        if not self.client:
            return
        self.gen += 1
        gen, c = self.gen, self.client
        q, folder, album, page = self.query, self.folder, self.album, self.page
        self._mark_nav()
        where = " / ".join(x for x in (("album: " + album) if album else "",
                                       ("folder: " + folder) if folder else "",
                                       ("search: " + q) if q else "") if x)
        dpg.set_value("where_label", where or "everything")
        dpg.set_value("pg_label", "loading...")

        def done(d):
            if gen != self.gen:
                return
            if not d.get("success", True):
                self.notify(d.get("error") or "listing failed", ERR)
            self.files = d.get("files", [])
            self.total = int(d.get("total") or 0)
            self.page_size = int(d.get("page_size") or 200)
            pages = max(1, -(-self.total // max(1, self.page_size)))
            dpg.set_value("pg_label", "page {} / {}  ({} items)".format(self.page + 1, pages, self.total))
            dpg.configure_item("pg_prev", enabled=self.page > 0)
            dpg.configure_item("pg_next", enabled=self.page + 1 < pages)
            self.render_grid()
        self.bg(lambda: c.get("/api/list", q=q, folder=folder, album=album, page=page), done)

    # -- gallery grid -----------------------------------------------------------------
    def _columns(self):
        """! @brief Tiles per row at the grid's current width."""
        w = dpg.get_item_rect_size("grid_scroll")[0] or (dpg.get_viewport_client_width() - LEFT_W - RIGHT_W - 40)
        return max(1, int((w - 12) // (self.thumb + 14)))

    def relayout(self):
        """! @brief Rebuild the grid after a resize changed the column count."""
        if self.files and self._columns() != self.cols:
            self.render_grid()

    def render_grid(self):
        """! @brief Draw the page's tiles; thumbnails not cached yet are fetched."""
        dpg.delete_item("grid", children_only=True)
        self.tiles, self.thumb_tiles = {}, {}
        self.cols = self._columns()
        badges = self.module_ui.get("tile_badges", [])
        chars = max(6, self.thumb // 8)
        row = None
        for i, e in enumerate(self.files):
            if i % self.cols == 0:
                row = dpg.add_group(horizontal=True, parent="grid")
            key, trel = schema.entry_key(e), schema.entry_thumb(e)
            with dpg.group(parent=row, width=self.thumb + 6):
                tex = self.tex.get(trel)
                btn = dpg.add_image_button(tex or "tex_blank", width=self.thumb, height=self.thumb,
                                           user_data=key, callback=self.on_tile)
                dpg.bind_item_theme(btn, "theme_tile")
                cap = schema.entry_title(e)
                tags = schema.tile_badges(e, badges)
                if e.get("favorite"):
                    tags.insert(0, "*")
                if schema.is_container(e):
                    tags.insert(0, "[{}]".format(e.get("kind", "folder")))
                dpg.add_text(_short(cap, chars), color=(200, 200, 205))
                if tags:
                    dpg.add_text(_short(" ".join(tags), chars), color=WARN)
                with dpg.tooltip(btn):
                    dpg.add_text(key)
                    if e.get("width"):
                        dpg.add_text("{} x {}  {}".format(e.get("width"), e.get("height"), e.get("kind", "")),
                                     color=MUTED)
                    if e.get("tags"):
                        dpg.add_text(", ".join(str(t) for t in e["tags"][:12]), wrap=320, color=MUTED)
            self.tiles[key] = btn
            self.thumb_tiles.setdefault(trel, []).append(btn)
            if trel and tex is None:
                self.want_thumb(trel)
            elif tex is not None:
                self.tex.move_to_end(trel)
        if not self.files:
            dpg.add_text("Nothing here.", parent="grid", color=MUTED)
        self.paint_selection()

    def want_thumb(self, rel):
        """! @brief Fetch and decode a thumbnail on the thumbnail pool."""
        c, size, v = self.client, self.thumb, self.state.get("thumb_v", "")

        def work():
            status, data = c.get_bytes(path_url("/api/thumb/", rel, v=v))
            im = imaging.decode(data, 1024) if status == 200 else None
            return imaging.to_texture(im, (size, size)) if im is not None else None
        self.bg(work, lambda r: self.got_thumb(rel, size, r), lambda e: None, pool=self.thumb_pool)

    def got_thumb(self, rel, size, r):
        """! @brief Upload a decoded thumbnail and put it on its tiles."""
        if r is None or size != self.thumb or rel in self.tex:
            return
        w, h, buf = r
        tex = dpg.add_static_texture(w, h, buf, parent="texreg")
        self.tex[rel] = tex
        for btn in self.thumb_tiles.get(rel, []):
            if dpg.does_item_exist(btn):
                dpg.configure_item(btn, texture_tag=tex)
        self._evict()

    def _evict(self):
        """! @brief Delete the oldest thumbnail textures not on screen past TEXTURE_CACHE."""
        shown = set(self.thumb_tiles)
        for rel in list(self.tex):
            if len(self.tex) <= TEXTURE_CACHE:
                break
            if rel not in shown:
                dpg.delete_item(self.tex.pop(rel))

    def drop_textures(self):
        """! @brief Forget every thumbnail texture (the tile size changed)."""
        for btns in self.thumb_tiles.values():
            for b in btns:
                if dpg.does_item_exist(b):
                    dpg.configure_item(b, texture_tag="tex_blank")
        for t in self.tex.values():
            dpg.delete_item(t)
        self.tex.clear()

    def set_thumb(self, size):
        """! @brief Change the tile size and redraw."""
        for s in THUMB_SIZES:
            dpg.set_value("thumb_{}".format(s), s == size)
        if size == self.thumb:
            return
        self.thumb = size
        self.cfg["thumb"] = size
        save_config(self.cfg)
        self.drop_textures()
        self.render_grid()

    def entry(self, key):
        """! @brief The gallery entry with key `key` on this page, or None."""
        return next((e for e in self.files if schema.entry_key(e) == key), None)

    def on_tile(self, sender, app_data, key):
        """! @brief A tile was clicked: open it, or extend / toggle the selection with Shift / Ctrl."""
        e = self.entry(key)
        if e is None:
            return
        if schema.is_container(e):
            self.navigate(folder=e["folder"], album="")
            return
        ctrl = dpg.is_key_down(dpg.mvKey_LControl) or dpg.is_key_down(dpg.mvKey_RControl)
        shift = dpg.is_key_down(dpg.mvKey_LShift) or dpg.is_key_down(dpg.mvKey_RShift)
        keys = [schema.entry_key(x) for x in self.files if not schema.is_container(x)]
        if shift and self.anchor in keys:
            a, b = sorted((keys.index(self.anchor), keys.index(key)))
            self.selected |= set(keys[a:b + 1])
        elif ctrl:
            self.selected ^= {key}
            self.anchor = key
        else:
            self.selected = {key}
            self.anchor = key
            self.open_file(key)
        self.paint_selection()

    def paint_selection(self):
        """! @brief Mark selected tiles and show the bulk bar while anything is selected."""
        for key, btn in self.tiles.items():
            if dpg.does_item_exist(btn):
                dpg.configure_item(btn, background_color=SELECTED_BG if key in self.selected else (0, 0, 0, 0))
        n = len(self.selected)
        dpg.configure_item("bulk_bar", show=n > 0)
        dpg.set_value("sel_label", "{} selected".format(n))

    def select_page(self):
        """! @brief Select every file on this page."""
        self.selected = {schema.entry_key(e) for e in self.files if not schema.is_container(e)}
        self.paint_selection()

    def clear_selection(self):
        """! @brief Select nothing."""
        self.selected = set()
        self.paint_selection()

    # -- bulk -----------------------------------------------------------------------------
    def bulk_tags(self, add):
        """! @brief Add (or remove) the bulk bar's tags on the selection."""
        tags = schema.parse_tags(dpg.get_value("bulk_tags"))
        if not tags or not self.selected:
            self.notify("enter tags and select files first", WARN)
            return
        self.post("/api/bulk_tag" if add else "/api/bulk_untag",
                  {"filenames": sorted(self.selected), "tags": tags}, refresh=True,
                  label="tagging" if add else "untagging")
        dpg.set_value("bulk_tags", "")

    def bulk_album(self):
        """! @brief Add the selection to the picked album."""
        name = dpg.get_value("bulk_album")
        if not name or not self.selected:
            self.notify("pick an album and select files first", WARN)
            return
        self.post("/api/albums/add", {"album": name, "files": sorted(self.selected)},
                  then=lambda r: self.reload_all(), label="add to album")

    def bulk_delete(self):
        """! @brief Delete the selection after a confirmation."""
        names = sorted(self.selected)
        if not names:
            return

        def go():
            self.selected = set()
            self.post("/api/bulk_delete", {"filenames": names}, refresh=True, label="delete")
        self.confirm("Delete {} file(s)? With the trash module on they go to the trash.".format(len(names)), go)

    # -- declared module buttons ---------------------------------------------------------
    def build_declared_buttons(self):
        """! @brief The modules' declared buttons: bulk bar (selection) and viewer Tools (file)."""
        dpg.delete_item("bulk_declared", children_only=True)
        for b in schema.buttons_for(self.module_ui, ("gallery_bulk", "gallery_tools"), needs="selection"):
            self.declared_button(b, "bulk_declared")
        dpg.delete_item("vw_tools", children_only=True)
        file_buttons = schema.buttons_for(self.module_ui, ("ai_tools", "viewer_toggles", "editor_tools"),
                                          needs="file")
        for b in file_buttons:
            with dpg.group(horizontal=True, parent="vw_tools"):
                self.declared_button(b, dpg.last_container())
        if not file_buttons:
            dpg.add_text("no module tools for single files", parent="vw_tools", color=MUTED)

    def declared_button(self, b, parent):
        """! @brief A host.add_button() button: an optional select, then the button."""
        opt = None
        if b.get("options"):
            spec = {"options": schema._options(b["options"])}
            opt = dpg.add_combo([lab for _, lab in spec["options"]], parent=parent, width=110,
                                default_value=spec["options"][0][1], user_data=spec)
        btn = dpg.add_button(label=b.get("label", "?"), parent=parent,
                             callback=lambda s, a, u=(b, opt): self.run_button(*u, s))
        if b.get("title"):
            with dpg.tooltip(btn):
                dpg.add_text(b["title"], wrap=360)

    def run_button(self, b, opt, sender):
        """! @brief Run a declared button and apply its reply (module_ui.js runButton)."""
        option = None
        if opt is not None:
            option = schema.option_value(dpg.get_item_user_data(opt), dpg.get_value(opt))
        body, err = schema.button_body(b, self.current, sorted(self.selected), self.album, option)
        if err:
            self.notify("{}: {}".format(b.get("label"), err), WARN)
            return

        def go():
            label = b.get("label") or "action"
            dpg.configure_item(sender, label=b.get("busy") or label + "...", enabled=False)
            c = self.client

            def work():
                reply, file = c.post_any(b["url"], body)
                reply = c.await_job(reply, lambda j: self.ui(lambda: self.notify(
                    "{}: {}/{}".format(label, j.get("done", 0), j.get("total", 0)))))
                return reply, file

            def done(r):
                reply, file = r
                if dpg.does_item_exist(sender):
                    dpg.configure_item(sender, label=label, enabled=True)
                if file:
                    self.save_download(*file)
                if not schema.reply_ok(reply):
                    self.notify("{} failed: {}".format(label, reply.get("error", "")), ERR)
                    return
                self.notify(reply.get("message") or reply.get("note") or label + ": done", OK)
                on_done = b.get("on_done")
                if on_done in ("apply", "refile") and self.current:
                    self.open_file(self.current)
                elif on_done == "reload":
                    self.load_page()

            def failed(e):
                if dpg.does_item_exist(sender):
                    dpg.configure_item(sender, label=label, enabled=True)
                self.fail(e)
            self.bg(work, done, failed)
        if b.get("confirm"):
            self.confirm(b["confirm"], go)
        else:
            go()

    def save_download(self, name, data):
        """! @brief Save a file a route sent back into ~/Downloads (else the temp folder)."""
        folder = os.path.join(os.path.expanduser("~"), "Downloads")
        if not os.path.isdir(folder):
            folder = tempfile.gettempdir()
        path = os.path.join(folder, name)
        stem, ext = os.path.splitext(path)
        n = 1
        while os.path.exists(path):
            path = "{} ({}){}".format(stem, n, ext)
            n += 1
        with open(path, "wb") as f:
            f.write(data)
        self.notify("saved " + path, OK)

    # -- viewer ---------------------------------------------------------------------------
    def open_file(self, key):
        """! @brief Show a file in the viewer: its image and its metadata."""
        self.current = key
        e = self.entry(key) or {"filename": key}
        dpg.set_value("vw_name", key)
        dpg.set_value("vw_info", "{} x {}  {}".format(e.get("width", "?"), e.get("height", "?"), e.get("kind", "")))
        dpg.configure_item("vw_actions", show=True)
        dpg.configure_item("vw_edit", show=True)
        c = self.client
        kind = e.get("kind", "image")

        def meta_done(d):
            if self.current != key:
                return
            self.meta = d.get("metadata") or {}
            m = self.meta
            dpg.set_value("vw_desc", m.get("description") or "")
            dpg.set_value("vw_tags", ", ".join(
                (t.get("name") if isinstance(t, dict) else str(t)) for t in m.get("tags") or []))
            dpg.set_value("vw_fav", bool(m.get("favorite")))
            dpg.set_value("vw_stars", int(m.get("rating") or 0))
            dpg.configure_item("vw_fav", show=self.enabled("favorites"))
            dpg.configure_item("vw_stars", show=self.enabled("rating"))
            dpg.delete_item("vw_all", children_only=True)
            with dpg.table(parent="vw_all", header_row=False, resizable=True,
                           policy=dpg.mvTable_SizingStretchProp, borders_innerH=True):
                dpg.add_table_column(init_width_or_weight=0.35)
                dpg.add_table_column(init_width_or_weight=0.65)
                for k in sorted(m):
                    v = m[k]
                    if v in (None, "", [], {}):
                        continue
                    with dpg.table_row():
                        dpg.add_text(k, color=MUTED)
                        dpg.add_text(_short(schema.display_value(v), 600), wrap=RIGHT_W - 160)
        self.bg(lambda: c.post("/api/metadata", {"action": "read", "filename": key}), meta_done)

        def image():
            if kind == "image":
                status, data = c.get_bytes(path_url("/api/file/", key))
                im = imaging.decode(data, 2048) if status == 200 else None
                if im is not None:
                    return imaging.to_texture(im)
            status, data = c.get_bytes(path_url("/api/thumb/", schema.entry_thumb(e) or key,
                                                v=self.state.get("thumb_v", "")))
            im = imaging.decode(data, 1024) if status == 200 else None
            return imaging.to_texture(im) if im is not None else None
        self.bg(image, lambda r: self.show_image(key, r))

    def show_image(self, key, r):
        """! @brief Put a decoded image into the viewer (and the full-size window when open)."""
        if self.current != key or r is None:
            return
        w, h, buf = r
        tex = dpg.add_static_texture(w, h, buf, parent="texreg")
        old, self.view_tex, self.view_size = self.view_tex, tex, (w, h)
        dw, dh = imaging.fit_size(w, h, RIGHT_W - 24, 440)
        dpg.configure_item("vw_img", texture_tag=tex, width=dw, height=dh)
        if dpg.does_item_exist("full_img"):
            dpg.configure_item("full_img", texture_tag=tex)
        if old:
            dpg.delete_item(old)

    def step(self, d):
        """! @brief Open the previous (-1) or next (+1) file of the page."""
        keys = [schema.entry_key(x) for x in self.files if not schema.is_container(x)]
        if self.current in keys:
            i = keys.index(self.current) + d
            if 0 <= i < len(keys):
                self.selected = {keys[i]}
                self.anchor = keys[i]
                self.open_file(keys[i])
                self.paint_selection()

    def full_size(self):
        """! @brief A window with the open image as large as the screen allows."""
        if not self.view_tex:
            return
        if dpg.does_item_exist("full_win"):
            dpg.delete_item("full_win")
        vw, vh = dpg.get_viewport_client_width(), dpg.get_viewport_client_height()
        w, h = imaging.fit_size(*self.view_size, vw - 80, vh - 120)
        with dpg.window(tag="full_win", label=self.current or "", width=w + 30, height=h + 50,
                        pos=(max(0, (vw - w) // 2 - 15), 30)):
            dpg.add_image(self.view_tex, tag="full_img", width=w, height=h)

    def open_external(self):
        """! @brief Download the original and open it in the system's default app."""
        key, c = self.current, self.client
        if not key:
            return

        def work():
            status, data = c.get_bytes(path_url("/api/file/", key, original=1), timeout=600)
            if status != 200:
                raise RuntimeError("download failed (HTTP {})".format(status))
            folder = os.path.join(tempfile.gettempdir(), "cim-desktop")
            os.makedirs(folder, exist_ok=True)
            path = os.path.join(folder, os.path.basename(key))
            with open(path, "wb") as f:
                f.write(data)
            return path
        self.notify("downloading " + key)
        self.bg(work, lambda p: (open_with_system(p), self.notify("opened " + p, OK)))

    def save_meta(self):
        """! @brief Write the viewer's description and tags to the file."""
        key = self.current
        if not key:
            return
        payload = {"action": "write", "filename": key, "description": dpg.get_value("vw_desc"),
                   "tags": schema.parse_tags(dpg.get_value("vw_tags")),
                   "regions": self.meta.get("regions") or []}
        self.post("/api/metadata", payload, then=lambda r: self.load_page(), label="save")

    def set_favorite(self, on):
        """! @brief Set or clear the open file's favourite flag (favorites module)."""
        if self.current:
            self.post("/api/favorites/set", {"filenames": [self.current], "favorite": bool(on)},
                      label="favorite")

    def set_stars(self, stars):
        """! @brief Set the open file's star rating (rating module)."""
        if self.current:
            self.post("/api/iqa_set", {"filename": self.current, "stars": int(stars)}, label="rating")

    # -- upload -----------------------------------------------------------------------------
    def upload_chosen(self, app_data, folder_mode):
        """! @brief Upload what a file dialog picked into the open folder (a folder keeps its tree)."""
        if not self.client:
            return
        if folder_mode:
            root = app_data.get("file_path_name") or ""
            if not os.path.isdir(root):
                return
            files = [p for p in upload._walk(root)
                     if not upload.is_sidecar(os.path.basename(p)) and
                     upload._should_upload(os.path.basename(p), False)]
            base = os.path.dirname(root.rstrip("/\\"))
        else:
            files = sorted((app_data.get("selections") or {}).values())
            base = None
        if not files:
            self.notify("nothing to upload there", WARN)
            return
        c, dest = self.client, self.folder

        def work():
            c.server_config()
            counts = {}
            for i, p in enumerate(files):
                src = base if base else os.path.dirname(p)
                r = upload.upload_file(p, src, {}, "/api/upload", 3, 1.0, c, dest=dest)
                counts[r.outcome.value] = counts.get(r.outcome.value, 0) + 1
                self.ui(lambda i=i, p=p: self.notify("uploading {}/{}: {}".format(i + 1, len(files),
                                                                                    os.path.basename(p))))
            return counts

        def done(counts):
            self.notify("upload finished: " + ", ".join("{} {}".format(v, k) for k, v in sorted(counts.items())),
                        OK if not counts.get("failed") else WARN)
            self.reload_all()
        self.bg(work, done)

    # -- settings ---------------------------------------------------------------------------
    def open_settings(self):
        """! @brief Read the declared settings and open the Settings window."""
        if not self.client:
            return
        c = self.client
        admin = bool((self.user or {}).get("is_admin", True))

        def work():
            return (c.get("/api/modules"), c.get("/api/module_ui"), c.get("/api/user/settings"),
                    c.get("/api/info"))

        def done(r):
            mods, ui, user, info = r
            self.pages = [{"id": "__user", "label": "User settings", "group": "you",
                           "fields": [schema.field_spec(f) for f in user.get("fields", [])], "sections": []}]
            self.pages += schema.settings_pages(mods, ui, is_admin=admin)
            self.pages.append({"id": "__info", "label": "Info", "group": "admin", "fields": [],
                               "sections": [], "info": info.get("sections", [])})
            self.pending, self.user_pending = {}, {}
            self._settings_window()
            self.show_page(self.page_id if any(p["id"] == self.page_id for p in self.pages)
                           else self.pages[0]["id"])
        self.bg(work, done)

    def _settings_window(self):
        """! @brief The Settings window: page rail, page body, Save."""
        if dpg.does_item_exist("settings_win"):
            dpg.delete_item("settings_win")
        vw, vh = dpg.get_viewport_client_width(), dpg.get_viewport_client_height()
        with dpg.window(tag="settings_win", label="Settings", width=min(1100, vw - 60), height=min(760, vh - 60),
                        pos=(30, 30), on_close=lambda: dpg.delete_item("settings_win")):
            with dpg.group(horizontal=True):
                with dpg.child_window(width=230, height=-36):
                    group = None
                    for p in self.pages:
                        if p["group"] != group:
                            group = p["group"]
                            dpg.add_text(group.upper(), color=MUTED)
                        dpg.add_selectable(label="  " + p["label"], tag="sp_" + p["id"],
                                           user_data=p["id"], callback=lambda s, a, u: self.show_page(u))
                dpg.add_child_window(tag="settings_body", height=-36)
            with dpg.group(horizontal=True):
                dpg.add_button(label="Save", width=110, callback=self.save_settings)
                dpg.add_button(label="Reload", width=110, callback=self.open_settings)
                dpg.add_text("", tag="settings_msg")

    def show_page(self, pid):
        """! @brief Draw one settings page: top sections, fields, then the other sections."""
        self.page_id = pid
        for p in self.pages:
            if dpg.does_item_exist("sp_" + p["id"]):
                dpg.set_value("sp_" + p["id"], p["id"] == pid)
        page = next(p for p in self.pages if p["id"] == pid)
        body = "settings_body"
        dpg.delete_item(body, children_only=True)
        dpg.add_text(page["label"], parent=body, color=(147, 197, 253))
        dpg.add_separator(parent=body)
        if pid == "__info":
            self._info_page(page, body)
            return
        sink = self.user_pending if pid == "__user" else self.pending
        for s in [s for s in page["sections"] if s.get("placement") == "top"]:
            self.render_section(s, body)
        for f in page["fields"]:
            self.render_field(f, body, sink)
        for s in [s for s in page["sections"] if s.get("placement") != "top"]:
            self.render_section(s, body)
        if not page["fields"] and not page["sections"]:
            dpg.add_text("This page has nothing declared for other front ends yet; its controls live in "
                         "the web app (Server > Open the web app).", parent=body, wrap=640, color=MUTED)

    def _info_page(self, page, body):
        """! @brief Settings > Info: search tokens and what modules report."""
        for sec in page.get("info", []):
            dpg.add_text(sec.get("title", ""), parent=body, color=WARN)
            if sec.get("description"):
                dpg.add_text(sec["description"], parent=body, wrap=700, color=MUTED)
            with dpg.table(parent=body, header_row=False, policy=dpg.mvTable_SizingStretchProp,
                           borders_innerH=True):
                dpg.add_table_column(init_width_or_weight=0.35)
                dpg.add_table_column(init_width_or_weight=0.65)
                for r in sec.get("rows", []):
                    with dpg.table_row():
                        dpg.add_text(str(r.get("token") or r.get("label") or ""))
                        dpg.add_text(str(r.get("help") or r.get("value") or ""), wrap=520)

    def render_field(self, spec, parent, sink):
        """! @brief One declared field as a widget; changes go into `sink` until Save."""
        kind, key, value = spec["kind"], spec["key"], spec["value"]
        enabled = spec.get("editable", True)

        def changed(s, a, u=None):
            sink[key] = a
        with dpg.group(parent=parent):
            if kind == "toggle":
                dpg.add_checkbox(label=spec["label"], default_value=bool(value), enabled=enabled,
                                 callback=changed)
            else:
                dpg.add_text(spec["label"])
                if kind == "text":
                    dpg.add_input_text(default_value=schema.display_value(value), width=480, enabled=enabled,
                                       callback=changed)
                elif kind == "textarea":
                    dpg.add_input_text(default_value=schema.display_value(value), width=-20, height=110,
                                       multiline=True, enabled=enabled, callback=changed)
                elif kind == "int":
                    dpg.add_input_int(default_value=int(value or 0), width=200, enabled=enabled,
                                      callback=changed)
                elif kind == "number":
                    dpg.add_input_double(default_value=float(value or 0), width=200, enabled=enabled,
                                         format="%.4g", callback=changed)
                elif kind == "select":
                    labels = [lab for _, lab in spec["options"]]
                    dpg.add_combo(labels, default_value=schema.option_label(spec, value), width=320,
                                  enabled=enabled,
                                  callback=lambda s, a: sink.__setitem__(key, schema.option_value(spec, a)))
                elif kind == "combo":
                    with dpg.group(horizontal=True):
                        inp = dpg.add_input_text(default_value=schema.display_value(value), width=320,
                                                 enabled=enabled, callback=changed)
                        if spec["options"]:
                            dpg.add_combo([lab for _, lab in spec["options"]], width=160, enabled=enabled,
                                          default_value="", callback=lambda s, a: (
                                              dpg.set_value(inp, schema.option_value(spec, a)),
                                              sink.__setitem__(key, schema.option_value(spec, a))))
                elif kind == "rows":
                    self.rows_editor(spec, dpg.add_group(), sink)
                else:
                    dpg.add_input_text(default_value=schema.display_value(value), multiline=True, readonly=True,
                                       width=-20, height=80)
            if spec["help"]:
                dpg.add_text(spec["help"], wrap=680, color=MUTED)
            dpg.add_spacer(height=4)

    def rows_editor(self, spec, holder, sink):
        """! @brief A small table editor for a "rows" field ([{column: text}])."""
        rows = [dict(r) for r in (spec["value"] or [])]
        cols = spec["columns"]

        def commit():
            sink[spec["key"]] = rows

        def draw():
            dpg.delete_item(holder, children_only=True)
            with dpg.table(parent=holder, header_row=True, policy=dpg.mvTable_SizingStretchProp):
                for c in cols:
                    dpg.add_table_column(label=c.get("label", c["key"]))
                dpg.add_table_column(label="", init_width_or_weight=0.1)
                for i, r in enumerate(rows):
                    with dpg.table_row():
                        for c in cols:
                            dpg.add_input_text(default_value=str(r.get(c["key"], "")), width=-1,
                                               hint=c.get("placeholder", ""),
                                               callback=lambda s, a, u=(i, c["key"]): (
                                                   rows[u[0]].__setitem__(u[1], a), commit()))
                        dpg.add_button(label="x", callback=lambda s, a, u=i: (rows.pop(u), commit(), draw()))
            dpg.add_button(label="Add row", parent=holder, callback=lambda: (rows.append({}), commit(), draw()))
        draw()

    def save_settings(self):
        """! @brief Save changed fields: settings and user settings, each through its route."""
        c = self.client
        if not c:
            return
        pages = {p["id"]: p for p in self.pages}
        specs = {f["key"]: f for p in self.pages if p["id"] != "__user" for f in p["fields"]}
        uspecs = {f["key"]: f for f in pages.get("__user", {"fields": []})["fields"]}
        try:
            out = {k: schema.coerce(specs[k], v) for k, v in self.pending.items() if k in specs}
            uout = {k: schema.coerce(uspecs[k], v) for k, v in self.user_pending.items() if k in uspecs}
        except (TypeError, ValueError) as e:
            dpg.set_value("settings_msg", "not saved: " + str(e))
            return
        if not out and not uout:
            dpg.set_value("settings_msg", "nothing changed")
            return

        def work():
            res = []
            if out:
                res.append(c.post("/api/update_settings", out))
            if uout:
                res.append(c.post("/api/user/settings", uout))
            return res

        def done(res):
            errs = []
            for r in res:
                if not schema.reply_ok(r):
                    errs.append(r.get("error") or "failed")
                errs += ["{}: {}".format(k, v) for k, v in (r.get("errors") or {}).items()]
            self.pending, self.user_pending = {}, {}
            dpg.set_value("settings_msg", "saved" if not errs else "; ".join(errs))
            dpg.configure_item("settings_msg", color=OK if not errs else ERR)
            self.reload_all()
        self.bg(work, done)

    # -- settings sections (host.add_settings_section) -------------------------------------
    def render_section(self, sec, parent):
        """! @brief A host.add_settings_section block: text, actions, state and status view."""
        sid = "sec_{}_{}".format(sec.get("module_id"), sec["id"])
        with dpg.group(parent=parent, tag=sid):
            dpg.add_separator()
            if sec.get("title"):
                dpg.add_text(sec["title"], color=WARN)
            if sec.get("text"):
                dpg.add_text(sec["text"], wrap=680, color=MUTED)
            row = None
            for i, a in enumerate(sec.get("actions") or []):
                if row is None or (a.get("newline") and i):
                    row = dpg.add_group(horizontal=True)
                if a.get("lead"):
                    dpg.add_text(a["lead"], parent=row, color=MUTED)
                combo = None
                if a.get("options_from"):
                    combo = dpg.add_combo([], parent=row, width=160, tag="{}_opt_{}".format(sid, a["id"]),
                                          user_data={"options": []})
                btn = dpg.add_button(label=a.get("label", a["id"]), parent=row,
                                     callback=lambda s, x, u=(sec, a, combo): self.section_action(*u))
                if a.get("title"):
                    with dpg.tooltip(btn):
                        dpg.add_text(a["title"], wrap=360)
            dpg.add_text("", tag=sid + "_state")
            dpg.add_group(tag=sid + "_status")
        self.refresh_section(sec)

    def refresh_section(self, sec):
        """! @brief Re-read a section's status view; poll while it is busy or live."""
        sid = "sec_{}_{}".format(sec.get("module_id"), sec["id"])
        if not sec.get("status_url") or not dpg.does_item_exist(sid):
            return
        c = self.client

        def done(view):
            if not dpg.does_item_exist(sid):
                return
            v = schema.status_blocks(view)
            box = sid + "_status"
            dpg.delete_item(box, children_only=True)
            dpg.set_value(sid + "_state", v["state"])
            dpg.configure_item(sid + "_state", color=schema.TONES.get(v["state_tone"], schema.TONES[None]))
            for b in v["blocks"]:
                if b[0] == "text":
                    dpg.add_text(b[1], parent=box, wrap=700, color=schema.TONES.get(b[2], schema.TONES[None]))
                elif b[0] == "row":
                    with dpg.group(horizontal=True, parent=box):
                        dpg.add_text(b[1] + ":", color=MUTED)
                        dpg.add_text(b[2], color=schema.TONES.get(b[3], schema.TONES[None]))
                elif b[0] == "table":
                    with dpg.table(parent=box, header_row=bool(b[1]), policy=dpg.mvTable_SizingStretchProp,
                                   borders_innerH=True):
                        for h in b[1] or [""] * max((len(r[0]) for r in b[2]), default=1):
                            dpg.add_table_column(label=h)
                        for cells, tone in b[2]:
                            with dpg.table_row():
                                for cell in cells:
                                    dpg.add_text(cell, color=schema.TONES.get(tone, schema.TONES[None]))
                elif b[0] == "pre":
                    dpg.add_input_text(default_value=b[1], parent=box, multiline=True, readonly=True,
                                       width=-20, height=180)
                elif b[0] == "link":
                    dpg.add_button(label=b[2] + " (open)", parent=box, small=True,
                                   callback=lambda s, a, u=b[1]: webbrowser.open(
                                       u if "://" in u else self.url + u))
            for a in sec.get("actions") or []:
                tag = "{}_opt_{}".format(sid, a["id"])
                opts = v["lists"].get(a.get("options_from") or "")
                if opts and dpg.does_item_exist(tag) and not dpg.get_item_user_data(tag)["options"]:
                    dpg.configure_item(tag, items=[lab for _, lab in opts], default_value=opts[0][1],
                                       user_data={"options": opts})
            if sec.get("poll") and (v["busy"] or v["live"]):
                self.after(float(sec["poll"]), lambda: self.refresh_section(sec))
        self.bg(lambda: c.get(sec["status_url"]), done, lambda e: None)

    def section_action(self, sec, a, combo):
        """! @brief Run one of a section's actions, then refresh its status."""
        body = {}
        if combo is not None and dpg.does_item_exist(combo):
            body["option"] = schema.option_value(dpg.get_item_user_data(combo), dpg.get_value(combo))

        def go():
            self.notify(a.get("label", "") + "...")
            self.post(a["url"], body, then=lambda r: self.refresh_section(sec), label=a.get("label"))
            self.after(1.5, lambda: self.refresh_section(sec))
        if a.get("confirm"):
            self.confirm(a["confirm"], go)
        else:
            go()

    # -- modules ------------------------------------------------------------------------------
    def open_modules(self):
        """! @brief Open the Modules window."""
        if not self.client:
            return
        self.bg(lambda: self.client.get("/api/modules"), self._modules_window)

    def _modules_window(self, data):
        """! @brief The module list with on / off switches and why a module is off."""
        self.modules = {m["id"]: m for m in data.get("modules", [])}
        missing = data.get("missing_pip") or {}
        if dpg.does_item_exist("modules_win"):
            dpg.delete_item("modules_win")
        vw, vh = dpg.get_viewport_client_width(), dpg.get_viewport_client_height()
        with dpg.window(tag="modules_win", label="Modules", width=min(1000, vw - 60), height=min(720, vh - 60),
                        pos=(50, 40), on_close=lambda: dpg.delete_item("modules_win")):
            with dpg.group(horizontal=True):
                dpg.add_input_text(tag="mod_filter", hint="filter", width=240,
                                   callback=lambda s, a: dpg.set_value("mod_table", a))
                dpg.add_text("Changes take effect after the server restarts.", color=MUTED)
                if self.server.owned:
                    dpg.add_button(label="Restart local server", callback=self.restart_server)
            with dpg.table(tag="mod_table", header_row=True, resizable=True, scrollY=True, height=-1,
                           policy=dpg.mvTable_SizingStretchProp, borders_innerH=True, row_background=True):
                dpg.add_table_column(label="On", init_width_or_weight=0.06)
                dpg.add_table_column(label="Module", init_width_or_weight=0.24)
                dpg.add_table_column(label="Description", init_width_or_weight=0.5)
                dpg.add_table_column(label="State", init_width_or_weight=0.2)
                for m in sorted(self.modules.values(), key=lambda m: (not m.get("core"), m.get("name", "").lower())):
                    note = m.get("error") or ""
                    if m["id"] in missing and not note:
                        note = (note + " missing: " + ", ".join(missing[m["id"]])).strip()
                    with dpg.table_row(filter_key="{} {} {}".format(m["id"], m.get("name", ""),
                                                                    m.get("description", ""))):
                        dpg.add_checkbox(default_value=bool(m.get("enabled")), enabled=not m.get("core"),
                                         user_data=m["id"], callback=lambda s, a, u: self.toggle_module(u, a, s))
                        dpg.add_text(m.get("name", m["id"]))
                        dpg.add_text(m.get("description", ""), wrap=480)
                        dpg.add_text("core" if m.get("core") else (note or ("on" if m.get("enabled") else "off")),
                                     color=ERR if note else MUTED, wrap=200)

    def toggle_module(self, mid, on, sender):
        """! @brief Enable or disable a module (applies after a server restart)."""
        def done(r):
            if not schema.reply_ok(r):
                dpg.set_value(sender, not on)
                self.notify("{}: {}".format(mid, r.get("error", "failed")), ERR)
            else:
                self.notify("{} {}; restart the server to apply".format(mid, "enabled" if on else "disabled"), OK)
        self.bg(lambda: self.client.post("/api/modules/toggle", {"id": mid, "enabled": bool(on)}), done)

    # -- misc ---------------------------------------------------------------------------------
    def open_log(self):
        """! @brief The started server's log."""
        text = self.server.log_tail() or ("No log: this app did not start the server at {}. Its log is in "
                                          "that install's logs/ folder.".format(self.server.url))
        if dpg.does_item_exist("log_win"):
            dpg.set_value("log_text", text)
            dpg.show_item("log_win")
            return
        with dpg.window(tag="log_win", label="Server log", width=900, height=520, pos=(80, 80)):
            dpg.add_button(label="Refresh", callback=lambda: dpg.set_value(
                "log_text", self.server.log_tail() or "(empty)"))
            dpg.add_input_text(tag="log_text", default_value=text, multiline=True, readonly=True,
                               width=-1, height=-1)

    def about(self):
        """! @brief Version and connection."""
        if dpg.does_item_exist("about_win"):
            dpg.delete_item("about_win")
        try:
            with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "VERSION")) as f:
                ver = f.read().strip()
        except OSError:
            ver = "?"
        with dpg.window(tag="about_win", label="About", width=460, height=180, pos=(400, 200)):
            dpg.add_text("customimagemanager desktop " + ver)
            dpg.add_text("A front end to the server at " + self.url, color=MUTED)
            dpg.add_text("Server: " + (self.server.message or self.server.state), color=MUTED, wrap=430)