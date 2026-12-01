/* sessions.js - Settings -> Sessions & devices (the sessions module's tab).
 *
 * Lists every browser / app signed in to the account (device label, address,
 * signed in, last seen, a "this device" badge), with Log out and Rename per
 * row and one "Log out everywhere else" button. An admin gets a second
 * section: pick an account, see its sessions, log it out everywhere.
 * Core owns the tab button and the pane (settings_pane_module_sessions);
 * this fills it on the 'module-settings-tab' event. */
(function () {
  "use strict";
  const $ = id => document.getElementById(id);
  const esc = s => (window._esc ? _esc(s) : String(s ?? ''));
  const post = (url, body) => fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' },
                                          body: JSON.stringify(body || {}) }).then(r => r.json());
  const toast = m => (typeof showToast === 'function' ? showToast(m) : alert(m));
  const btn = o => (typeof cimButton === 'function' ? cimButton(o)
    : `<button type="button" onclick="${esc(o.onclick)}">${esc(o.label)}</button>`);
  const when = t => t ? new Date(t * 1000).toLocaleString() : '-';
  const T = (k, p) => _t('sessions.ui.' + k, p);

  /** @brief "3 min ago" / "2 d ago" for a last-seen epoch; '-' when unknown. */
  function ago(t) {
    if (!t) return '-';
    const s = Math.max(0, Date.now() / 1000 - t);
    if (s < 90) return T('just_now');
    if (s < 3600) return T('min_ago', { n: Math.round(s / 60) });
    if (s < 86400) return T('h_ago', { n: Math.round(s / 3600) });
    return T('d_ago', { n: Math.round(s / 86400) });
  }

  /** @brief Re-apply feature / write gates to markup rendered into the pane. */
  function gate(root) { if (window.CIMFeatures && root) CIMFeatures.apply(root); }

  /** @brief Fetch the account's sessions and render the pane. */
  async function loadSessions() {
    const pane = $('settings_pane_module_sessions');
    if (!pane) return;
    if (!$('sessions_list')) {
      pane.innerHTML = `<p class="text-[11px] text-gray-500 mb-3">${esc(T('intro'))}</p>
        <div id="sessions_list" class="space-y-1 mb-3"></div>
        <div id="sessions_actions" class="flex items-center justify-between gap-2 mb-4"></div>
        <div id="sessions_admin" class="border-t border-gray-700 pt-3"></div>`;
    }
    const list = $('sessions_list'), actions = $('sessions_actions'), admin = $('sessions_admin');
    const d = await fetch('/api/sessions').then(r => r.json()).catch(() => null);
    if (!d || !d.success) {
      list.innerHTML = `<p class="text-xs text-gray-500">${esc((d && d.error) || T('load_failed'))}</p>`;
      actions.innerHTML = ''; admin.innerHTML = '';
      return;
    }
    if (!d.sessions.length) {
      list.innerHTML = `<p class="text-xs text-gray-500 italic">${esc(d.note || T('none'))}</p>`;
      actions.innerHTML = ''; admin.innerHTML = '';
      return;
    }
    renderList(list, d.sessions, { mine: true });
    const others = d.sessions.filter(s => !s.current).length;
    actions.innerHTML =
      `<span class="text-[11px] text-gray-500">${esc(_tn('sessions.ui.devices', d.sessions.length))}` +
      `${d.api_keys_note ? ' | ' + esc(d.api_keys_note) : ''}</span>` +
      btn({ label: T('revoke_others'), onclick: 'CIMSessions.revokeOthers()', variant: 'danger', size: 'sm',
            title: T('revoke_others_title') + (others ? '' : T('none_now')) });
    gate(pane);
    if (d.is_admin) renderAdmin(admin); else admin.innerHTML = '';
  }

  /** @brief Render session rows into `list`; opts.mine enables per-row Log out / Rename. */
  function renderList(list, sessions, opts) {
    list.innerHTML = sessions.length ? '' : `<p class="text-xs text-gray-500 italic">${esc(T('none'))}</p>`;
    for (const s of sessions) {
      const row = document.createElement('div');
      row.className = 'flex items-center justify-between gap-3 text-xs bg-gray-800 rounded px-3 py-2';
      const name = s.label ? `${esc(s.label)} <span class="font-normal text-gray-500">${esc(s.device)}</span>` : esc(s.device);
      const who = s.username ? `<span class="text-amber-300">${esc(s.username)}</span> | ` : '';
      row.innerHTML =
        `<div class="min-w-0">
           <div class="font-bold truncate">${name}
             ${s.current ? `<span class="ml-1 px-1.5 py-0.5 rounded bg-blue-900 text-blue-200 font-normal">${esc(T('this_device'))}</span>` : ''}</div>
           <div class="text-gray-500 truncate" title="${esc(s.user_agent)}">${who}${esc(s.ip || '-')} |
             ${esc(T('row_times', { signed_in: when(s.created_at), last_seen: ago(s.last_seen), expires: when(s.expires_at) }))}</div>
         </div>
         <div class="flex items-center gap-1 flex-shrink-0">
           ${opts.mine ? btn({ label: _t('common.rename'), onclick: `CIMSessions.rename('${esc(s.id)}')`, variant: 'neutral', size: 'xs',
                               title: T('rename_title') }) : ''}
           ${opts.mine ? btn({ label: s.current ? T('logout_here') : T('logout'), onclick: `CIMSessions.revoke('${esc(s.id)}', ${s.current ? 'true' : 'false'})`,
                               variant: 'danger', size: 'xs', title: s.current ? T('logout_here_title') : T('logout_title') }) : ''}
         </div>`;
      list.appendChild(row);
    }
  }

  /** @brief Admin section: an account picker, its sessions, "Log out this user". */
  async function renderAdmin(box) {
    const d = await fetch('/api/sessions/all').then(r => r.json()).catch(() => null);
    if (!d || !d.success) { box.innerHTML = ''; return; }
    const sel = $('sessions_admin_user');
    const keep = sel ? sel.value : '';
    box.innerHTML =
      `<div class="text-xs font-bold mb-2">${esc(T('all_accounts'))}</div>
       <div class="flex flex-wrap items-center gap-2 mb-2 text-xs">
         <select id="sessions_admin_user" class="bg-gray-700 rounded px-1 py-1">
           <option value="">${esc(T('every_account'))}</option>
           ${d.users.map(u => `<option value="${u.id}">${esc(u.username)}</option>`).join('')}
         </select>
         ${btn({ label: T('revoke_user'), onclick: 'CIMSessions.revokeUser()', variant: 'danger', size: 'xs', id: 'sessions_admin_revoke',
                 title: T('revoke_user_title') })}
       </div>
       <div id="sessions_admin_list" class="space-y-1"></div>`;
    const pick = $('sessions_admin_user');
    pick.value = keep;
    const show = () => {
      const uid = pick.value;
      renderList($('sessions_admin_list'), d.sessions.filter(s => !uid || String(s.user_id) === uid), { mine: false });
      $('sessions_admin_revoke').classList.toggle('hidden', !uid);
    };
    pick.onchange = show;
    show();
    gate(box);
  }

  window.CIMSessions = {
    /** @brief Log one device out (the current one only after a confirm; then reload to the login page). */
    revoke: async function (id, current) {
      if (current && !confirm(T('confirm_this'))) return;
      const r = await post('/api/sessions/revoke', { id, current: !!current });
      if (!r.success) { toast(r.error || T('logout_failed')); return; }
      if (r.current) { location.reload(); return; }
      toast(T('logged_out'));
      loadSessions();
    },
    /** @brief End every other session of the account. */
    revokeOthers: async function () {
      if (!confirm(T('confirm_others'))) return;
      const r = await post('/api/sessions/revoke_others', {});
      if (!r.success) { toast(r.error || T('logout_failed')); return; }
      toast(_tn('sessions.ui.logged_out_n', r.revoked));
      loadSessions();
    },
    /** @brief Name a device. */
    rename: async function (id) {
      const label = prompt(T('rename_prompt'));
      if (label === null) return;
      const r = await post('/api/sessions/label', { id, label });
      if (!r.success) { toast(r.error || T('rename_failed')); return; }
      loadSessions();
    },
    /** @brief Admin: end every session of the picked account. */
    revokeUser: async function () {
      const pick = $('sessions_admin_user');
      if (!pick || !pick.value) return;
      const name = pick.options[pick.selectedIndex].text;
      if (!confirm(T('confirm_user', { name }))) return;
      const r = await post('/api/sessions/revoke_user', { user_id: parseInt(pick.value, 10) });
      if (!r.success) { toast(r.error || T('logout_failed')); return; }
      toast(_tn('sessions.ui.logged_user_out', r.revoked, { name }));
      loadSessions();
    },
  };

  document.addEventListener('module-settings-tab', ev => { if (ev.detail === 'sessions') loadSessions(); });
})();
