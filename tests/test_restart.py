"""! @file
@brief Settings > General > Restart server: a declared section (every front end draws it)
whose action stops the server for its launcher to start again.
"""

URL = "/api/ui/core/section/server/action_restart"


def test_the_restart_section_is_declared(client):
    ui = client.get("/api/module_ui").get_json()
    sec = next(s for s in ui["sections"] if s["id"] == "server" and not s["module_id"])
    assert sec["pane"] == "general" and sec["actions"][0]["url"] == URL
    assert sec["feature"] == "settings.modules"


def test_restart_needs_a_launcher_that_starts_it_again(app, client, monkeypatch):
    asked = []
    monkeypatch.setattr(app, "_request_restart", lambda: asked.append(1))
    monkeypatch.delenv("CIM_RESTARTABLE", raising=False)
    d = client.post(URL, json={}).get_json()
    assert d["success"] is False and not asked              # `python manager.py` would only stop
    monkeypatch.setenv("CIM_RESTARTABLE", "1")
    d = client.post(URL, json={}).get_json()
    assert d["success"] and d["reconnect"] and asked == [1]
    # the page waits for another boot_id before it reloads
    assert d["boot_id"] == client.get("/api/state").get_json()["boot_id"] == app.BOOT_ID
