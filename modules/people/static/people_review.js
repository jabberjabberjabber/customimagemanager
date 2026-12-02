/* People in the Review pane: relationship edges set on one side only (A links B, B has
 * no link back). Shown for the user to reconcile; never repaired automatically, since a
 * corrupt half is ambiguous. Registered through the core's review hooks. */
(function () {
  const T = (k, p) => _t("people.ui.review." + k, p);
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  /** @brief The one-sided edges, [] when the server has none or can't say. */
  async function problems() {
    try {
      const r = await fetch("/api/persons/review").then((x) => x.json());
      return r && r.success ? r.problems || [] : [];
    } catch (e) { return []; }
  }

  /** @brief The Review pane section: one line per one-sided edge. */
  async function section(box) {
    const list = await problems();
    if (!list.length) return 0;
    box.innerHTML = `<div class="mb-3 p-2 bg-amber-900/30 border border-amber-700 rounded">
      <div class="text-xs text-amber-300 font-bold mb-1">${esc(T("one_sided_title", { n: list.length }))}</div>
      ${list.map((pr) => `<div class="text-[11px] text-amber-200 py-0.5"><b>${esc(pr.other_name || pr.other)}</b> -
        ${T("one_sided", { line: `<b>${esc(pr.line)}</b>` })}</div>`).join("")}</div>`;
    return list.length;
  }

  async function counter() { return (await problems()).length; }

  if (window.registerReviewSection) window.registerReviewSection(section);
  else (window._reviewSections = window._reviewSections || []).push(section);
  if (window.registerReviewCounter) window.registerReviewCounter(counter);
  else (window._reviewCounters = window._reviewCounters || []).push(counter);
})();
