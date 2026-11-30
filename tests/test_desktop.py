"""! @file
@brief The desktop app's GUI-free layers (desktop/): the declared-UI reader against
the real /api/modules and /api/module_ui payloads, the HTTP client against the real
app served over a socket, and the local-server launcher against a stand-in server.
"""
import json
import os
import sys
import textwrap
import threading
import time

import pytest
from werkzeug.serving import make_server

from cimtest import png_bytes

from desktop import imaging, schema
from desktop.client import Client, path_url
from desktop.server import ServerManager, is_local, is_up, launch_steps, port_of


# -- the declared UI, as the server sends it ---------------------------------------
def test_every_declared_field_has_a_widget(client):
    """A field kind the desktop renderer does not know would show read-only: a new kind
    in host.add_settings_field needs a widget in desktop/app.py render_field too."""
    mods = client.get("/api/modules").get_json()
    ui = client.get("/api/module_ui").get_json()
    pages = schema.settings_pages(mods, ui)
    fields = [f for p in pages for f in p["fields"]]
    assert len(fields) == len(mods["settings_fields"])
    unknown = sorted({f["key"] for f in fields if f["kind"] == "readonly"})
    assert not unknown, f"fields of a kind desktop/ cannot edit: {unknown}"
    placed = {(s["module_id"], s["id"]) for p in pages for s in p["sections"]}
    assert placed == {(s["module_id"], s["id"]) for s in ui.get("sections", [])}
    assert [p["id"] for p in pages if p["group"] == "general"][:1] == ["general"]


def test_user_settings_fields_have_widgets(client):
    fields = client.get("/api/user/settings").get_json()["fields"]
    assert fields
    assert all(schema.field_spec(f)["kind"] != "readonly" for f in fields)


def test_module_pane_fields_get_a_page_per_module():
    payload = {"modules": [{"id": "m1", "name": "Mod One"}], "settings_tabs": [],
               "settings_fields": [{"key": "a", "label": "A", "kind": "toggle", "pane": "module",
                                    "module_id": "m1", "value": True},
                                   {"key": "b", "label": "B", "kind": "text", "pane": "general",
                                    "admin_only": True, "value": "x"}]}
    pages = {p["id"]: p for p in schema.settings_pages(payload, {}, is_admin=False)}
    assert pages["module:m1"]["label"] == "Mod One"
    assert [f["key"] for f in pages["module:m1"]["fields"]] == ["a"]
    assert pages["general"]["fields"] == []          # admin-only hidden from others


def test_coerce_per_kind():
    spec = lambda kind, value=None, **kw: schema.field_spec({"key": "k", "kind": kind, "value": value, **kw})
    assert spec("number", 3)["kind"] == "int" and schema.coerce(spec("number", 3), "7") == 7
    assert spec("number", 0.5)["kind"] == "number" and schema.coerce(spec("number", 0.5), "2.5") == 2.5
    assert schema.coerce(spec("toggle", False), 1) is True
    assert schema.coerce(spec("text"), None) == ""
    rows = spec("rows", [], columns=[{"key": "label"}, {"key": "query"}])
    assert schema.coerce(rows, [{"label": " a ", "query": "q", "id": "1"}, {"label": "", "query": " "}]) == \
        [{"label": "a", "query": "q", "id": "1"}]
    sel = spec("select", "b", options=[{"value": "a", "label": "Aa"}, ["b", "Bb"]])
    assert schema.option_label(sel, "b") == "Bb" and schema.option_value(sel, "Aa") == "a"
    assert spec("colour-wheel")["kind"] == "readonly"
    with pytest.raises(ValueError):
        schema.coerce(spec("number", 1), "x")


def test_status_view_blocks():
    v = schema.status_blocks({"view": {
        "lines": ["one"], "rows": [{"label": "L", "value": 3, "tone": "ok"}],
        "list": [{"text": "item", "tone": "warn"}],
        "table": {"head": ["h"], "rows": [["c"], {"cells": ["d"], "tone": "danger"}]},
        "pre": ["a", "b"], "link": {"url": "/x"}, "busy": True, "state": "on", "state_tone": "ok",
        "models": [{"value": "m", "label": "M"}]}})
    kinds = [b[0] for b in v["blocks"]]
    assert kinds == ["text", "row", "text", "table", "pre", "link"]
    assert v["blocks"][3][2] == [(["c"], None), (["d"], "danger")]
    assert v["blocks"][4][1] == "a\nb" and v["busy"] and v["state"] == "on"
    assert v["lists"] == {"models": [("m", "M")]}
    assert schema.status_blocks({"success": False, "error": "nope"})["blocks"] == [("text", "nope", "danger")]


def test_button_bodies():
    b = {"needs": "file"}
    assert schema.button_body(b)[1]
    assert schema.button_body(b, current="a.jpg") == ({"filename": "a.jpg"}, None)
    sel = {"needs": "selection", "options": [{"value": "png"}]}
    assert schema.button_body(sel, selection=["x", "y"], option="png") == \
        ({"filenames": ["x", "y"], "option": "png"}, None)
    assert schema.button_body({"needs": None}) == ({}, None)
    assert schema.reply_ok({"ok": True}) and not schema.reply_ok({"error": "x"})
    assert not schema.reply_ok({"success": False}) and schema.reply_ok({})


def test_gallery_entries():
    comic = {"kind": "comic", "folder": "c/one", "cover": "c/one/01.jpg", "title": "One"}
    assert schema.is_container(comic) and schema.entry_key(comic) == "c/one"
    assert schema.entry_thumb(comic) == "c/one/01.jpg" and schema.entry_title(comic) == "One"
    f = {"filename": "a/b.jpg", "rated": 4}
    assert not schema.is_container(f) and schema.entry_title(f) == "b.jpg"
    assert schema.tile_badges(f, [{"field": "rated", "text": "{value}*"}, {"field": "nope", "text": "x"}]) == ["4*"]
    tree = {"children": [{"path": "a", "name": "a", "total": 3,
                          "children": [{"path": "a/b", "name": "b", "count": 1, "children": []}]}]}
    assert schema.folder_rows(tree) == [(0, "a", "a", 3), (1, "a/b", "b", 1)]
    assert schema.parse_tags(" cat, dog,,cat ") == ["cat", "dog"]


def test_imaging_letterbox():
    im = imaging.decode(png_bytes(seed=3))
    w, h, buf = imaging.to_texture(im, (64, 64))
    assert (w, h) == (64, 64) and buf.shape == (64 * 64 * 4,) and 0.0 <= buf.min() <= buf.max() <= 1.0
    assert imaging.decode(b"not an image") is None
    assert imaging.fit_size(800, 400, 200, 200) == (200, 100)
    assert imaging.fit_size(10, 10, 200, 200) == (10, 10)


# -- the client against the real app over HTTP ----------------------------------------
@pytest.fixture(scope="module")
def served(app):
    srv = make_server("127.0.0.1", 0, app.app, threaded=True)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield "http://127.0.0.1:{}".format(srv.server_port)
    srv.shutdown()


def test_client_round_trip(served, upload):
    name = upload("desk pic.png", seed=11, folder="desk")
    c = Client(served)
    assert c.connect() is None                      # auth is off in the test app
    assert c.needs_bootstrap() is False
    listing = c.get("/api/list", folder="desk")
    assert name in [e.get("filename") for e in listing["files"]]
    meta = c.post("/api/metadata", {"action": "read", "filename": name})
    assert meta["success"] and "tags" in meta["metadata"]
    status, data = c.get_bytes(path_url("/api/thumb/", name))
    assert status == 200 and imaging.decode(data) is not None
    reply, file = c.post_any("/api/metadata", {"action": "read", "filename": name})
    assert file is None and reply["success"]
    assert c.post("/api/no/such/route")["success"] is False
    assert path_url("/api/file/", "a b/c#d.jpg", v="1", x="") == "/api/file/a%20b/c%23d.jpg?v=1"


# -- the local server launcher ------------------------------------------------------------
STAND_IN = textwrap.dedent('''
    import sys, http.server
    port = int(sys.argv[sys.argv.index("--port") + 1])
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = b'{"enabled": false}'
            self.send_response(200 if self.path == "/api/auth/config" else 404)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)
        def log_message(self, *a):
            pass
    http.server.HTTPServer(("127.0.0.1", port), H).serve_forever()
''')


def _free_port():
    srv = make_server("127.0.0.1", 0, lambda e, s: [])
    port = srv.server_port
    srv.server_close()
    return port


def test_launcher_helpers():
    assert is_local("http://127.0.0.1:8000") and is_local("http://localhost") and is_local("http://[::1]:9")
    assert not is_local("https://photos.example.com")
    assert port_of("http://x:8123") == 8123 and port_of("https://x") == 443
    steps = launch_steps("py", 8123, auto_install=False)
    assert [s[0][1] for s in steps] == ["native_build.py", "manager.py"]
    assert steps[-1] == (["py", "manager.py", "--host", "127.0.0.1", "--port", "8123"], False)
    assert launch_steps("py", 1)[0] == (["py", "module_deps.py"], True)


def test_launcher_starts_and_stops_a_local_server(tmp_path):
    (tmp_path / "manager.py").write_text(STAND_IN)
    (tmp_path / "native_build.py").write_text("")
    url = "http://127.0.0.1:{}".format(_free_port())
    m = ServerManager(url, root=str(tmp_path), python=sys.executable, auto_install=False,
                      log_path=str(tmp_path / "log.txt"))
    assert not m.ensure(start=False) and m.state == "stopped"
    assert m.ensure(timeout=30) and m.state == "running" and m.owned
    other = ServerManager(url, root=str(tmp_path))
    assert other.ensure() and other.state == "attached" and not other.owned
    other.stop()                                     # not its server: left alone
    assert is_up(url)
    m.stop()
    deadline = time.time() + 10
    while is_up(url, timeout=0.5) and time.time() < deadline:
        time.sleep(0.2)
    assert not is_up(url) and m.state == "stopped" and not m.owned


def test_launcher_reports_a_crash(tmp_path):
    (tmp_path / "manager.py").write_text("import sys; sys.exit(3)")
    (tmp_path / "native_build.py").write_text("")
    m = ServerManager("http://127.0.0.1:{}".format(_free_port()), root=str(tmp_path),
                      python=sys.executable, auto_install=False, log_path=str(tmp_path / "log.txt"))
    assert not m.ensure(timeout=20)
    assert m.state == "failed" and "code 3" in m.message


def test_remote_server_is_never_started():
    m = ServerManager("http://192.0.2.1:9")
    assert not m.ensure() and m.state == "failed" and m.proc is None


def test_listen_address(app):
    la = app._listen_address
    assert la([], {}) == ("0.0.0.0", 8000)
    assert la(["--host", "127.0.0.1", "--port=8123"], {}) == ("127.0.0.1", 8123)
    assert la(["--no-bundle"], {"CIM_HOST": "::1", "CIM_PORT": "9000"}) == ("::1", 9000)


def test_window_module_imports():
    pytest.importorskip("dearpygui")
    import desktop.app as desktop_app
    assert desktop_app.Desktop(url="http://127.0.0.1:1", start_local=False).url == "http://127.0.0.1:1"