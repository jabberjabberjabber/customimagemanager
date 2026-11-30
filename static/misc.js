function confirmAllRegions(){
  if(!window.currentFile) return;
  let n=0; currentRegions.forEach(b=>{ if(b.confirmed===false){ b.confirmed=true; n++; } });
  if(n){ drawCanvas(); if(popoutOpen) drawPopout(); triggerAutosave(); showToast(_tn('editor.confirmed_boxes', n)); }
  else showToast(_t('editor.no_unconfirmed'));
}