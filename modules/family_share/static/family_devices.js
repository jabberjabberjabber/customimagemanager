/* Peer share - Settings -> My devices.
 *
 * Any signed-in user pairs their own phones (the CIM Family app) here. A phone
 * acts as the account that paired it: it sees that account's personal folder
 * (scope "personal") or everything the account can see (scope "all"), and its
 * uploads land in the account's personal folder and count against its quota.
 * The core owns the tab button and the pane (settings_pane_module_family_devices);
 * this fills it on the 'module-settings-tab' event. All state is on the server
 * (/api/family_share/devices*). */
(function () {
  const TAB = "family_devices";
  const API = "/api/family_share/devices";
  let data = null;

  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const toast = (m) => (window.showToast ? showToast(m) : console.log(m));
  const T = (k, p) => _t("family_share.ui.devices." + k, p);
  const when = (t) => (t ? new Date(t * 1000).toLocaleString() : T("never"));
  const SCOPE_LABEL = { personal: T("scope_personal"), all: T("scope_all") };

  /** @brief POST JSON to the devices API; throws with the server's message. */
  async function post(path, body) {
    const r = await fetch(API + path, { method: "POST",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok || d.ok === false) throw new Error(d.error || ("HTTP " + r.status));
    return d;
  }

  const pane = () => document.getElementById("settings_pane_module_" + TAB);

  /** @brief Scope picker for a device row. */
  function scopeSel(cur) {
    return `<select class="fd-scope" title="${esc(T("scope_title"))}">${["personal", "all"].map((s) =>
      `<option value="${s}" ${cur === s ? "selected" : ""}>${esc(SCOPE_LABEL[s])}</option>`).join("")}</select>`;
  }

  /** @brief One device row: settings, pairing state and actions. */
  function row(dv) {
    const status = dv.paired
      ? (dv.last_ok ? `<span class="fs-ok">${esc(T("last_seen", { when: when(dv.last_ok) }))}</span>` : esc(T("not_seen")))
      : `<span class="fs-err">${esc(T("not_paired"))}</span>`;
    return `<tr data-id="${dv.id}">
      <td><input class="fd-name" value="${esc(dv.name)}"></td>
      <td><input class="fd-folder" value="${esc(dv.folder || "")}" placeholder="${esc(T("folder_ph", { name: dv.name }))}"></td>
      <td>${scopeSel(dv.scope)}</td>
      <td><input class="fd-en" type="checkbox" ${dv.enabled ? "checked" : ""}></td>
      <td><input class="fd-code" placeholder="${esc(dv.paired ? T("code_ph_paired") : T("code_ph"))}">
          <div class="fs-why">${status}${dv.fingerprint ? esc(T("key", { fp: dv.fingerprint })) : ""}</div></td>
      <td class="fs-actions">
        <button class="fs-btn fs-btn-sm fd-save">${esc(_t("common.save"))}</button>
        <button class="fs-btn fs-btn-sm fs-btn-ghost fd-key" title="${esc(T("code_title"))}">${esc(T("code_btn"))}</button>
        <button class="fs-btn fs-btn-sm fs-btn-ghost fd-rotate" title="${esc(T("rotate_title"))}">${esc(_t("family_share.ui.rotate"))}</button>
        <button class="fs-btn fs-btn-sm fs-btn-danger fd-del">${esc(_t("common.remove"))}</button></td></tr>`;
  }

  /** @brief The QR alone on a white screen, as large as fits at a whole number of
   *  screen pixels per module: easy for a phone a step away. Any click / key closes it. */
  function qrFullScreen(src, modules) {
    const ov = document.createElement("div");
    ov.style.cssText = "position:fixed;inset:0;z-index:1000;background:#fff;display:flex;align-items:center;justify-content:center;cursor:zoom-out";
    const dpr = window.devicePixelRatio || 1;
    const fit = Math.min(window.innerWidth, window.innerHeight) * 0.92 * dpr;
    const per = modules ? Math.max(1, Math.floor(fit / modules)) : 0;
    const px = per ? (per * modules) / dpr : Math.min(window.innerWidth, window.innerHeight) * 0.92;
    ov.innerHTML = `<img src="${src}" alt="" style="width:${px}px;height:${px}px;image-rendering:pixelated">`;
    const close = () => { ov.remove(); document.removeEventListener("keydown", close); };
    ov.addEventListener("click", close);
    document.addEventListener("keydown", close);
    document.body.appendChild(ov);
  }

  /** @brief Show the server's pairing code for a device under the table. The code
   *  says how the app reaches this server: remote access (default: the public URL when
   *  set, else / and when it doesn't answer the gateways / DHT) or the local address only. */
  async function showCode(id, name, after) {
    const box = document.createElement("div"); box.className = "fs-keybox";
    after.after(box);
    async function fill(mode) {
      const d = await post("/key", { id, mode });
      // drawn at a whole number of screen pixels per module (never scaled down to an
      // uneven size: that is what made the phone need to touch the screen)
      const side = (d.qr_modules || 0) * (d.qr_box || 5);
      const css = side ? `width:${side / (window.devicePixelRatio || 1) * Math.max(1, Math.round(window.devicePixelRatio || 1))}px;` : "";
      const qr = d.qr_png
        ? `<div class="fd-qr"><img class="fd-qr-img" src="${d.qr_png}" alt="${esc(T("qr_alt"))}"
             style="${css}max-width:100%;image-rendering:pixelated;background:#fff;padding:8px;border-radius:4px;cursor:zoom-in"
             title="${esc(T("qr_bigger"))}">
             <div class="fs-why">${esc(T("qr_scan"))}</div>
             <button class="fs-btn fs-btn-sm fs-btn-ghost fd-qr-big">${esc(T("qr_bigger"))}</button></div>`
        : `<div class="fs-why">${esc(T("qr_unavailable"))}</div>`;
      box.innerHTML = `${qr}<div>${T("code_box", { device: esc(name), name: esc(d.name), fp: esc(d.fingerprint) })}</div>
        <div><label>${esc(T("reach_by"))}
          <select class="fd-mode">
            <option value="remote" ${mode !== "lan" ? "selected" : ""}>${esc(T("mode_remote"))}${d.url ? " + " + esc(d.url) : ""}</option>
            <option value="lan" ${mode === "lan" ? "selected" : ""}>${esc(T("mode_lan"))}</option>
          </select></label>
          ${d.url ? ` <span class="fs-why">${esc(T("url_in_code", { url: d.url }))}</span>` : ` <span class="fs-why">${esc(T("no_url_in_code"))}</span>`}
          ${d.note ? `<div class="fs-err">${esc(d.note)}</div>` : ""}</div>
        <input readonly value="${esc(d.pairing_code)}"><button class="fs-btn fs-btn-sm fd-copy">${esc(_t("family_share.ui.copy"))}</button>
        <button class="fs-btn fs-btn-sm fs-btn-ghost fd-close">${esc(_t("common.close"))}</button>`;
      const input = box.querySelector("input");
      input.addEventListener("focus", (e) => e.target.select());
      box.querySelector(".fd-copy").addEventListener("click", async () => {
        try { await navigator.clipboard.writeText(d.pairing_code); toast(_t("family_share.ui.copied")); } catch (_) { input.select(); }
      });
      box.querySelector(".fd-close").addEventListener("click", () => box.remove());
      const big = () => qrFullScreen(d.qr_png, d.qr_modules || 0);
      box.querySelector(".fd-qr-big")?.addEventListener("click", big);
      box.querySelector(".fd-qr-img")?.addEventListener("click", big);
      box.querySelector(".fd-mode").addEventListener("change", (e) => fill(e.target.value).catch((er) => toast(er.message)));
    }
    try { await fill("remote"); } catch (e) { box.remove(); throw e; }
  }

  function render() {
    const p = pane(); if (!p) return;
    const me = data.me.display_name || data.me.username || T("this_account");
    const devs = data.devices;
    p.innerHTML = `<div class="fs-root">
      <section class="fs-card">
        <h3>${esc(T("title"))} <small>${T("sub", { name: esc(me) })}</small></h3>
        ${data.inbound ? "" : `<p class="fs-err">${esc(T("inbound_off"))}</p>`}
        <table class="fs-table"><thead><tr><th>${esc(_t("family_share.ui.col.name"))}</th><th>${esc(T("col_folder"))}</th><th>${esc(T("col_sees"))}</th><th>${esc(_t("family_share.ui.col.on"))}</th>
          <th>${esc(T("col_pairing"))}</th><th></th></tr></thead>
          <tbody>${devs.map(row).join("")}
          <tr class="fs-new"><td><input class="fd-name" placeholder="${esc((data.me.username || "my") + "-device")}"></td>
            <td><input class="fd-folder" placeholder="${esc(T("folder_ph_new"))}"></td><td>${scopeSel("personal")}</td>
            <td><input class="fd-en" type="checkbox" checked></td><td></td>
            <td class="fs-actions"><button class="fs-btn fs-btn-sm fd-add">${esc(_t("common.add"))}</button></td></tr></tbody></table>
        <p class="fs-help">${T("help_account")}</p>
        <p class="fs-help">${T("help_pairing")}</p>
        <p class="fs-help">${T("this_server", { name: esc(data.server.name), fp: esc(data.server.fingerprint) })}${
          data.server.my_url ? "" : T("no_public_url")}</p>
      </section></div>`;
    p.querySelectorAll("tbody tr").forEach((tr) => {
      const id = Number(tr.dataset.id || 0);
      const q = (c) => tr.querySelector(c);
      const body = () => {
        const b = { id, name: q(".fd-name").value.trim() || q(".fd-name").placeholder, folder: q(".fd-folder").value,
                    scope: q(".fd-scope").value, enabled: q(".fd-en").checked };
        const code = q(".fd-code") ? q(".fd-code").value.trim() : "";
        if (code) b.pairing_code = code;
        return b;
      };
      const add = q(".fd-add"); if (add) add.addEventListener("click", async () => {
        try {
          const d = await post("/save", body());
          toast(T("added")); await load();
          const tr2 = pane().querySelector(`tr[data-id="${d.id}"]`);
          if (tr2) await showCode(d.id, d.peer.name, tr2.closest("table"));
        } catch (e) { toast(e.message); }
      });
      const save = q(".fd-save"); if (save) save.addEventListener("click", async () => {
        try { await post("/save", body()); toast(T("saved")); await load(); } catch (e) { toast(e.message); }
      });
      const key = q(".fd-key"); if (key) key.addEventListener("click", async () => {
        try { await showCode(id, q(".fd-name").value, tr.closest("table")); } catch (e) { toast(e.message); }
      });
      const rot = q(".fd-rotate"); if (rot) rot.addEventListener("click", async () => {
        if (!confirm(T("rotate_confirm"))) return;
        try { await post("/save", { ...body(), rotate_key_in: true }); toast(_t("family_share.ui.rotated")); await load(); } catch (e) { toast(e.message); }
      });
      const del = q(".fd-del"); if (del) del.addEventListener("click", async () => {
        if (!confirm(T("remove_confirm", { name: q(".fd-name").value }))) return;
        try { await post("/delete", { id }); await load(); } catch (e) { toast(e.message); }
      });
    });
    if (window.CIMFeatures && window.CIMFeatures.apply) window.CIMFeatures.apply(p);
  }

  /** @brief Fetch the account's devices and draw the tab. */
  async function load() {
    const p = pane(); if (!p) return;
    try {
      const r = await fetch(API);
      const d = await r.json().catch(() => ({}));
      if (!r.ok || d.ok === false) throw new Error(d.error || ("HTTP " + r.status));
      data = d;
    } catch (e) { p.innerHTML = `<p class="fs-err">${esc(e.message)}</p>`; return; }
    render();
  }

  document.addEventListener("module-settings-tab", (ev) => { if (ev.detail === TAB) load(); });
})();