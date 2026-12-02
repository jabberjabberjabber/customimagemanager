/* public_library.js - Publish and Arrange now (modules/public_library).
 *
 * "Publish" in the gallery bulk bar (admins) moves the selected private movies, episodes,
 * tracks and books into the public section of the same kind, in the Plex / Jellyfin
 * layout. "Arrange now" under Settings > Media > Libraries re-arranges what is already
 * in the public sections (new files there are arranged on their own). */
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const T = (k, p) => _t("public_library.ui." + k, p);
  const esc = (s) => (window._esc ? _esc(s) : String(s ?? ""));
  const toast = (m) => { if (typeof showToast === "function") showToast(m); else alert(m); };

  async function post(url, body) {
    const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" },
                                 body: JSON.stringify(body || {}) });
    return r.json().catch(() => ({ success: false, error: "HTTP " + r.status }));
  }

  /** @brief Publish the gallery selection. */
  async function publishSelected() {
    const files = [...(window.selectedFiles || [])];
    if (!files.length) { toast(_t("errors.nothing_selected")); return; }
    if (!confirm(T("publish_confirm", { n: files.length }))) return;
    const d = await post("/api/public_library/publish", { filenames: files });
    if (!d.success) { toast(d.error || T("publish_failed")); return; }
    const sk = (d.skipped || []).length;
    toast(T("published", { n: d.moved }) + (d.carried ? T("carried", { n: d.carried }) : "") +
          (sk ? T("skipped", { n: sk, why: d.skipped[0][1] }) : "") + ".");
    if (window.selectedFiles) window.selectedFiles.clear();
    if (typeof loadGallery === "function") loadGallery();
  }

  /** @brief "Arrange now" under the Libraries setting. */
  function mountArrange() {
    const box = $("module_settings_fields_media_libraries");
    if (!box || $("pl_arrange")) return;
    const row = document.createElement("div");
    row.className = "flex items-center gap-2 mt-1 text-xs";
    row.setAttribute("data-feature", "library.publish");
    row.innerHTML = '<button type="button" id="pl_arrange" class="px-2 py-0.5 rounded bg-gray-700 hover:bg-gray-600" ' +
      `title="${esc(T("arrange_title"))}">` +
      esc(T("arrange")) + "</button><span id=\"pl_msg\" class=\"text-gray-400\"></span>";
    box.parentNode.appendChild(row);
    $("pl_arrange").addEventListener("click", async () => {
      const d = await post("/api/public_library/arrange", {});
      $("pl_msg").textContent = d.success ? T("arranging") : (d.error || _t("errors.failed"));
    });
    if (window.CIMFeatures) CIMFeatures.apply(row);
  }

  function register() {
    if (window.registerControlButton) {
      registerControlButton("gallery_bulk", { label: T("publish"), onclick: "publicLibraryPublish()",
        feature: "library.publish", variant: "neutral",
        title: T("publish_title") });
    }
  }
  window.publicLibraryPublish = publishSelected;
  document.addEventListener("module-settings-tab", () => setTimeout(mountArrange, 0));
  document.addEventListener("click", (ev) => {
    if (ev.target.closest && ev.target.closest('[data-settings-tab="media"]')) setTimeout(mountArrange, 0);
  });
  if (document.readyState === "loading") window.addEventListener("DOMContentLoaded", register);
  else register();
})();