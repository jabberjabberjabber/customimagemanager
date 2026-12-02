// Radio seasons: the picker lists the normal radio and each season; picking one asks
// the server for that season's radio.
const { page, test, assert, skipUnless } = require("cim");
const skip = skipUnless("music");

test("season picker: lists seasons and the next round asks for the picked one", { skip }, async () => {
  const b = page({ modules: ["music"] });
  assert.deepEqual(b.errors, []);
  b.api.on("/api/music/albums", { success: true, albums: [] });
  b.api.on("/api/music/radio/seasons", { success: true, seasons: [
    { id: "christmas", name: "Christmas", start: "11-24", end: "12-31", on: true, songs: 12 },
    { id: "winter", name: "Winter", start: "12-01", end: "02-28", on: false, songs: 3 }] });
  b.api.on("POST /api/music/radio/next", { success: true, songs: [{ rel_path: "m/a.mp3", title: "A" }],
    info: { round: 1, tracks: 1, hours: 0.1, season: "Winter" } });
  await b.window.musicRadioSeasons();
  const sel = b.document.getElementById("radio_season");
  assert.ok(sel, "the picker is in the pane");
  const opts = [...sel.options];
  assert.deepEqual(opts.map(o => o.value), ["", "christmas", "winter"]);
  assert.match(opts[1].textContent, /Christmas.*12.*in season/);
  assert.doesNotMatch(opts[2].textContent, /in season/);
  b.window.musicRadioSeasonPick("winter");
  b.run(`toggleRadio()`);
  await b.tick(30);
  assert.equal(b.api.last("/api/music/radio/next", "POST").body.season, "winter");
  b.run(`toggleRadio()`);                                 // off
  b.window.musicRadioSeasonPick("");
  b.run(`toggleRadio()`);
  await b.tick(30);
  assert.equal(b.api.last("/api/music/radio/next", "POST").body.season, undefined);
});
