"""! @file
@brief Pipeline module: applying an analysis to a file's metadata."""
import pytest
from cimtest import read_meta, write_meta, box, media_path

from modules.pipeline import pipeline_core as pc


def _analysis(**kw):
    a = {"tags": ["outdoor", "?street"], "summary": "a man", "subjects": [
        {"label": "person", "name": "", "box": {"cx": .5, "cy": .55, "w": .4, "h": .8},
         "description": "man in coat", "tags": ["coat"]}]}
    a.update(kw)
    return a


def test_apply_writes_tags_description_subject(client, upload):
    fn = upload(seed=501)
    tags, desc, regions = pc._apply_pipeline_result(media_path(fn), _analysis())
    m = read_meta(client, fn)
    assert {"?outdoor", "?street"} <= set(m["tags"]), "AI tags land unconfirmed"
    assert "a man" in m["description"]
    subj = [r for r in m["regions"] if r["class_name"] == "person"]
    assert len(subj) == 1 and subj[0]["region_type"] == "person" and subj[0]["confirmed"] is False
    assert [t["tag"] for t in subj[0]["region_tags"]] == ["coat"]


def test_existing_tags_not_duplicated(client, upload):
    fn = upload(seed=502)
    write_meta(client, fn, tags=["outdoor"])
    pc._apply_pipeline_result(media_path(fn), _analysis())
    names = [t.lstrip("?").lower() for t in read_meta(client, fn)["tags"]]
    assert names.count("outdoor") == 1


def test_subject_reuses_existing_person_box(client, upload):
    fn = upload(seed=503)
    write_meta(client, fn, regions=[box(region_name="jill", confirmed=True)])
    pc._apply_pipeline_result(media_path(fn), _analysis())
    persons = [r for r in read_meta(client, fn)["regions"] if r["class_name"] == "person"]
    assert len(persons) == 1, f"{len(persons)} person boxes after the pipeline ran"
    p = persons[0]
    # the hand-made box keeps its name, place and confirmation; the run adds what it lacked
    assert p["region_name"] == "jill" and p["confirmed"] is True and abs(p["cy"] - .5) < 1e-3
    assert p["region_description"] == "man in coat"
    assert [t["tag"] for t in p["region_tags"]] == ["coat"]


def test_running_twice_adds_no_boxes(client, upload):
    fn = upload(seed=505)
    a = _analysis(subjects=_analysis()["subjects"] + [
        {"label": "person", "box": {"cx": .15, "cy": .5, "w": .2, "h": .6}, "tags": [],
         "sub_boxes": [{"class_name": "hat", "cx": .15, "cy": .25, "w": .1, "h": .08}]}])
    pc._apply_pipeline_result(media_path(fn), a)
    n = len(read_meta(client, fn)["regions"])
    assert n == 3
    pc._apply_pipeline_result(media_path(fn), a)
    assert len(read_meta(client, fn)["regions"]) == n


def test_two_people_close_together_stay_two_boxes(client, upload):
    fn = upload(seed=506)
    write_meta(client, fn, regions=[box(cx=.45, w=.4)])
    pc._apply_pipeline_result(media_path(fn), _analysis(subjects=[
        {"label": "person", "box": {"cx": .45, "cy": .5, "w": .4, "h": .8}},
        {"label": "person", "box": {"cx": .5, "cy": .5, "w": .4, "h": .8}}]))
    assert len([r for r in read_meta(client, fn)["regions"] if r["class_name"] == "person"]) == 2


def test_route_requires_llm(client, upload, app, ungated):
    fn = upload(seed=504)
    saved = app.state.get("oai_endpoint")
    app.state["oai_endpoint"] = ""
    try:
        j = client.post("/api/run_pipeline", json={"filename": fn}).get_json()
        assert j["success"] is False and "LLM" in j["error"]
    finally:
        app.state["oai_endpoint"] = saved


def test_comic_panel_model_is_a_models_tab_choice(client, app):
    """The comic panel detector is a model pick (Models -> Comic panels: YOLO weights or
    the built-in contour method), not a free-text path in the module's settings."""
    caps = {c["id"]: c for c in client.get("/api/models").get_json()["capabilities"]}
    assert "detect.panels" in caps
    prov = {p["id"]: p for p in caps["detect.panels"]["providers"]}
    assert {"yolo-panels", "contour"} <= set(prov)
    assert [f["key"] for f in prov["yolo-panels"]["settings"]] == ["panel_model"]
    assert prov["contour"]["available"]
    fields = {f["key"] for f in client.get("/api/modules").get_json()["settings_fields"]}
    assert "panel_model" not in fields
    import numpy as np
    from modules.pipeline import pipeline_core as pc
    assert pc._run_panels(np.zeros((64, 64, 3), np.uint8)) == []      # contour: the callers' own CV path