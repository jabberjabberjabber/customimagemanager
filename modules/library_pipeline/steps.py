"""! @file
@brief The library pipeline as a task pipeline ("library", modules/task_pipeline): its
grouping, judging, naming and planning nodes as steps, edited in Settings -> Pipeline
with the other task pipelines.

A run is ONE item that the steps pass along:

    {"files": [rel, ...],      the files the next grouping step looks at
     "groups": [group, ...],   every group found so far (cl.make_group dicts)
     "plan": [entry, ...]}     what to do (albums, tags, moves, per-photo runs)

  library.files       the library, or what a search / folder / album lists (locked, first)
  library.filter      narrow the files (kind, date, GPS, album, rating, person, tag, folder)
  library.trips / events / places / people / similar / rule
                      add groups found in the files (several can run: their groups add up)
  library.merge       join alike neighbouring groups (a trip split by a quiet day)
  library.filter_groups  keep the groups that fit (size, days, GPS, people, not an album yet)
  library.judge       the LLM keeps the groups matching a rule (and names them)
  library.name / name_template   name and describe the groups
  library.albums / tags / move / photo   plan actions on the groups

Each step runs the library/1 engine's node of the same job (engine.py), so the
grouping and naming behave as before. A saved library/1 graph (the old
library_pipeline_graph setting) becomes this pipeline's step list once
(graph_to_steps); a run asked with a library/1 graph runs its steps the same way.
"""
import json

from . import engine

PID = "library"
_HOME_HELP = "'lat, lon' of home: trips are photos away from it"
_VERIFY = [{"value": v, "label": v} for v in engine.VERIFY_PARAM]
_ANY3 = lambda: [{"value": "any", "label": "any"}, {"value": "yes", "label": "yes"}, {"value": "no", "label": "no"}]


def _opt(key, label, kind="text", default=None, choices=None, help=""):
    o = {"key": key, "label": label, "kind": kind, "default": default}
    if choices is not None:
        o["choices"] = choices
    if help:
        o["help"] = help
    return o


def _clean(o):
    """! @brief Step options as an engine node: drop empty numbers/texts (the node's own default)."""
    return {k: v for k, v in (o or {}).items() if v not in (None, "")}


def _count(env, label, n, what):
    env["ctx"].report("%s: %d %s" % (label, n, what))


def _run_node(ntype, opts, ins, env):
    return engine.NODES[ntype](dict(_clean(opts), type=ntype), ins, env["ctx"], env["ctx"].report)


def _state(it):
    it.setdefault("files", [])
    it.setdefault("groups", [])
    it.setdefault("plan", [])
    return it


# -- step bodies -------------------------------------------------------------------------
def _files_step(items, o, env):
    for it in items:
        _state(it)
        it["files"] = _run_node("start", o, {}, env)["files"]
        if it.get("only") is not None:            # the gallery selection
            keep = set(it["only"])
            it["files"] = [r for r in it["files"] if r in keep]
        _count(env, "Library", len(it["files"]), "files")


def _filter_step(items, o, env):
    for it in map(_state, items):
        it["files"] = _run_node("filter", o, {"files": it["files"]}, env)["pass"]
        _count(env, "Filter", len(it["files"]), "files")


def _group_step(ntype, label):
    def run(items, o, env):
        for it in map(_state, items):
            got = _run_node(ntype, o, {"files": it["files"]}, env)["groups"]
            have = {g["id"] for g in it["groups"]}
            it["groups"] += [g for g in got if g["id"] not in have]
            _count(env, label, len(got), "groups")
    return run


def _rule_step(items, o, env):
    """! @brief group_rule, with the compiled rule kept per rule text (env["rules"]: the
    module saves it, so the LLM compiles a rule once, not every run)."""
    rules = env.setdefault("rules", {})
    for it in map(_state, items):
        rule = (o.get("rule") or "").strip()
        n = {"rule": rule, "compiled": rules.get(rule, "")}
        out = engine.n_group_rule(dict(n, type="group_rule"), {"files": it["files"]}, env["ctx"], env["ctx"].report)
        if rule and out.get("rule"):
            rules[rule] = out["rule"]
            env["rules_changed"] = True
        it["groups"] += out["groups"]
        _count(env, "AI rule", len(out["groups"]), "groups")


def _refine_step(ntype, label, key="groups"):
    def run(items, o, env):
        for it in map(_state, items):
            it["groups"] = _run_node(ntype, o, {"groups": it["groups"]}, env)[key]
            _count(env, label, len(it["groups"]), "groups")
    return run


def _act_step(ntype):
    def run(items, o, env):
        for it in map(_state, items):
            ins = {"groups": it["groups"]}
            if ntype == "photo_pipeline":
                ins["files"] = None if it["groups"] else it["files"]
            it["plan"] += _run_node(ntype, o, ins, env)["plan"]
    return run


def _llm_status(env=None):
    ctx = (env or {}).get("ctx")
    if ctx is not None and not ctx.llm:
        return {"ok": True, "reason": "no LLM configured: every group is kept / named from the template"}
    return {"ok": True}


# -- the steps ---------------------------------------------------------------------------
STEPS = [
    {"id": "library.files", "label": "Library", "locked": True, "run": _files_step,
     "summary": "The pictures and videos to work on: every one, or what a gallery search, folder or album lists.",
     "options": [_opt("q", "Search"), _opt("folder", "Folder"), _opt("album", "Album"),
                 _opt("use_file_dates", "File times count as taken dates", "toggle", False)]},
    {"id": "library.filter", "label": "Filter files", "run": _filter_step,
     "summary": "Keep only the files matching every set condition.",
     "options": [_opt("kind", "Kind", "select", "any", [{"value": v, "label": v} for v in ("any", "image", "video")]),
                 _opt("has_date", "Has a taken date", "select", "any", _ANY3()),
                 _opt("has_gps", "Has GPS", "select", "any", _ANY3()),
                 _opt("in_album", "In an album", "select", "any", _ANY3()),
                 _opt("min_rating", "Minimum rating", "number", None), _opt("person", "Person"),
                 _opt("tag", "Tag"), _opt("folder", "Folder")]},
    {"id": "library.trips", "label": "Group: trips", "run": _group_step("group_trips", "Trips"),
     "summary": "Photos taken close together in time (no gap over the hours), away from home.",
     "options": [_opt("gap_hours", "Longest gap (hours)", "number", 36), _opt("min_files", "Minimum files", "number", 5),
                 _opt("max_km", "Split at a jump of (km, 0 = never)", "number", 0),
                 _opt("home", "Home", help=_HOME_HELP), _opt("home_km", "Home radius (km)", "number", 0)]},
    {"id": "library.events", "label": "Group: events", "run": _group_step("group_events", "Events"),
     "summary": "Bursts of photos with no pause longer than the minutes (a party, a game).",
     "options": [_opt("gap_minutes", "Longest pause (minutes)", "number", 120), _opt("min_files", "Minimum files", "number", 5)]},
    {"id": "library.places", "label": "Group: places", "run": _group_step("group_places", "Places"),
     "summary": "One group per place (needs the map module's places), optionally per year.",
     "options": [_opt("level", "Level", "select", "city", [{"value": v, "label": v} for v in ("city", "admin1", "country")]),
                 _opt("per_year", "One group per year", "toggle", False), _opt("min_files", "Minimum files", "number", 5)]},
    {"id": "library.people", "label": "Group: people", "run": _group_step("group_people", "People"),
     "summary": "each: one group per named person; same_set: one per exact set of people.",
     "options": [_opt("mode", "Mode", "select", "each", [{"value": v, "label": v} for v in ("each", "same_set")]),
                 _opt("min_files", "Minimum files", "number", 5), _opt("min_people", "Minimum people", "number", 1)]},
    {"id": "library.similar", "label": "Group: look-alikes", "run": _group_step("group_similar", "Look-alikes"),
     "summary": "Photos whose image embeddings are at least the threshold alike (needs the embedding module).",
     "options": [_opt("threshold", "Likeness (cosine)", "number", 0.85), _opt("min_files", "Minimum files", "number", 5),
                 _opt("window_hours", "Only within (hours, 0 = any time)", "number", 0)]},
    {"id": "library.rule", "label": "Group: AI rule", "run": _rule_step, "status": _llm_status,
     "summary": "Describe the albums you want; the LLM turns it into a grouping method and a check (compiled once per rule).",
     "options": [_opt("rule", "Rule")]},
    {"id": "library.merge", "label": "Merge alike neighbours", "run": _refine_step("merge_groups", "Merge"),
     "summary": "Join consecutive groups whose embeddings look alike (one trip split by a quiet day).",
     "options": [_opt("threshold", "Likeness (cosine)", "number", 0.8), _opt("max_gap_hours", "At most apart (hours)", "number", 72)]},
    {"id": "library.filter_groups", "label": "Filter groups", "run": _refine_step("filter_groups", "Filter groups", "kept"),
     "summary": "Keep the groups that fit; 'already in an album' drops a group mostly in one of your albums.",
     "options": [_opt("min_files", "Minimum files", "number", 0), _opt("max_files", "Maximum files (0 = any)", "number", 0),
                 _opt("min_days", "Minimum days", "number", 0), _opt("max_days", "Maximum days (0 = any)", "number", 0),
                 _opt("min_gps", "Share with GPS (0-1)", "number", 0), _opt("min_people", "Minimum people", "number", 0),
                 _opt("skip_in_album", "Already in an album (share 0-1, 0 = off)", "number", 0)]},
    {"id": "library.judge", "label": "AI: keep groups matching a rule", "run": _refine_step("ai_judge", "AI judge", "kept"),
     "status": _llm_status,
     "summary": "The LLM sees each group's facts and a contact sheet and keeps it when it fits the rule (and names it).",
     "options": [_opt("rule", "Rule"), _opt("samples", "Photos on the contact sheet", "number", 6),
                 _opt("verify", "Confirming model", "select", "default", _VERIFY)]},
    {"id": "library.name", "label": "AI: name and describe", "run": _refine_step("ai_name", "AI name"),
     "status": _llm_status,
     "summary": "A short album title and a one-sentence description; without an LLM the template names it.",
     "options": [_opt("prompt", "Prompt"), _opt("samples", "Photos on the contact sheet", "number", 6),
                 _opt("template", "Template without an LLM", default="{place} {range}"),
                 _opt("overwrite", "Rename named groups", "toggle", False),
                 _opt("verify", "Confirming model", "select", "default", _VERIFY)]},
    {"id": "library.name_template", "label": "Name from template", "run": _refine_step("name_template", "Name"),
     "summary": "{place} {city} {region} {country} {range} {start} {end} {year} {month} {people} {count} {method} {name}",
     "options": [_opt("template", "Template", default="{place} {range}"), _opt("overwrite", "Rename named groups", "toggle", True)]},
    {"id": "library.albums", "label": "Albums", "run": _act_step("make_albums"),
     "summary": "One album per group; an album this pipeline made for mostly the same photos is updated, not duplicated.",
     "options": [_opt("template", "Album name", default="{name}"),
                 _opt("cover", "Cover", "select", "best", [{"value": v, "label": v} for v in ("best", "first", "middle")]),
                 _opt("update_existing", "Update the album made last time", "toggle", True),
                 _opt("description", "Set its description", "toggle", True)]},
    {"id": "library.tags", "label": "Tag members", "run": _act_step("tag_groups"),
     "summary": "Adds the tag (template) to every photo of the group, unconfirmed.",
     "options": [_opt("template", "Tag", default="{name}")]},
    {"id": "library.move", "label": "Move into folders", "run": _act_step("move_groups"),
     "summary": "Moves every photo of the group into the folder (template), keeping its name; only applied "
                "when the module's 'Allow moving files into folders' is on.",
     "options": [_opt("template", "Folder", default="{year}/{name}")]},
    {"id": "library.photo", "label": "Per-photo pipeline with group context", "run": _act_step("photo_pipeline"),
     "summary": "Runs a per-photo pipeline on the members, told the group's name, dates, places and people.",
     "options": [_opt("only_undescribed", "Only photos without a description", "toggle", True),
                 _opt("context", "Tell it about the group", "toggle", True),
                 _opt("pipeline", "Per-photo pipeline id (empty = by scope)")]},
]

## @brief The default pipeline: the library/1 DEFAULT_GRAPH's chain; the other steps
## are in it switched off, so the editor lists them.
DEFAULT = [
    "library.files",
    {"step": "library.filter", "options": {"has_date": "yes"}},
    {"step": "library.trips", "options": {"gap_hours": 36, "min_files": 8}},
    {"step": "library.events", "enabled": False},
    {"step": "library.places", "enabled": False},
    {"step": "library.people", "enabled": False},
    {"step": "library.similar", "enabled": False},
    {"step": "library.rule", "enabled": False},
    {"step": "library.merge", "options": {"threshold": 0.8, "max_gap_hours": 48}},
    {"step": "library.filter_groups", "options": {"skip_in_album": 0.8}},
    {"step": "library.judge", "options": {
        "rule": "Keep the group when the photos look like one trip or outing: similar locations, a continuous "
                "time frame, the same people or scenery. Reject everyday photos at home.", "samples": 6}},
    {"step": "library.name", "options": {"samples": 6, "template": "{place} {range}"}},
    {"step": "library.name_template", "enabled": False},
    {"step": "library.albums", "options": {"template": "{name}", "cover": "best",
                                           "update_existing": True, "description": True}},
    {"step": "library.tags", "enabled": False},
    {"step": "library.move", "enabled": False},
    {"step": "library.photo", "enabled": False},
]

## @brief library/1 node type -> step id.
NODE_STEP = {"start": "library.files", "query": "library.files", "filter": "library.filter",
             "group_trips": "library.trips", "group_events": "library.events",
             "group_places": "library.places", "group_people": "library.people",
             "group_similar": "library.similar", "group_rule": "library.rule",
             "merge_groups": "library.merge", "filter_groups": "library.filter_groups",
             "ai_judge": "library.judge", "ai_name": "library.name", "name_template": "library.name_template",
             "make_albums": "library.albums", "tag_groups": "library.tags", "move_groups": "library.move",
             "photo_pipeline": "library.photo"}
_NOT_PARAMS = {"id", "type", "in", "ui", "label", "compiled"}


def graph_to_steps(graph):
    """! @brief A library/1 graph as this pipeline's step list ({"steps": [...]}, the task
    pipelines' saved step-list form), its nodes in dataflow order with their params as
    options. Branches become one line (the groups of every grouping node add up)."""
    nodes = {n["id"]: n for n in (graph or {}).get("nodes", []) if isinstance(n, dict) and n.get("id")}
    order, seen = [], set()

    def visit(nid, stack=()):
        if nid in seen or nid in stack or nid not in nodes:
            return
        for src in (nodes[nid].get("in") or {}).values():
            for wire in (src if src and isinstance(src[0], list) else [src]):
                if wire:
                    visit(wire[0], stack + (nid,))
        seen.add(nid)
        order.append(nodes[nid])

    for nid in nodes:
        visit(nid)
    steps, have_files = [], False
    for n in order:
        sid = NODE_STEP.get(n.get("type"))
        if not sid or (sid == "library.files" and have_files):
            continue
        have_files = have_files or sid == "library.files"
        steps.append({"step": sid, "options": {k: v for k, v in n.items() if k not in _NOT_PARAMS}})
    if not have_files:
        steps.insert(0, {"step": "library.files", "options": {}})
    return {"steps": steps}


def register(svc, module_id="library_pipeline"):
    for s in STEPS:
        svc["register_step"]({**s, "module_id": module_id})
    svc["register_pipeline"](PID, label="Library (automatic albums)", steps=DEFAULT, module_id=module_id,
                             summary="Groups the library (trips, events, places, people, look-alikes), judges "
                                     "and names the groups, and plans albums, tags, moves and per-photo runs; "
                                     "a run only plans, the plan is applied from its panel or the Review tab.")
