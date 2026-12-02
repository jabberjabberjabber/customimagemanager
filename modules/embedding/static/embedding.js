/* Embedding module front-end: the embedding status badge (refreshEmbedStatus, for
 * review.js). Its buttons (Embed selected, Similar) are declared in Python with
 * host.add_button, so every front end draws them. */
(function () {
  const T = (k, p) => _t('embedding.ui.' + k, p);
  // -- Embedding status display ------------------------------------------------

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

  // Export for use by review.js
  window.EmbeddingUI = { refreshEmbedStatus };
})();