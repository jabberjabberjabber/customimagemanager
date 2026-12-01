// Split a person (undo a wrong merge): the dialog shows the server's look-alike groups,
// which group keeps the person, a name for the others, and splits only on the button.
const { page, test, assert } = require("cim");

test("split dialog: groups shown, keep + names sent, and the number of groups re-asks", async () => {
  const b = page({ modules: ["people"] });
  b.run(`_faceClusters = [{ id: 9, name: "Ann", count: 10, faces: [{ id: 1, rel: "a.jxl", cx: .5, cy: .5, w: .2, h: .2 }] }];`);
  if (!b.document.getElementById("faces_status")) {
    const s = b.document.createElement("div"); s.id = "faces_status"; b.document.body.appendChild(s);
  }
  const face = (id) => ({ id, rel: "a.jxl", cx: .5, cy: .5, w: .2, h: .2 });
  b.api.on("POST /api/faces/regroup", (c) => c.body.groups
    ? { success: true, made: [{ cluster_id: 50, count: 4, name: "Bob" }] }
    : { success: true, groups: [{ ids: [1, 2, 3, 4, 5, 6], count: 6, names: { Ann: 6 }, faces: [face(1)] },
                                { ids: [7, 8, 9, 10], count: 4, names: { Ann: 4 }, faces: [face(7)] }] });
  await b.run("regroupPerson(9)");
  await b.tick(20);
  const dlg = b.document.getElementById("merge_dialog");
  assert.equal(dlg.querySelectorAll("[data-group]").length, 2);
  assert.equal(b.api.find("/api/faces/regroup", "POST").length, 1);
  // keep the second group as Ann, name the first Bob
  dlg.querySelector('input[name=regroup_keep][value="1"]').checked = true;
  dlg.querySelector('input[name=regroup_keep][value="1"]').dispatchEvent(new b.window.Event("change"));
  dlg.querySelector('[data-group-name="0"]').value = "Bob";
  dlg.querySelector("[data-rg-go]").click();
  await b.tick(20);
  const call = b.api.last("/api/faces/regroup", "POST");
  assert.deepEqual(call.body, { cluster_id: 9, groups: [[1, 2, 3, 4, 5, 6], [7, 8, 9, 10]], keep: 1, names: { 0: "Bob" } });
  assert.ok(!b.document.getElementById("merge_dialog"));
});

test("asking for a number of groups re-runs the grouping", async () => {
  const b = page({ modules: ["people"] });
  b.run(`_faceClusters = [{ id: 9, name: "", count: 3, faces: [] }];`);
  b.api.on("POST /api/faces/regroup", { success: true, groups: [{ ids: [1, 2, 3], count: 3, names: {}, faces: [] }] });
  await b.run("regroupPerson(9)");
  await b.tick(20);
  const dlg = b.document.getElementById("merge_dialog");
  assert.ok(!dlg.querySelector("[data-rg-go]"), "one group: nothing to split");
  const k = dlg.querySelector("#regroup_k");
  k.value = "3"; k.dispatchEvent(new b.window.Event("change"));
  await b.tick(20);
  assert.equal(b.api.last("/api/faces/regroup", "POST").body.k, 3);
});
