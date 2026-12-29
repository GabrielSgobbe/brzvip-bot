// Jogada7: nao faz nenhum pedido ao site. So olha a lista que a propria pagina "Minhas apostas" ja recebeu.
(() => {
  const buscar = window.fetch.bind(window);
  const aposta = x => x && typeof x === 'object' && typeof x.code === 'string' && typeof x.stake === 'number' && Array.isArray(x.groups);
  function listas(d, nivel = 0) {
    if (!d || typeof d !== 'object' || nivel > 4) return [];
    if (Array.isArray(d) && d.some(aposta)) return d.filter(aposta);
    return Object.values(d).flatMap(v => listas(v, nivel + 1));
  }
  window.fetch = async (alvo, opcoes) => {
    const r = await buscar(alvo, opcoes);
    try {
      const u = new URL(alvo instanceof Request ? alvo.url : String(alvo), location.href);
      // so nas paginas da propria pessoa; o "Club social" mostra bilhete dos outros
      if (r.ok && u.origin === location.origin && u.pathname.startsWith('/api/') && !u.pathname.startsWith('/api/social') && /^\/(apostas|conta\/historico)\/?$/.test(location.pathname))
        r.clone().json().then(d => { const apostas = listas(d); if (apostas.length) window.postMessage({brzvip: 'apostas', apostas, completo: true}, location.origin); }).catch(() => {});
    } catch {}
    return r;
  };
})();
