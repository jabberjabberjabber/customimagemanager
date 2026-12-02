/* vlm: AI buttons in the book editor.
 * The books module offers registerBookTool(slot, spec); when it is there (books is
 * on) the AI tags and AI blurb buttons go in. A script order where this file runs
 * first waits for books' `cim:book-tools` event. Without the books module nothing
 * happens. The routes are this module's own (book_tools.py). */
(function () {
  let done = false;
  function add() {
    if (done || typeof window.registerBookTool !== 'function') return;
    done = true;
    const T = (k, p) => _t('vlm.ui.' + k, p);
    registerBookTool('tags', { id: 'vlm_book_tags', label: T('ai'), url: '/api/vlm/book/tags',
      variant: 'warn', feature: 'ai.llm', busy: '...',
      title: T('book_tags_tip') });
    registerBookTool('description', { id: 'vlm_book_describe', label: T('ai'), url: '/api/vlm/book/describe',
      variant: 'warn', feature: 'ai.llm', busy: '...',
      title: T('book_blurb_tip') });
  }
  add();
  if (!done) window.addEventListener('cim:book-tools', add, { once: true });
})();