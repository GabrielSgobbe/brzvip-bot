// Leva a lista da pagina da casa para a extensao.
addEventListener('message', e => {
  if (e.source !== window || e.origin !== location.origin || e.data?.brzvip !== 'apostas' || !Array.isArray(e.data.apostas)) return;
  try { chrome.runtime.sendMessage({tipo: 'apostas', apostas: e.data.apostas, completo: !!e.data.completo, pagina: location.pathname + location.search + location.hash}).catch(() => {}); } catch {}  // extensao atualizada: recarregar a pagina
});
