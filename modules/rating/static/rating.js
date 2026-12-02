/* Rating module front-end.
 *
 * Owns the rating ACTIONS and buttons. The small display primitives
 * (starBadge, renderStars, updateTileStar) stay in core globals.js and just
 * render whatever rating data the backend enricher attaches - they no-op when
 * the module is off. This file provides:
 *   - window.ratingSet: the write called by the core star control;
 *   - bulkRate: rate the current selection (gallery bulk bar);
 *   - iqaScan: rate the whole library (review pane button);
 *   - injected buttons in the gallery bulk area and the review pane. */
(function () {
  /** @brief This module's UI text (modules/rating/locales, under "rating.ui."); H escapes it. */
  const T = (k, p) => _t("rating.ui." + k, p);
  const H = (k, p) => String(T(k, p)).replace(/[&<>"']/g, c =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  // Per-file state lives HERE, filled from meta.iqa_score / meta.iqa_manual by
  // the core file-meta hook on every selectFile - never in core globals (a
  // top-level `let` in globals.js is not window.X, which is how the old shared
  // `window.currentIqa` ended up showing one rating on every image).
  let iqa = null, manual = false;
  if (window.registerFileMetaHook) registerFileMetaHook((meta) => {
    iqa = (meta && meta.iqa_score !== undefined) ? meta.iqa_score : null;
    manual = !!(meta && meta.iqa_manual);
    renderStars();
  });

  // -- star display primitives (moved from core globals.js) ---------------------
  /** @brief Compact star badge for a gallery tile. Kept a simple display fn so the core
   *  tile template can call it (guarded) - it renders whatever iqa_score the
   *  rating enricher attached, and returns '' when the module is off.
   *  Tile badge. Takes the gallery row (or a bare number): a manual rating
   *  wins over the IQA estimate - the enricher's effective_rating - and is
   *  marked so the two are told apart at a glance.
   */
  window.starBadge = function (item) {
    let score, manual = false;
    if (item !== null && typeof item === "object") {
      manual = !!item.rating_user;
      score = item.effective_rating !== undefined && item.effective_rating !== null
        ? item.effective_rating : item.iqa_score;
    } else {
      score = item;
    }
    if (score === null || score === undefined) return "";
    const full = Math.floor(score), half = (score - full) >= 0.5;
    let s = "★".repeat(full) + (half ? "½" : "");
    if (!s) s = "|";
    const title = manual ? H("yours", { score }) : H("estimated", { score });
    return `<span class="iqa-stars${manual ? " iqa-stars-manual" : ""}" title="${title}">${s}</span>`;
  };

  /** @brief Interactive 0..5 star control in the per-image controls pane. */
  window.renderStars = function () {
    const el = document.getElementById("meta_stars"); if (!el) return;
    const score = iqa;
    let html = "";
    for (let i = 1; i <= 5; i++) {
      const on = (score !== null && score !== undefined && score >= i - 0.001);
      const halfOn = (score !== null && score !== undefined && !on && score >= i - 0.5);
      html += `<span class="star ${on ? "on" : ""}" data-v="${i}" onclick="setStars(${i})" ` +
        `title="${H(i > 1 ? "stars" : "star", { n: i })}">${on ? "★" : (halfOn ? "⯨" : "☆")}</span>`;
    }
    el.innerHTML = html;
    const badge = document.getElementById("iqa_manual_badge");
    if (badge) badge.classList.toggle("hidden", !manual);
    const hint = document.getElementById("iqa_brisque_hint");
    if (hint) hint.textContent = (score === null || score === undefined) ? "unscored" : `${score}/5`;
  };

  window.setStars = async function (v) {
    if (!window.currentFile) return;
    iqa = v; manual = true; renderStars();
    if (window.ratingSet) await window.ratingSet(window.currentFile, v);
    updateTileStar(window.currentFile, v);
  };
  window.clearStars = async function () {
    if (!window.currentFile) return;
    iqa = null; manual = false; renderStars();
    if (window.ratingSet) await window.ratingSet(window.currentFile, null);
    updateTileStar(window.currentFile, null);
  };
  /** @brief After a manual set/clear: the tile shows the new effective value now
   *  (manual until cleared; after a clear the IQA estimate returns on reload).
   */
  window.updateTileStar = function (fn, score, manual) {
    const tile = document.getElementById("t_" + fn.replace(/[^a-zA-Z0-9]/g, "_"));
    if (!tile) return;
    tile.querySelector(".iqa-stars")?.remove();
    if (score !== null && score !== undefined) {
      const tmp = document.createElement("div");
      tmp.innerHTML = starBadge({ effective_rating: score, rating_user: manual !== false });
      const node = tmp.firstElementChild; if (node) tile.appendChild(node);
    }
  };

  /** @brief Score THIS image now (per-image button in the AI tools area). */
  window.rateThis = async function () {
    if (!window.currentFile) { alert(T("select_first")); return; }
    const btn = document.getElementById("btn_rate_this"); const og = btn ? btn.innerText : "";
    if (btn) { btn.innerText = "★ ..."; btn.disabled = true; }
    try {
      const d = await fetch("/api/iqa_scan", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ filenames: [window.currentFile], force: true }),
      }).then((r) => r.json());
      if (d.success) { if (window.selectFile) selectFile(window.currentFile); }
      else alert(T("rate_failed", { error: d.error || "" }));
    } catch (e) { alert(T("rate_network")); }
    if (btn) { btn.innerText = og; btn.disabled = false; }
  };

  /** @brief Write a single user rating. Called by core setStars/clearStars. */
  window.ratingSet = async function (filename, stars) {
    try {
      await fetch("/api/iqa_set", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ filename, stars }),
      }).then((r) => r.json());
    } catch (e) { /* non-fatal: the star UI already updated optimistically */ }
  };

  /** @brief Rate the whole library. */
  async function iqaScan(scope) {
    const tgt = document.querySelector(".rating-scan-btn");
    const orig = tgt ? tgt.innerHTML : "";
    if (tgt) { tgt.disabled = true; tgt.innerHTML = H("rating"); }
    try {
      const d = await fetch("/api/iqa_scan", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({}),
      }).then((r) => r.json());
      if (!d.success) { alert(T("scan_failed", { error: d.error || "" })); }
      else {
        const note = d.note ? " " + d.note : "";
        const st = document.getElementById("status_text");
        if (st) st.innerText = T("scored", { scored: d.scored, total: d.total }) + note;
        loadGallery();
        if (window.currentFile) selectFile(window.currentFile);
      }
    } catch (e) { alert(T("scan_network")); }
    finally { document.querySelectorAll(".rating-scan-btn").forEach((b) => { b.disabled = false; b.innerHTML = orig; }); }
  }
  window.iqaScan = iqaScan;

  /** @brief Rate the current selection. */
  async function bulkRate() {
    const files = [...(selectedFiles || [])];
    if (!files.length) return;
    const btn = document.querySelector(".rating-bulk-btn");
    const orig = btn ? btn.innerHTML : ""; if (btn) { btn.disabled = true; btn.innerHTML = H("rating"); }
    try {
      const d = await fetch("/api/iqa_scan", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ filenames: files }),
      }).then((r) => r.json());
      if (!d.success) { alert(T("bulk_failed", { error: d.error || "" })); }
      else {
        const note = d.note ? " " + d.note : "";
        const st = document.getElementById("status_text");
        if (st) st.innerText = T("scored", { scored: d.scored, total: d.total }) + note;
        loadGallery();
        if (window.currentFile && files.includes(window.currentFile)) selectFile(window.currentFile);
      }
    } catch (e) { alert(T("bulk_network")); }
    finally { document.querySelectorAll(".rating-bulk-btn").forEach((b) => { b.disabled = false; b.innerHTML = orig; }); }
  }
  window.bulkRate = bulkRate;

  /** @brief Inject buttons into the general extension areas. */
  function buildButtons() {
    if (!window.registerControlButton) return;
    // Per-image quality control + score-this button, in the AI tools area.
    registerControlButton("ai_tools",
      '<div data-feature="ai.iqa" class="w-full">' +
      '<div class="flex justify-between items-center mb-1">' +
      '<label class="text-[10px] font-bold text-gray-400 uppercase tracking-wider">' + H("quality") + '</label>' +
      '<span id="iqa_manual_badge" class="hidden text-[9px] text-amber-400 uppercase font-bold">' + H("manual") + '</span>' +
      '</div>' +
      '<div class="flex items-center gap-2">' +
      '<div id="meta_stars" class="flex items-center gap-0.5 text-xl leading-none select-none"></div>' +
      cimButton({label: T("clear"), onclick: "clearStars()", title: T("clear_tip"), variant: "neutral", size: "xs"}) +
      cimButton({label: "★ " + T("rate"), onclick: "rateThis()", id: "btn_rate_this", title: T("rate_tip"),
                 variant: "ok", size: "xs"}) +
      '<span id="iqa_brisque_hint" class="text-[10px] text-gray-500"></span>' +
      '</div></div>');
    registerControlButton("gallery_bulk", {label: "★ " + T("rate_selected"), onclick: "bulkRate()", feature: "ai.iqa",
      variant: "ok", cls: "rating-bulk-btn",
      title: T("rate_selected_tip")});
    registerControlButton("review_actions", {label: T("rate_library"), onclick: "iqaScan('library')", feature: "ai.iqa",
      variant: "ok", cls: "rating-scan-btn",
      title: T("rate_library_tip")});
  }
  if (document.readyState === "loading")
    window.addEventListener("DOMContentLoaded", buildButtons);
  else buildButtons();
})();
