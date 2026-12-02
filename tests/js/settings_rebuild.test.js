// Settings modal: opening it again rebuilds the module fields, but whatever a module
// rendered into a field mount itself (the pipeline graph editor) stays, and no field
// is drawn twice.
const { page, test, assert } = require("cim");

const MODULES = { modules: [], missing_pip: [],
  settings_tabs: [{ id: "pipeline", label: "Pipeline", icon: "", admin_only: true, group: "modules",
                    feature: "settings.pipeline", module_id: "pipeline" }],
  settings_fields: [
    { key: "pipe_knob", label: "Knob", kind: "number", pane: "pipeline", value: 1, module_id: "pipeline" },
    { key: "gpu_max_jobs", label: "GPU jobs", kind: "number", pane: "general", section: "system", value: 0, module_id: "threading" }] };

test("reopening Settings keeps module-rendered UI and doesn't duplicate fields", async () => {
  const b = page();
  b.api.on("/api/modules", MODULES);
  b.api.on("/api/user/settings", { success: true, fields: [] });
  await b.tick(20);
  b.run(`CIMAuth.user = {username: "u", is_admin: true, features: {}};`);
  await b.run(`openSettings('general')`);
  await b.tick(30);
  const mount = b.document.getElementById("module_settings_fields_pipeline");
  assert.ok(mount, "the module tab's field mount exists");
  const editor = b.document.createElement("div");
  editor.id = "my_module_editor";
  mount.prepend(editor);                       // what pipeline_graph.js does with its canvas
  for (let i = 0; i < 2; i++) {
    await b.run(`closeSettings()`);
    await b.run(`openSettings('general')`);
    await b.tick(30);
  }
  assert.ok(b.document.getElementById("my_module_editor"), "module UI survived two reopenings");
  assert.equal(b.document.querySelectorAll('[data-settings-field="pipe_knob"]').length, 1);
  assert.equal(b.document.querySelectorAll('[data-settings-field="gpu_max_jobs"]').length, 1);
});
test("Modules tab: an unsaved module setting survives selecting another module and coming back", async () => {
  const b = page();
  const mods = [{ id: "library_pipeline", name: "Library pipeline", enabled: true, description: "" },
                { id: "map", name: "Map", enabled: true, description: "" }];
  b.api.on("/api/modules", { modules: mods, missing_pip: [], settings_tabs: [], settings_fields: [
    { key: "library_pipeline_allow_moves", label: "Allow moving files into folders", kind: "toggle",
      pane: "module", value: false, module_id: "library_pipeline" }] });
  b.api.on("/api/user/settings", { success: true, fields: [] });
  b.api.on("POST /api/modules/toggle", { success: true, modules: mods });
  await b.tick(20);
  b.run(`CIMAuth.user = {username: "u", is_admin: true, features: {}};`);
  await b.run(`openSettings('modules')`);
  await b.tick(30);
  b.run(`renderModules(${JSON.stringify(mods)}); selectModule("library_pipeline")`);
  const box = () => b.document.querySelector('#module_detail_settings input[type=checkbox]');
  assert.ok(box(), "the module's toggle is drawn");
  box().checked = true;
  box().dispatchEvent(new b.window.Event("change"));
  b.run(`selectModule("map")`);
  b.run(`selectModule("library_pipeline")`);
  assert.equal(box().checked, true, "the unsaved change is still shown");
  // switching a module on / off redraws the list and the open module too
  await b.run(`toggleModule("map", false)`);
  await b.tick(10);
  assert.equal(box().checked, true);
});
test("rows setting: a row is kept with its optional columns left empty", async () => {
  const b = page();
  const mods = [{ id: "music", name: "Music", enabled: true, description: "" }];
  b.api.on("/api/modules", { modules: mods, missing_pip: [], settings_tabs: [], settings_fields: [
    { key: "music_radio_seasons", label: "Radio: seasons", kind: "rows", pane: "module", value: [],
      module_id: "music", columns: [{ key: "name" }, { key: "terms" },
                                    { key: "start", optional: true }, { key: "end", optional: true }] }] });
  b.api.on("/api/user/settings", { success: true, fields: [] });
  b.api.on("POST /api/settings", { success: true });
  await b.tick(20);
  b.run(`CIMAuth.user = {username: "u", is_admin: true, features: {}};`);
  await b.run(`openSettings('modules')`);
  await b.tick(30);
  b.run(`renderModules(${JSON.stringify(mods)}); selectModule("music")`);
  const box = b.document.querySelector("#module_detail_settings .settings-rows");
  [...box.querySelectorAll("button")].pop().click();           // + Add
  const ins = [...box.querySelectorAll(".settings-row input")];
  const type = (col, v) => { const i = ins.find(x => x.dataset.col === col); i.value = v; i.dispatchEvent(new b.window.Event("input")); };
  type("name", "Winter");
  assert.equal(b.run(`selectModule("music"); document.querySelectorAll("#module_detail_settings .settings-row").length`), 0,
               "a row without its required words isn't kept");
  const box2 = b.document.querySelector("#module_detail_settings .settings-rows");
  [...box2.querySelectorAll("button")].pop().click();
  const ins2 = [...box2.querySelectorAll(".settings-row input")];
  for (const [col, v] of [["name", "Winter"], ["terms", "snow"]]) {
    const i = ins2.find(x => x.dataset.col === col); i.value = v; i.dispatchEvent(new b.window.Event("input"));
  }
  b.run(`selectModule("music")`);
  const kept = [...b.document.querySelectorAll("#module_detail_settings .settings-row input")].map(i => i.value);
  assert.deepEqual(kept.slice(0, 2), ["Winter", "snow"], "kept with no dates");
});
