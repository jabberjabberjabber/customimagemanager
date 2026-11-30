"""! @file
@brief Translations: locales/<lang>.json for the app, modules/<id>/locales/<lang>.json per
module (read under "<id>."), English as the fallback, and the strings reaching the page,
the Modules tab and the settings payloads.
    ./run_tests.sh tests/test_i18n.py
"""
import glob
import json
import os

import i18n
from modules import registry

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def test_catalog_merges_modules_and_falls_back_to_english(tmp_path):
    _write(tmp_path / "core" / "en.json", {"_language": "English", "a": {"b": "Hi {name}"}, "only_en": "x"})
    _write(tmp_path / "core" / "de.json", {"_language": "Deutsch", "a": {"b": "Hallo {name}"}})
    _write(tmp_path / "mod" / "locales" / "en.json", {"module": {"name": "Mod"}})
    _write(tmp_path / "mod" / "locales" / "de.json", {"module": {"name": "Modul"}})
    c = i18n.Catalog(str(tmp_path / "core"))
    c.add_module("mod", str(tmp_path / "mod"))
    assert c.t("a.b", "de", name="Ana") == "Hallo Ana"
    assert c.t("only_en", "de") == "x"                      # missing in de -> English
    assert c.t("mod.module.name", "de") == "Modul"
    assert c.t("nope", "de") == "nope" and c.t("nope", "de", "Fallback") == "Fallback"
    assert c.t("a.b", "../etc") == "Hi {name}"              # not a language code -> English
    assert [x["code"] for x in c.languages()] == ["en", "de"]
    assert c.languages()[1]["name"] == "Deutsch"
    assert c.best_match(["de-AT", "en"]) == "de" and c.best_match(["fr"]) == "en"


def test_every_catalog_is_valid_json():
    for p in glob.glob(os.path.join(ROOT, "locales", "*.json")) + \
             glob.glob(os.path.join(ROOT, "modules", "*", "locales", "*.json")):
        with open(p, encoding="utf-8") as f:
            assert isinstance(json.load(f), dict), p


def test_every_module_has_an_english_catalog():
    core_keys = set(json.load(open(os.path.join(ROOT, "locales", "en.json"), encoding="utf-8")))
    for mid, folder in registry.folders().items():
        path = os.path.join(folder, "locales", "en.json")
        assert os.path.exists(path), f"{mid}: no locales/en.json"
        cat = json.load(open(path, encoding="utf-8"))
        assert cat.get("module", {}).get("name"), f"{mid}: locales/en.json has no module.name"
        assert mid not in core_keys, f"module id {mid!r} clashes with a top-level key in locales/en.json"


def test_page_and_payloads_use_the_catalog(client, app, monkeypatch):
    html = client.get("/").get_data(as_text=True)
    assert "window.CIM_I18N=" in html and '"storage.usage.drive"' in html
    mods = {m["id"]: m for m in client.get("/api/modules").get_json()["modules"]}
    fav = json.load(open(os.path.join(ROOT, "modules", "favorites", "locales", "en.json"), encoding="utf-8"))
    assert mods["favorites"]["name"] == fav["module"]["name"]
    # a translation overrides the code's English
    strings = dict(app.catalog.strings("en"), **{"favorites.module.name": "Favoris",
                                                  "user_fields.language.label": "Langue"})
    monkeypatch.setitem(app.catalog._cache, "en", strings)
    mods = {m["id"]: m for m in client.get("/api/modules").get_json()["modules"]}
    assert mods["favorites"]["name"] == "Favoris"
    fields = {f["key"]: f for f in client.get("/api/user/settings").get_json()["fields"]}
    assert fields["language"]["label"] == "Langue"
    assert {"value": "en", "label": "English"} in fields["language"]["options"]


def _flat_keys(d, prefix=""):
    out = set()
    for k, v in d.items():
        if isinstance(v, dict):
            out |= _flat_keys(v, f"{prefix}{k}.")
        else:
            out.add(prefix + k)
    return out


def test_every_key_the_app_uses_is_in_its_catalog():
    """_t('k') / _tn('k', n) in static/*.js, t('k') in templates and _tr("k") in manager.py
    name keys of locales/en.json."""
    import re
    have = _flat_keys(json.load(open(os.path.join(ROOT, "locales", "en.json"), encoding="utf-8")))
    missing = []
    files = glob.glob(os.path.join(ROOT, "static", "*.js")) + glob.glob(os.path.join(ROOT, "templates", "**", "*.html"), recursive=True) \
        + [os.path.join(ROOT, "manager.py")]
    for p in files:
        src = open(p, encoding="utf-8").read()
        for fn, key in re.findall(r"\b(_tn|_tr|_t|t)\(\s*['\"]([\w.]+)['\"]", src):
            if key.endswith("."):
                continue                        # a prefix completed at runtime
            want = [key + ".one", key + ".other"] if fn == "_tn" else [key]
            missing += [f"{os.path.relpath(p, ROOT)}: {w}" for w in want if w not in have]
    assert not missing, "\n".join(sorted(set(missing)))
