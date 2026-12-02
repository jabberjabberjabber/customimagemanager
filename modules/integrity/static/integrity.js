/* integrity.js - the Integrity checks settings tab (modules/integrity).
 * The setting fields render themselves; this adds the pass progress, the media walk
 * (files adopted from disk), the open issue counts, "Check everything now" and a link to
 * the Database backups tab for a DB-level restore. The issues themselves, with their
 * fixes and bulk actions, are listed in the Review tab ("Library issues", health.js). */
(function () {
  "use strict";
  const TAB = "integrity";
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  /** @brief This module's text (modules/integrity/locales, under "integrity."). */
  const T = (k, p) => _t("integrity." + k, p);
  const when = (t) => (t ? new Date(t * 1000).toLocaleString() : T("status.never"));

  /** @brief A button through the core's cimButton, with a plain fallback. */
  function btn(o) {
    if (typeof cimButton === "function") return cimButton(Object.assign({ size: "sm" }, o));
    const attrs = Object.entries(o.attrs || {}).map(([k, v]) => " " + k + '="' + esc(v) + '"').join("");
    return '<button type="button"' + (o.id ? ' id="' + esc(o.id) + '"' : "") + attrs +
      ' class="px-2 py-1 rounded bg-gray-700 text-xs">' + esc(o.label) + "</button>";
  }

  /** @brief POST JSON; the parsed body (an error body on failure). */
  async function post(url, body) {
    try {
      const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" },
                                   body: JSON.stringify(body || {}) });
      return await r.json();
    } catch (e) {
      return { success: false, error: String(e) };
    }
  }

  /** @brief Append the tools box to the tab's pane once; returns it. */
  function build() {
    const pane = $("settings_pane_module_" + TAB);
    if (!pane) return null;
    let box = $("ig_tools");
    if (box) return box;
    box = document.createElement("div");
    box.id = "ig_tools";
    box.className = "mt-4 border-t border-gray-700 pt-3 text-sm";
    box.setAttribute("data-feature", "settings." + TAB);
    box.innerHTML =
      '<div class="flex flex-wrap items-center gap-2 mb-2">' +
      btn({ id: "ig_all", label: T("check.all"), variant: "primary", title: T("check.all_title") }) +
      btn({ id: "ig_review", label: T("status.show_review"), variant: "neutral",
            title: T("status.show_review_title"), attrs: { "data-gate-keep": "1" } }) +
      btn({ id: "ig_backups", label: T("status.backups"), variant: "neutral",
            title: T("status.backups_title"), attrs: { "data-gate-keep": "1" } }) +
      '<span id="ig_msg" class="text-xs text-gray-400"></span></div>' +
      '<div id="ig_status" class="text-xs text-gray-300 mb-2"></div>';
    pane.appendChild(box);
    $("ig_all").addEventListener("click", checkAll);
    $("ig_review").addEventListener("click", () => {
      if (window.closeSettings) window.closeSettings();
      if (typeof setPane === "function") setPane("review");
    });
    $("ig_backups").addEventListener("click", () => {
      if (window.settingsTab) window.settingsTab("module_backup");
      document.dispatchEvent(new CustomEvent("module-settings-tab", { detail: "backup" }));
    });
    return box;
  }

  /** @brief Show a short message next to the buttons. */
  function msg(t) { const m = $("ig_msg"); if (m) m.textContent = t; }

  /** @brief One pass's progress line. */
  function passLine(name, p, total) {
    if (!p) return "";
    const prog = p.in_cycle ? T("status.running", { done: p.done || 0, total })
                            : T("status.last_finished", { when: when(p.finished) });
    return "<div>" + esc(name) + ": " + esc(prog) + "</div>";
  }

  /** @brief Render the status from GET /api/integrity/issues. */
  function render(d) {
    const st = $("ig_status");
    if (!st || !d) return;
    const s = d.status || {};
    const open = (d.categories || []).filter((g) => g.open)
      .map((g) => T("status.group_count", { label: T("category." + g.key + ".label"), n: g.open })).join(", ") || T("status.none");
    st.innerHTML = passLine(T("status.quick"), s.cheap, s.files) + passLine(T("status.deep"), s.deep, s.files) +
      "<div>" + esc(T("status.open_issues", { list: open })) + "</div>" + walkLine(s.walk) +
      (s.tier_moving ? '<div class="text-gray-500">' + esc(T("status.tier_moving")) + "</div>" : "");
    const bb = $("ig_backups");
    if (bb) bb.classList.toggle("hidden", !document.querySelector('[data-settings-tab="module_backup"]'));
    if (window.CIMFeatures) CIMFeatures.apply($("ig_tools"));
  }

  /** @brief The media walk's line: files adopted from disk, the last walk's counts. */
  function walkLine(w) {
    if (!w) return "";
    const last = w.last || {};
    const state = w.in_cycle ? (w.dir ? T("status.walk_running_in", { dir: w.dir }) : T("status.walk_running"))
                             : T("status.last_finished", { when: when(last.finished) });
    let t = T("status.walk", { state, total: w.adopted_total || 0, last: last.adopted || 0 }) +
      (w.auto_purge ? T("status.auto_purged", { n: w.auto_purged_total || 0 }) : T("status.auto_purge_off"));
    const recent = (w.recent_adopted || []).slice(-5);
    if (recent.length) t += T("status.recent", { list: recent.join(", ") });
    return "<div>" + esc(t) + "</div>";
  }

  /** @brief Reload the tab's data. */
  async function refresh() {
    try {
      const r = await fetch("/api/integrity/issues");
      if (!r.ok) return;
      render(await r.json());
    } catch (e) { /* pane closed or offline */ }
  }

  /** @brief "Check everything now". */
  async function checkAll() {
    const d = await post("/api/integrity/recheck", {});
    msg(d.success ? T("check.started") : _t("errors.failed_with", { error: d.error || "" }));
    refresh();
  }

  document.addEventListener("module-settings-tab", (ev) => {
    if (ev.detail !== TAB) return;
    if (build()) refresh();
  });
})();
