// Lyrics in the player: the overlay shows the song's lines, lights the one being sung
// as the song plays, a click on a line seeks there; the Track tab shows them too and
// "Find lyrics" asks the server.
const { page, test, assert, skipUnless } = require("cim");
const skip = skipUnless("music");

const LYR = { success: true, source: "lrc", synced: true, text: "one\ntwo\nthree",
              lines: [{ t: 1, text: "one" }, { t: 5, text: "two" }, { t: 9, text: "three" }] };

test("player overlay: lines, the current one lit, click seeks", { skip }, async () => {
  const b = page({ modules: ["music"] });
  assert.deepEqual(b.errors, []);
  b.api.on("/api/music/lyrics", LYR);
  b.run(`musicQueue = [{ rel_path: "music/a/b/song.mp3", title: "Song" }]; musicQueueIdx = 0;`);
  await b.tick(50);
  b.window.musicLyricsToggle();
  await b.tick(30);
  const el = b.document.getElementById("mp_lyrics");
  assert.ok(el && !el.classList.contains("hidden"));
  const ps = [...el.querySelectorAll(".cim-lyric")];
  assert.deepEqual(ps.map(p => p.textContent), ["one", "two", "three"]);
  assert.equal(b.api.last("/api/music/lyrics").query.rel_path, "music/a/b/song.mp3");
  const a = b.document.getElementById("audio_el");
  Object.defineProperty(a, "currentTime", { value: 6, writable: true, configurable: true });
  a.dispatchEvent(new b.window.Event("timeupdate"));
  assert.ok(ps[1].classList.contains("text-white") && !ps[0].classList.contains("text-white"));
  ps[2].click();
  assert.ok(Math.abs(a.currentTime - 9.01) < 1e-6);
  b.window.musicLyricsToggle();
  assert.ok(el.classList.contains("hidden"));
  try { b.window.localStorage.removeItem("cim.music.lyrics"); } catch (e) { }
});

test("Track tab: shows the lyrics and Find lyrics asks the server", { skip }, async () => {
  const b = page({ modules: ["music"] });
  b.api.on("/api/music/lyrics", { success: true, source: "", synced: false, text: "", lines: [] });
  b.api.on("POST /api/music/lyrics/fetch", { ...LYR, result: "saved" });
  await b.tick(400);                          // the Track tab hook waits for music.js
  b.window.fillMusicEditor({ rel_path: "music/x.mp3", title: "X", tags: [] });
  await b.tick(30);
  assert.equal(b.document.getElementById("mt_lyrics").textContent, "No lyrics for this song.");
  b.window.musicLyricsFind(false);
  await b.tick(30);
  const call = b.api.last("/api/music/lyrics/fetch", "POST");
  assert.deepEqual(call.body, { rel_path: "music/x.mp3", force: false });
  assert.equal(b.document.getElementById("mt_lyrics_state").textContent, "Lyrics found and saved.");
  assert.equal(b.document.getElementById("mt_lyrics").textContent, "one\ntwo\nthree");
});
