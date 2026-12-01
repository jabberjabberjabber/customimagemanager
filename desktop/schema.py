"""! @file
@brief API payloads -> plain specs a GUI draws. No GUI imports.

The web page renders the declared module UI in static/modules.js (settings
fields) and static/module_ui.js (sections, buttons, badges). This is the same
reading of the same payloads for any other front end: each function takes what a
route returns and gives back dicts with a fixed, small vocabulary, so a renderer
only has to know a handful of widget kinds.
"""

import json

## @brief Widget kinds a renderer must draw; anything else the server sends is shown read-only.
KINDS = ("text", "textarea", "number", "int", "toggle", "select", "combo", "rows", "checks", "readonly")

## @brief Status tones (module_ui.js TONE) as RGB.
TONES = {"ok": (74, 222, 128), "warn": (252, 211, 77), "danger": (248, 113, 113),
         "muted": (107, 114, 128), None: (209, 213, 219), "": (209, 213, 219)}

## @brief Labels of core settings panes (their web page panes carry no label in the API).
CORE_PANES = {"general": "General", "storage": "Storage", "media": "Media", "models": "Models"}

## @brief Rail groups in display order (tiers.js organizeSettingsRail).
GROUP_ORDER = ("you", "general", "server", "modules", "module settings", "admin")


def plain(text):
    """! @brief A label without emoji (above U+1F000, variation selectors): the window's font
    has no glyphs for them and would draw "?"; the symbols it has (arrows, gear) stay."""
    out = "".join(ch for ch in str(text or "") if ord(ch) < 0x1F000 and ch not in "\ufe0f\ufe0e\u200d")
    return out.strip() or str(text or "")


def _options(opts):
    """! @brief [{value, label}] (or [[value, label]] / [value]) -> [(value, label)]."""
    out = []
    for o in opts or []:
        if isinstance(o, dict):
            v = o.get("value")
            out.append((v, plain(o.get("label") if o.get("label") is not None else v)))
        elif isinstance(o, (list, tuple)) and o:
            out.append((o[0], str(o[1] if len(o) > 1 else o[0])))
        else:
            out.append((o, str(o)))
    return out


def field_spec(f):
    """! @brief One settings field / user setting -> a widget spec.
    @return {key, label, kind, value, options, help, columns, editable}; `kind` is
            one of KINDS ("number" splits into "int" when the value is whole).
    """
    kind = f.get("kind") or "text"
    value = f.get("value")
    if kind == "number":
        kind = "int" if isinstance(value, int) and not isinstance(value, bool) else "number"
    elif kind not in KINDS:
        kind = "readonly"
    if kind == "rows" and not isinstance(value, list):
        value = []
    if kind == "checks":
        value = checked_values(f.get("options"), value)
    return {"key": f["key"], "label": f.get("label") or f["key"], "kind": kind, "value": value,
            "options": _options(f.get("options")), "help": f.get("help") or "",
            "columns": [dict(c) for c in (f.get("columns") or [])],
            "editable": f.get("editable", True), "module_id": f.get("module_id")}


def checked_values(options, value):
    """! @brief A "checks" field's value -> the list of checked option values: a list as
    it is, an {value: bool} map with each missing option at its own "default"."""
    if isinstance(value, list):
        return list(value)
    value = value if isinstance(value, dict) else {}
    return [o.get("value") for o in options or [] if isinstance(o, dict)
            and (bool(value[o.get("value")]) if o.get("value") in value else bool(o.get("default")))]


def coerce(spec, raw):
    """! @brief A widget's raw value -> what /api/update_settings expects for the field.
    @throws ValueError when a number field holds no number.
    """
    kind = spec["kind"]
    if kind == "int":
        return int(raw)
    if kind == "number":
        return float(raw)
    if kind == "toggle":
        return bool(raw)
    if kind == "rows":
        cols = [c["key"] for c in spec["columns"]]
        rows = []
        for r in raw or []:
            row = {k: str(r.get(k, "")).strip() for k in cols}
            if any(row.values()):
                if r.get("id") is not None:
                    row["id"] = r["id"]
                rows.append(row)
        return rows
    if kind == "select":
        return raw
    if kind == "checks":
        return [v for v in (raw or [])]
    return "" if raw is None else str(raw)


def option_label(spec, value):
    """! @brief The label a select shows for `value` (the value itself when unknown)."""
    for v, label in spec["options"]:
        if v == value:
            return label
    return "" if value is None else str(value)


def option_value(spec, label):
    """! @brief The value behind a select's shown label."""
    for v, lab in spec["options"]:
        if lab == label:
            return v
    return label


def display_value(value):
    """! @brief A value of an unknown kind as text."""
    if isinstance(value, (dict, list)):
        return json.dumps(value, indent=1, ensure_ascii=False)
    return "" if value is None else str(value)


def settings_pages(modules_payload, module_ui=None, is_admin=True):
    """! @brief /api/modules + /api/module_ui -> the Settings window's pages.

    A field goes to the page of its `pane` (a core pane or a module's tab); fields
    with pane "module" (the web page's per-module popover) get a page per module.
    Sections of /api/module_ui join the page of their pane.
    @return [{id, label, group, fields: [field_spec], sections: [section]}] in rail order.
    """
    names = {m["id"]: m.get("name") or m["id"] for m in modules_payload.get("modules", [])}
    pages = {}

    def page(pid, label=None, group="general"):
        """! @brief The page `pid`, created on first use."""
        if pid not in pages:
            pages[pid] = {"id": pid, "label": plain(label or CORE_PANES.get(pid) or pid.replace("_", " ").title()),
                          "group": group, "fields": [], "sections": []}
        return pages[pid]

    for pid, label in CORE_PANES.items():
        page(pid, label, "general")
    for t in modules_payload.get("settings_tabs", []):
        if t.get("admin_only") and not is_admin:
            continue
        page(t["id"], t.get("label"), t.get("group") or "modules")
    for f in modules_payload.get("settings_fields", []):
        if f.get("admin_only") and not is_admin:
            continue
        pane = f.get("pane") or "general"
        if pane == "module":
            mid = f.get("module_id") or "core"
            p = page("module:" + mid, names.get(mid, mid), "module settings")
        else:
            p = page(pane)
        p["fields"].append(field_spec(f))
    for s in (module_ui or {}).get("sections", []):
        page(s["pane"])["sections"].append(s)
    for p in pages.values():
        p["sections"].sort(key=lambda s: s.get("order", 100))
    rank = {g: i for i, g in enumerate(GROUP_ORDER)}
    keep = [p for p in pages.values() if p["fields"] or p["sections"] or p["id"] in CORE_PANES]
    return sorted(keep, key=lambda p: (rank.get(p["group"], len(rank)), p["group"], p["label"].lower()))


## @brief Keys of a status view with a fixed meaning (anything else may be an options_from list).
_VIEW_KEYS = {"lines", "rows", "list", "table", "log", "pre"}


def status_blocks(view):
    """! @brief A settings section's status reply -> drawable blocks (module_ui.js renderStatus).
    @return {blocks: [(kind, ...)], busy, live, state, state_tone, lists: {key: [(value, label)]}}
            with blocks ("text", text, tone) / ("row", label, value, tone) /
            ("table", head, [[cells], tone]) / ("pre", text) / ("link", url, label).
    """
    if not isinstance(view, dict) or view.get("success") is False:
        err = (view or {}).get("error") if isinstance(view, dict) else None
        return {"blocks": [("text", err or "status unavailable", "danger")], "busy": False,
                "live": False, "state": "", "state_tone": None, "lists": {}}
    if isinstance(view.get("view"), dict):
        view = view["view"]
    b = []
    for line in view.get("lines") or []:
        b.append(("text", str(line), None))
    for r in view.get("rows") or []:
        b.append(("row", str(r.get("label", "")), display_value(r.get("value")), r.get("tone")))
    for i in view.get("list") or []:
        b.append(("text", "- " + str(i.get("text", "")), i.get("tone")))
    t = view.get("table")
    if t:
        rows = []
        for r in t.get("rows") or []:
            cells = r.get("cells") if isinstance(r, dict) else r
            rows.append(([display_value(c) for c in cells or []], r.get("tone") if isinstance(r, dict) else None))
        b.append(("table", [str(h) for h in t.get("head") or []], rows))
    for entry in view.get("log") or []:
        b.append(("text", str(entry.get("text", "")), "muted"))
    if view.get("note"):
        b.append(("text", str(view["note"]), "muted"))
    if view.get("pre") is not None:
        pre = view["pre"]
        b.append(("pre", "\n".join(pre) if isinstance(pre, list) else str(pre)))
    link = view.get("link")
    if link and link.get("url"):
        b.append(("link", link["url"], link.get("label") or link["url"]))
    lists = {k: _options(v) for k, v in view.items()
             if k not in _VIEW_KEYS and isinstance(v, list) and v and isinstance(v[0], dict) and "value" in v[0]}
    return {"blocks": b, "busy": bool(view.get("busy")), "live": bool(view.get("live")),
            "state": str(view.get("state") or ""), "state_tone": view.get("state_tone"),
            "lists": lists}


def buttons_for(module_ui, areas, needs=None):
    """! @brief Declared buttons of the given control areas (host.add_button).
    @param needs  keep only buttons needing this ("file", "selection", "album", None = any).
    """
    out = []
    for b in (module_ui or {}).get("buttons", []):
        if b.get("area") in areas and (needs is None or b.get("needs") == needs):
            out.append(b)
    return out


def button_body(button, current=None, selection=(), album="", option=None):
    """! @brief The POST body a declared button sends (module_ui.js runButton).
    @return (body, error): error is the reason the button cannot run now.
    """
    body = {}
    needs = button.get("needs")
    if needs == "file":
        if not current:
            return None, "open a file first"
        body["filename"] = current
    elif needs == "selection":
        if not selection:
            return None, "select files first"
        body["filenames"] = list(selection)
    elif needs == "album":
        if not album:
            return None, "open an album first"
        body["album"] = album
    if button.get("options") and option is not None:
        body["option"] = option
    return body, None


def reply_ok(reply):
    """! @brief A route's reply read the way module_ui.js does: success unless it says no."""
    if not isinstance(reply, dict):
        return False
    if "success" in reply:
        return bool(reply["success"])
    return reply.get("ok") is not False and not reply.get("error")


# -- gallery entries --------------------------------------------------------------
def entry_key(e):
    """! @brief The identity of a gallery entry: a file's rel_path, or a container's folder."""
    return e.get("filename") or e.get("rel_path") or e.get("folder") or ""


def entry_thumb(e):
    """! @brief The rel_path whose thumbnail stands for the entry (a comic shows its cover)."""
    return e.get("cover") or e.get("filename") or e.get("rel_path") or ""


def entry_title(e):
    """! @brief A tile's caption."""
    return str(e.get("title") or entry_key(e).rsplit("/", 1)[-1])


def is_container(e):
    """! @brief True for entries that open as a folder (comics) rather than a file."""
    return not e.get("filename") and bool(e.get("folder"))


def tile_badges(e, badges):
    """! @brief Badge texts a gallery tile shows (host.add_tile_badge)."""
    out = []
    for b in badges or []:
        v = e.get(b.get("field"))
        on = (v == b["when"]) if b.get("when") is not None else bool(v)
        if on:
            out.append(str(b.get("text", "")).replace("{value}", str(v)))
    return out


def folder_rows(tree, depth=0):
    """! @brief /api/folders?tree=1 -> [(depth, path, name, total)] depth first."""
    out = []
    for c in (tree or {}).get("children", []):
        out.append((depth, c["path"], c["name"], c.get("total", c.get("count", 0))))
        out.extend(folder_rows(c, depth + 1))
    return out


def parse_tags(text):
    """! @brief "a, b,  c" -> ["a", "b", "c"] (empties and repeats dropped, order kept)."""
    seen, out = set(), []
    for t in (text or "").split(","):
        t = t.strip()
        if t and t not in seen:
            seen.add(t)
            out.append(t)
    return out