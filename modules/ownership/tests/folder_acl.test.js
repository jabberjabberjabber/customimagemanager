// The Owner tab edits a folder's permissions without a file open: the gallery's
// folder by default, any folder by path, or via the gallery's "Folder permissions".
const { page, test, assert, skipUnless } = require("cim");
const skip = skipUnless("ownership");
const aclCalls = b => b.api.find("/api/acl", "GET").filter(c => c.path === "/api/acl");
// the "On disk" box: host ACLs off
const diskOff = b => b.api.on("/api/acl/disk", { success: true, status: { active: false, ldap: false, reason: "off" } });

test("with no file open the Owner tab shows the gallery folder, and another folder by path", { skip }, async () => {
  const b = page({ modules: ["ownership"] });
  diskOff(b);
  await b.tick(200);                       // the module registers its tab once the page is up
  assert.deepEqual(b.errors, []);
  b.run("currentFolder = 'trips/2026'; allFolders = [{path: 'trips/2026', count: 3}, {path: 'music/a', count: 1}];");
  b.window.setControlsTab("owner");
  await b.tick(30);
  const q = aclCalls(b).pop();
  assert.ok(q, "asked /api/acl");
  assert.equal(q.query.kind, "dir");
  assert.equal(q.query.path, "trips/2026");
  const pane = b.document.getElementById("acl_pane");
  const sel = pane.querySelector("#acl_target");
  assert.ok(sel, "rendered");
  assert.equal(sel.value, "dir:trips/2026");
  const opts = [...pane.querySelectorAll("#acl_folder_list option")].map(o => o.value);
  for (const p of ["trips", "trips/2026", "music", "music/a"]) assert.ok(opts.includes(p), p);
  pane.querySelector("#acl_folder_pick").value = "/music/a/";
  pane.querySelector("#acl_folder_go").click();
  await b.tick(30);
  const q2 = aclCalls(b).pop();
  assert.equal(q2.query.path, "music/a");
  assert.equal(pane.querySelector("#acl_target").value, "dir:music/a");
});

test("CIMAcl.openFolder opens the Owner tab on a folder even with a file open", { skip }, async () => {
  const b = page({ modules: ["ownership"] });
  diskOff(b);
  await b.tick(200);                       // the module registers its tab once the page is up
  b.run("window.currentFile = 'x/y/pic.jpg';");
  b.window.CIMAcl.openFolder("books");
  await b.tick(30);
  const q = aclCalls(b).pop();
  assert.equal(q.query.kind, "dir");
  assert.equal(q.query.path, "books");
  assert.ok(!b.document.getElementById("controls_pane_owner").classList.contains("hidden"));
});
