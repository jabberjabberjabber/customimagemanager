/* Embedding module front-end.
 *
 * Owns the embedding ACTIONS and buttons. The small display primitives
 * (refreshEmbedStatus) stay in core and just render whatever embedding data
 * the backend provides - they no-op when the module is off. This file provides:
 *   - window.embedLibrary: the write called by the core embed button;
 *   - bulkEmbed: embed the current selection (gallery bulk bar);
 *   - injected buttons in the gallery bulk area and the review pane. */
(function () {
  const T = (k, p) => _t('embedding.ui.' + k, p);
  const esc = s => (window.escapeHtml ? escapeHtml(s) : String(s));
  // -- Embedding status display ------------------------------------------------
  let _embedBusy = false;

  async function refreshEmbedStatus() {
    try {
      const d = await fetch('/api/embed_status').then(r => r.json());
      const badge = document.getElementById('embed_backend_badge');
      if (badge) {
        badge.textContent = `${d.provider || '?'}: ${d.space || ''}` +
          T(d.text_search ? 'badge_text_search' : 'badge_no_text_search') +
          T('badge_embedded', { n: d.total || 0, total: d.images || 0 }) +
          (d.background ? T('badge_background') : '');
        badge.title = (d.note ? d.note + ' ' : '') + T('badge_title');
      }
    } catch (e) {}
  }

  /** @brief Embed the current selection. */
  async function bulkEmbed() {
    const files = [...(selectedFiles || [])];
    if (!files.length) return;
    const btn = document.querySelector('.embedding-bulk-btn');
    const orig = btn ? btn.innerHTML : "";
    if (btn) { btn.disabled = true; btn.innerHTML = esc(T('embedding')); }
    showToast(T('embedding_n', { n: files.length }));
    try {
      const d = await fetch('/api/embedding/bulk', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ filenames: files })
      }).then(r => r.json());
      if (!d.success) { alert(T('embed_failed', { error: d.error || '' })); }
      else {
        const ts = d.text_search ? T('ts_enabled') : '';
        showToast(T('embedded', { backend: d.backend, n: d.embedded_now, total: d.total_embeddings, ts }) +
                  (d.note ? ' ' + d.note : ''));
        if (window.currentFile && files.includes(window.currentFile)) selectFile(window.currentFile);
        loadGallery(); refreshReviewCount();
      }
    } catch (e) { alert(T('network_embedding')); }
    finally { document.querySelectorAll('.embedding-bulk-btn').forEach(b => { b.disabled = false; b.innerHTML = orig; }); }
  }
  window.bulkEmbed = bulkEmbed;

  /** @brief The editor's "Similar" button: rank the library against the current file.
   *  The backend dispatches on media kind (image/video -> image space, audio ->
   *  the music module's audio space); the grid shows what comes back.
   */
  async function findSimilarToCurrent(topK) {
    const fn = window.currentFile;
    if (!fn) { showToast(T('select_first')); return; }
    let d;
    try {
      d = await fetch('/api/embedding/similar', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ filename: fn, top_k: topK || 60 })
      }).then(r => r.json());
    } catch (e) { showToast(_t('errors.network_error')); return; }
    if (!d.success) { showToast(d.error || T('similar_failed')); return; }
    if (d.kind === 'audio' && typeof window.musicShowSimilar === 'function') {
      window.musicShowSimilar(fn, d.files || []);
      return;
    }
    const files = d.files || [];
    if (typeof totalFiles !== 'undefined') totalFiles = files.length;
    renderGallery(files);
    if (typeof updatePager === 'function') updatePager();
    showToast(files.length ? T('similar_n', { n: files.length }) : T('similar_none'));
  }
  window.findSimilarToCurrent = findSimilarToCurrent;

  // Export for use by review.js
  window.EmbeddingUI = { refreshEmbedStatus };

  // -- Library progress (side panel) ---------------------------------------------
  // A bar in the AI tools area: how many images have an embedding. Hidden once
  // the library is complete and the background sweep is off.
  async function refreshEmbedProgress() {
    if (document.hidden) return;
    let d;
    try { d = await fetch('/api/embedding/progress').then(r => r.ok ? r.json() : null); } catch (e) { return; }
    if (!d || !d.success) return;
    const fmt = n => Number(n || 0).toLocaleString();
    const pct = Math.floor(d.pct || 0);
    const state = !d.left ? `<span class="text-emerald-400">${esc(T('complete'))}</span>`
      : d.background ? `<span class="text-sky-400">${esc(T('running'))}</span>`
      : `<span class="text-gray-500">${esc(T('background_off'))}</span>`;
    document.querySelectorAll('.embedding-progress').forEach(el => {
      el.classList.toggle('hidden', !d.left && !d.background);
      el.title = T('space', { space: d.space }) +
        (d.background ? '' : '\n' + T('fill_rest'));
      el.innerHTML = `
        <div class="flex items-center justify-between gap-2 text-[11px]">
          <span class="text-gray-300 truncate">${esc(T('progress', { done: fmt(d.done), total: fmt(d.total), pct }))}</span>
          <span class="whitespace-nowrap">${state}</span>
        </div>
        <div class="h-1.5 bg-gray-700 rounded overflow-hidden">
          <div class="h-full ${d.left ? 'bg-sky-500' : 'bg-emerald-500'}" style="width:${pct}%"></div>
        </div>
        ${d.left || d.failed ? `<div class="text-[10px] text-gray-500">${d.left ? esc(T('left', { n: fmt(d.left) })) : ''}${d.left && d.failed ? ' | ' : ''}${d.failed ? `<span class="text-red-400" title="${esc(T('failed_title'))}">${esc(T('failed', { n: fmt(d.failed) }))}</span>` : ''}</div>` : ''}`;
    });
  }
  window.EmbeddingUI.refreshEmbedProgress = refreshEmbedProgress;

  /** @brief Inject buttons into the general extension areas. */
  function buildButtons() {
    if (!window.registerControlButton) return;
    registerControlButton("ai_tools", '<div class="embedding-progress hidden space-y-0.5" data-feature="tab.review"></div>');
    refreshEmbedProgress();
    setInterval(refreshEmbedProgress, 10000);
    // Per-image embed button in the AI tools area (optional, for future use)
    // registerControlButton("ai_tools", ...);

    // Gallery bulk actions: "Embed selected" button
    registerControlButton("gallery_bulk", {label: T('embed_selected'), onclick: "bulkEmbed()", feature: "ai.embedding",
      variant: "secondary", cls: "embedding-bulk-btn",
      title: T('embed_selected_title')});
  }
  if (document.readyState === "loading")
    window.addEventListener("DOMContentLoaded", buildButtons);
  else buildButtons();
})();