/** @file iptc_editor.js
 *  @brief The IPTC viewer (window.iptcEditor): renders /api/iptc/read by record
 *  (enums as selects; binary read-only), hides absent fields unless "Show empty
 *  fields" is on, and lists tags not in the schema. Read-only: there is no IPTC
 *  writer.
 */
(function () {
  "use strict";
  const T = (k, p) => _t("metadata.ui.ed." + k, p);

  const root = () => document.getElementById("iptc-editor");
  const $ = (sel, el) => (el || document).querySelector(sel);

  function setStatus(msg, kind) {
    const s = $("#iptc-status");
    if (!s) return;
    delete s.dataset.unsaved;
    s.textContent = msg || "";
    s.className = "iptc-status" + (kind ? " " + kind : "");
  }

  function esc(v) {
    return String(v == null ? "" : v)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;")
      .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  let current = null;  // last loaded data
  let showEmpty = false;
  let showUnmapped = false;

  function renderFieldInput(f) {
    const wrap = document.createElement("div");
    wrap.className = "iptc-field-input";

    if (f.dtype === "binary") {
      const span = document.createElement("span");
      span.className = "iptc-binary";
      span.textContent = f.present ? T("binary_present") : T("none");
      wrap.appendChild(span);
      return wrap;
    }

    if (f.values) {
      // enum -> select; a raw value missing from the map is added
      const sel = document.createElement("select");
      sel.disabled = !f.writable;
      const blank = document.createElement("option");
      blank.value = ""; blank.textContent = T("unset");
      sel.appendChild(blank);
      const rawStr = f.raw == null ? "" : String(f.raw);
      let matched = false;
      Object.keys(f.values).forEach((k) => {
        const opt = document.createElement("option");
        opt.value = k;
        opt.textContent = `${f.values[k]}  (${k})`;
        if (k === rawStr) { opt.selected = true; matched = true; }
        sel.appendChild(opt);
      });
      if (f.present && !matched) {
        const opt = document.createElement("option");
        opt.value = rawStr;
        opt.textContent = "⚠ " + T("unknown_value", { value: rawStr });
        opt.selected = true;
        sel.appendChild(opt);
      }
      wrap.appendChild(sel);
      return wrap;
    }

    const inp = document.createElement("input");
    const numeric = f.dtype === "int8u" || f.dtype === "int16u" || f.dtype === "int32u";
    inp.type = numeric ? "number" : "text";
    if (f.length) inp.maxLength = f.length;
    inp.value = f.present && f.raw != null ? f.raw : "";
    inp.placeholder = f.present ? "" : T("empty");
    if (!f.writable) inp.readOnly = true;
    wrap.appendChild(inp);
    return wrap;
  }

  function renderField(f) {
    const tmpl = $("#iptc-field-tmpl");
    const node = tmpl.content.firstElementChild.cloneNode(true);
    node.classList.add(f.present ? "is-present" : "is-empty");
    node.dataset.tagId = f.tag_id;
    node.dataset.name = f.name;

    $(".iptc-field-name", node).textContent = f.name;

    const inputHolder = $(".iptc-field-input", node);
    inputHolder.replaceWith(renderFieldInput(f));

    $(".iptc-field-id", node).textContent = `#${f.tag_id}`;
    $(".iptc-field-type", node).textContent = f.dtype + (f.length ? `[${f.length}]` : "");
    const note = $(".iptc-field-note", node);
    note.textContent = f.note || "";
    return node;
  }

  function renderUnknown(container, unknown) {
    container.innerHTML = "";
    if (!unknown || !unknown.length) return;
    const head = document.createElement("div");
    head.className = "iptc-unknown-head";
    head.textContent = T("unmapped_tags", { n: unknown.length });
    container.appendChild(head);
    unknown.forEach((u) => {
      const row = document.createElement("div");
      row.className = "iptc-unknown-row";
      row.innerHTML = `<span class="k">${esc(u.name)}</span><span class="v">${esc(fmtRaw(u.raw))}</span>`;
      container.appendChild(row);
    });
  }

  function fmtRaw(v) {
    if (Array.isArray(v)) return v.join(", ");
    if (v && typeof v === "object") return JSON.stringify(v);
    return v;
  }

  function renderRecord(rec) {
    const tmpl = $("#iptc-record-tmpl");
    const node = tmpl.content.firstElementChild.cloneNode(true);
    if (!rec.mapped) node.classList.add("is-unmapped");

    $(".iptc-record-num", node).textContent = rec.number != null ? `[${rec.number}]` : "[?]";
    $(".iptc-record-title", node).textContent = rec.title;
    $(".iptc-record-desc", node).textContent = rec.description || "";

    const badge = $(".iptc-record-badge", node);
    badge.textContent = rec.mapped ? T("mapped") : T("unmapped");
    badge.classList.add(rec.mapped ? "mapped" : "unmapped");

    // collapse / expand
    $(".iptc-record-head", node).addEventListener("click", () => {
      node.classList.toggle("collapsed");
    });

    const fieldsHolder = $(".iptc-record-fields", node);
    let shown = 0;
    (rec.fields || []).forEach((f) => {
      if (!f.present && !showEmpty) return;
      fieldsHolder.appendChild(renderField(f));
      shown++;
    });
    if (!shown && rec.mapped) {
      const div = document.createElement("div");
      div.className = "iptc-empty";
      div.textContent = showEmpty ? T("no_fields") : T("no_populated");
      fieldsHolder.appendChild(div);
    }

    renderUnknown($(".iptc-record-unknown", node), rec.unknown);
    return node;
  }

  function render() {
    const recEl = $("#iptc-records");
    if (!current) { return; }
    recEl.innerHTML = "";

    const recs = current.records.filter((r) => showUnmapped || r.mapped ||
      (r.unknown && r.unknown.length));
    if (!recs.length) {
      recEl.innerHTML = `<div class="iptc-empty">${esc(T("iptc.nothing_to_show"))}</div>`;
    } else {
      recs.forEach((r) => recEl.appendChild(renderRecord(r)));
    }

    const present = current.records.reduce(
      (n, r) => n + (r.fields || []).filter((f) => f.present).length, 0);
    const unknown = current.records.reduce((n, r) => n + (r.unknown ? r.unknown.length : 0), 0);
    $("#iptc-summary").innerHTML =
      `<span>${_tn("metadata.ui.ed.populated", present, { b: `<b>${present}</b>` })}</span>` +
      `<span>${_tn("metadata.ui.ed.unmapped_n", unknown, { b: `<b>${unknown}</b>` })}</span>`;
    const src = $("#iptc-source");
    if (src) src.textContent = current.source ? `← ${current.source}` : T("iptc.none_found");
  }

  async function load(filename) {
    if (!filename) { setStatus(_t("errors.no_file"), "err"); return; }
    root().dataset.filename = filename;
    setStatus(_t("common.loading"));
    try {
      const r = await fetch("/api/iptc/read", {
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
      $("#iptc-records").innerHTML =
        `<div class="iptc-empty">${esc(T("iptc.read_error", { error: e.message }))}</div>`;
      $("#iptc-summary").innerHTML = "";
      setStatus(T("error"), "err");
    }
  }

  function init() {
    if (!root()) return;
    const se = $("#iptc-show-empty");
    const su = $("#iptc-show-unmapped");
    if (se) se.addEventListener("change", (e) => { showEmpty = e.target.checked; render(); });
    if (su) su.addEventListener("change", (e) => { showUnmapped = e.target.checked; render(); });
    const rl = $("#iptc-reload");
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

  window.iptcEditor = { load, refresh: render };
})();