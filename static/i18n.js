// Translations. Loaded first, on every page.
// window.CIM_I18N holds the page language's strings (locales/<lang>.json, and each
// module's under "<module id>."), English where a translation has none.
/** @brief The text for `key` with {name} replaced from `params`; `fallback` (else the key)
 *  when no catalog has it. */
function _t(key, params, fallback){
  const s = (window.CIM_I18N || {})[key];
  if (s == null) return fallback != null ? fallback : key;
  return params ? s.replace(/\{(\w+)\}/g, (m, k) => (k in params ? String(params[k]) : m)) : s;
}

/** @brief A count: `key + ".one"` when n is 1, else `key + ".other"`, with {n} filled in. */
function _tn(key, n, params){
  return _t(key + (n === 1 ? '.one' : '.other'), Object.assign({ n }, params));
}
