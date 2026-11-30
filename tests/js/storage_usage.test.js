// Settings > Storage: the drive line is this app's bytes, the drive's size and its free
// space, from locales/en.json - nothing about other programs' files.
const { page, test, assert } = require("cim");

const GB = 1e9;
const STATUS = { success: true, run: { phase: "idle" }, tiers: [], media: { path: "media", files: 3, bytes: 40 * GB, parts: [] },
  usage: { total: 40 * GB, drive: { total: 126 * GB, used: 124 * GB, free: 2 * GB }, outside: 84 * GB, at: 1 } };

test("the drive line reads 'x used of y total, z free'", async () => {
  const b = page();
  b.api.on("/api/modules", { modules: [], settings_fields: [], settings_tabs: [], missing_pip: [] });
  b.api.on("/api/user/settings", { success: true, fields: [] });
  b.api.on("/api/tiers", { config: { enabled: false, tiers: [] } });
  b.api.on("/api/tiers/status", STATUS);
  await b.tick(20);
  b.run(`CIMAuth.user = {username: "u", is_admin: true, features: {}};`);
  await b.run(`openSettings('storage')`);
  await b.tick(40);
  const text = b.document.getElementById("tiers_status").textContent.replace(/\s+/g, " ");
  assert.match(text, /40 GB used of 126 GB total, 2\.00 GB free/);
  assert.doesNotMatch(text, /isn't this app|other programs/);
  assert.match(b.run(`_t('storage.usage.drive')`), /\{used\} used of \{total\} total, \{free\} free/);
  b.run(`stopTiersPoll()`);
});
