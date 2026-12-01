/* api_keys.js - Settings -> API keys (the api_keys module's settings tab).
 *
 * Lists the account's keys, creates one (the clear key is shown once) and
 * deletes. The permission picker shows every feature the account itself has,
 * capped at the account's own level: a key can only be as capable as you.
 * Core owns the tab button and the pane element (settings_pane_module_api_keys);
 * this fills it on the 'module-settings-tab' event. Texts: modules/api_keys/locales. */
(function () {
  "use strict";
  const $ = id => document.getElementById(id);
  const esc = s => (window.escapeHtml ? escapeHtml(s) : String(s));
  const T = (k, p) => _t('api_keys.ui.' + k, p);
  const post = (url, body) => fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' },
                                          body: JSON.stringify(body) }).then(r => r.json());
  const when = t => t ? new Date(t * 1000).toLocaleString() : T('never');

  async function loadApiKeys() {
    const pane = $('settings_pane_module_api_keys');
    if (!pane) return;
    if (!$('api_keys_list')) {
      pane.innerHTML = `<p class="text-[11px] text-gray-500 mb-3">${T('intro', {
          header: '<code class="text-gray-300">Authorization: Bearer &lt;key&gt;</code>' })}</p>
        <div id="api_keys_list" class="space-y-1 mb-4"></div>
        <div id="api_keys_new" class="border-t border-gray-700 pt-3"></div>`;
    }
    const list = $('api_keys_list'), form = $('api_keys_new');
    const d = await fetch('/api/auth/keys').then(r => r.json()).catch(() => null);
    if (!d || !d.success) {
      list.innerHTML = `<p class="text-xs text-gray-500">${esc(T('sign_in'))}</p>`;
      form.innerHTML = '';
      return;
    }
    renderList(list, d.keys);
    renderForm(form, d, d.catalog);
  }

  function renderList(list, keys) {
    list.innerHTML = keys.length ? '' : `<p class="text-xs text-gray-500 italic">${esc(T('none'))}</p>`;
    for (const k of keys) {
      const n = Object.keys(k.perms).length;
      const row = document.createElement('div');
      row.className = 'flex items-center justify-between gap-3 text-xs bg-gray-800 rounded px-3 py-2';
      const facts = [T(k.scope === 'personal' ? 'scope_personal' : 'scope_all'), _tn('api_keys.ui.features', n),
                     T('created', { when: when(k.created_at) }), T('last_used', { when: when(k.last_used) })];
      if (k.expires_at) facts.push(T('expires', { when: when(k.expires_at) }));
      row.innerHTML =
        `<div class="min-w-0">
           <div class="font-bold truncate">${esc(k.name)} <span class="font-normal text-gray-500">cim_${esc(k.prefix)}_...</span></div>
           <div class="text-gray-500">${esc(facts.join(' | '))}</div>
         </div>
         <button class="text-red-300 hover:text-red-200 px-2 py-1 rounded bg-gray-700 flex-shrink-0">${esc(T('revoke'))}</button>`;
      row.querySelector('button').onclick = async () => {
        if (!confirm(T('revoke_confirm', { name: k.name }))) return;
        const r = await post('/api/auth/keys/delete', { id: k.id });
        if (!r.success) alert(r.error || T('revoke_failed'));
        loadApiKeys();
      };
      list.appendChild(row);
    }
  }

  function renderForm(form, d, catalog) {
    const level = l => T('level_' + l);
    // one list in the pane's own scroll (no fixed-height box with empty space under it);
    // two columns on wide screens, a section never split between them
    const sections = catalog.sections.map(s => {
      const feats = s.features.filter(f => (d.max[f.key] || 'block') !== 'block');
      if (!feats.length) return '';
      return `<div class="mb-3 break-inside-avoid"><div class="text-[11px] text-amber-300 font-bold">${esc(s.label)}</div>
        ${feats.map(f => `<label class="flex items-center justify-between gap-2 text-xs py-0.5">
          <span class="truncate">${esc(f.label)} <span class="text-gray-600">${esc(T('you_have', { level: level(d.max[f.key]) }))}</span></span>
          <select data-feature="${f.key}" class="bg-gray-700 rounded px-1 py-0.5 text-xs">
            <option value="">-</option><option value="read">${esc(level('read'))}</option>
            ${d.max[f.key] === 'write' ? `<option value="write">${esc(level('write'))}</option>` : ''}
          </select></label>`).join('')}</div>`;
    }).join('');
    form.innerHTML =
      `<div class="text-xs font-bold mb-2">${esc(T('new_key'))}</div>
       <div class="flex flex-wrap items-center gap-2 mb-2 text-xs">
         <input id="api_key_name" placeholder="${esc(T('name_placeholder'))}" class="bg-gray-700 rounded px-2 py-1 w-48">
         <select id="api_key_scope" class="bg-gray-700 rounded px-1 py-1">
           <option value="all">${esc(T('opt_all'))}</option>
           <option value="personal">${esc(T('opt_personal'))}</option>
         </select>
         <label class="flex items-center gap-1">${esc(T('expires_in'))}
           <input id="api_key_days" type="number" min="1" placeholder="${esc(T('never_placeholder'))}" class="bg-gray-700 rounded px-2 py-1 w-20"> ${esc(T('days'))}</label>
         <button id="api_key_all" class="bg-gray-700 hover:bg-gray-600 px-2 py-1 rounded">${esc(T('all_perms'))}</button>
         <button id="api_key_none" class="bg-gray-700 hover:bg-gray-600 px-2 py-1 rounded">${esc(T('clear'))}</button>
         <button id="api_key_create" class="ml-auto bg-blue-600 hover:bg-blue-500 px-3 py-1 rounded text-xs font-bold">${esc(T('create'))}</button>
       </div>
       <div id="api_key_result" class="mb-3 hidden text-xs"></div>
       <div class="md:columns-2 gap-8">${sections}</div>`;
    const sels = () => [...form.querySelectorAll('select[data-feature]')];
    $('api_key_all').onclick = () => sels().forEach(s => { s.value = d.max[s.dataset.feature]; });
    $('api_key_none').onclick = () => sels().forEach(s => { s.value = ''; });
    $('api_key_create').onclick = async () => {
      const perms = Object.fromEntries(sels().filter(s => s.value).map(s => [s.dataset.feature, s.value]));
      const days = parseFloat($('api_key_days').value);
      const r = await post('/api/auth/keys/create', {
        name: $('api_key_name').value, scope: $('api_key_scope').value, perms,
        expires_days: days > 0 ? days : null,
      });
      const out = $('api_key_result');
      out.classList.remove('hidden');
      if (!r.success) { out.innerHTML = `<span class="text-red-300">${esc(r.error || T('create_failed'))}</span>`; return; }
      out.innerHTML = `<div class="text-amber-300 font-bold mb-1">${esc(T('copy_now'))}</div>
        <code class="block bg-gray-900 rounded p-2 break-all select-all">${esc(r.key)}</code>`;
      renderList($('api_keys_list'), (await fetch('/api/auth/keys').then(x => x.json())).keys);
    };
  }

  document.addEventListener('module-settings-tab', ev => { if (ev.detail === 'api_keys') loadApiKeys(); });
})();
