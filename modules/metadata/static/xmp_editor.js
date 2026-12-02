/** @file xmp_editor.js
 *  @brief The XMP viewer (window.xmpEditor): renders /api/xmp/read by namespace,
 *  read-only, with lang-alt and lists formatted. Fields that fold into the app's
 *  description / tags / rating are badged; absent fields are hidden unless "Show
 *  empty fields" is on; properties not in the schema are listed.
 */
(function () {
  "use strict";
  const T = (k, p) => _t("metadata.ui.ed." + k, p);

  const root = () => document.getElementById("xmp-editor");
  const $ = (sel, el) => (el || document).querySelector(sel);

  function setStatus(msg, kind) {
    const s = $("#xmp-status");
    if (!s) return;
    delete s.dataset.unsaved;
    s.textContent = msg || "";
    s.className = "xmp-status" + (kind ? " " + kind : "");
  }

  function esc(v) {
    return String(v == null ? "" : v)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;")
      .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  let current = null;  // last loaded data
  let showEmpty = false;
  let showUnmapped = false;

  /** @brief Display text of a value: lang-alt {lang: text} (x-default first), lists, scalars. */
  function fmtRaw(v) {
    if (v == null) return "";
    if (Array.isArray(v)) return v.join(", ");
    if (typeof v === "object") {
      const keys = Object.keys(v);
      keys.sort((a, b) => (a === "x-default" ? -1 : b === "x-default" ? 1 : 0));
      return keys.map((k) => `${k}: ${v[k]}`).join("\n");
    }
    return String(v);
  }

  function renderFieldInput(f) {
    const wrap = document.createElement("div");
    wrap.className = "xmp-field-input";

    const shown = f.present ? fmtRaw(f.display != null ? f.display : f.raw) : "";

    // lang-alt and long lists (DPP / RPP XML) render as read-only textareas
    const multiline =
      f.dtype === "lang-alt" ||
      (f.present && typeof shown === "string" && shown.indexOf("\n") !== -1) ||
      (f.is_list && shown.length > 60);

    if (multiline) {
      const ta = document.createElement("textarea");
      ta.readOnly = true;
      ta.rows = Math.min(8, Math.max(2, String(shown).split("\n").length));
      ta.value = shown;
      ta.placeholder = f.present ? "" : T("empty");
      wrap.appendChild(ta);
      return wrap;
    }

    const inp = document.createElement("input");
    inp.type = "text";
    inp.readOnly = true;
    inp.value = shown;
    inp.placeholder = f.present ? "" : T("empty");
    wrap.appendChild(inp);
    return wrap;
  }

  function renderField(f) {
    const tmpl = $("#xmp-field-tmpl");
    const node = tmpl.content.firstElementChild.cloneNode(true);
    node.classList.add(f.present ? "is-present" : "is-empty");
    node.dataset.name = f.name;

    $(".xmp-field-name", node).textContent = f.name;

    const inputHolder = $(".xmp-field-input", node);
    inputHolder.replaceWith(renderFieldInput(f));

    const type = f.dtype + (f.is_list ? "[]" : "") + (f.writable ? "" : " | " + T("read_only"));
    $(".xmp-field-type", node).textContent = type;

    const feeds = $(".xmp-field-feeds", node);
    if (f.feeds) {
      feeds.textContent = `→ ${f.feeds}`;
      feeds.classList.add("xmp-feeds-" + f.feeds);
      feeds.title = T("feeds_title", { field: f.feeds });
    } else {
      feeds.textContent = "";
    }

    $(".xmp-field-note", node).textContent = f.note || "";
    return node;
  }

  function renderUnknown(container, unknown) {
    container.innerHTML = "";
    if (!unknown || !unknown.length) return;
    const head = document.createElement("div");
    head.className = "xmp-unknown-head";
    head.textContent = T("unmapped_tags", { n: unknown.length });
    container.appendChild(head);
    unknown.forEach((u) => {
      const row = document.createElement("div");
      row.className = "xmp-unknown-row";
      row.innerHTML =
        `<span class="k">${esc(u.name)}</span>` +
        `<span class="v">${esc(fmtRaw(u.raw))}</span>`;
      container.appendChild(row);
    });
  }

  function renderNamespace(ns) {
    const tmpl = $("#xmp-namespace-tmpl");
    const node = tmpl.content.firstElementChild.cloneNode(true);
    if (!ns.mapped) node.classList.add("is-unmapped");

    $(".xmp-namespace-ns", node).textContent = `[${ns.ns}]`;
    $(".xmp-namespace-title", node).textContent = ns.title;
    $(".xmp-namespace-desc", node).textContent = ns.description || "";

    const badge = $(".xmp-namespace-badge", node);
    badge.textContent = ns.mapped ? T("mapped") : T("unmapped");
    badge.classList.add(ns.mapped ? "mapped" : "unmapped");

    // collapse / expand
    $(".xmp-namespace-head", node).addEventListener("click", () => {
      node.classList.toggle("collapsed");
    });

    const fieldsHolder = $(".xmp-namespace-fields", node);
    let shown = 0;
    (ns.fields || []).forEach((f) => {
      if (!f.present && !showEmpty) return;
      fieldsHolder.appendChild(renderField(f));
      shown++;
    });
    if (!shown && ns.mapped) {
      const div = document.createElement("div");
      div.className = "xmp-empty";
      div.textContent = showEmpty
        ? T("no_fields")
        : T("no_populated");
      fieldsHolder.appendChild(div);
    }

    renderUnknown($(".xmp-namespace-unknown", node), ns.unknown);
    return node;
  }

  function render() {
    const nsEl = $("#xmp-namespaces");
    if (!current) { return; }
    nsEl.innerHTML = "";

    const nss = current.namespaces.filter((n) => showUnmapped || n.mapped ||
      (n.unknown && n.unknown.length));
    if (!nss.length) {
      nsEl.innerHTML =
        `<div class="xmp-empty">${esc(T("xmp.nothing_to_show"))}</div>`;
    } else {
      nss.forEach((n) => nsEl.appendChild(renderNamespace(n)));
    }

    const present = current.namespaces.reduce(
      (n, ns) => n + (ns.fields || []).filter((f) => f.present).length, 0);
    const unknown = current.namespaces.reduce(
      (n, ns) => n + (ns.unknown ? ns.unknown.length : 0), 0);
    $("#xmp-summary").innerHTML =
      `<span>${_tn("metadata.ui.ed.populated", present, { b: `<b>${present}</b>` })}</span>` +
      `<span>${_tn("metadata.ui.ed.unmapped_n", unknown, { b: `<b>${unknown}</b>` })}</span>`;
    const src = $("#xmp-source");
    if (src) src.textContent = current.source ? `← ${current.source}` : T("xmp.none_found");
  }

  async function load(filename) {
    if (!filename) { setStatus(_t("errors.no_file"), "err"); return; }
    root().dataset.filename = filename;
    setStatus(_t("common.loading"));
    try {
      const r = await fetch("/api/xmp/read", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ filename }),
      });
      const d = await r.json();
      if (!d.success) throw new Error(d.error || T("read_failed"));
      current = d.data;
      render();
      setStatus(T("loaded"), "ok");
    } catch (e) {
      current = null;
      $("#xmp-namespaces").innerHTML =
        `<div class="xmp-empty">${esc(T("xmp.read_error", { error: e.message }))}</div>`;
      $("#xmp-summary").innerHTML = "";
      setStatus(T("error"), "err");
    }
  }

  function init() {
    if (!root()) return;
    const se = $("#xmp-show-empty");
    const su = $("#xmp-show-unmapped");
    if (se) se.addEventListener("change", (e) => { showEmpty = e.target.checked; render(); });
    if (su) su.addEventListener("change", (e) => { showUnmapped = e.target.checked; render(); });
    const rl = $("#xmp-reload");
    if (rl) rl.addEventListener("click", () => {
      const fn = root().dataset.filename;
      if (fn) load(fn);
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }

  window.xmpEditor = { load, refresh: render };
})();