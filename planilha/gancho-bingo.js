// Bingo em Casa: as apostas ficam num quadro dentro da pagina (/sb-app/). Quando ele pede "Minhas apostas", repete o mesmo pedido
// para as abertas e as resolvidas e entrega so a lista. Nao clica, nao aposta e nao guarda o acesso.
(() => {
  const LISTA = /\/sb-app\/api\/sportsbook\/v\d+\/bets-reporting\/purchases$/, POR_PAGINA = 20, MAX_PAGINAS = 100;
  // Com a aba ao fundo o site nao termina de carregar. Na aba que a extensao abre em "Minhas apostas", ele carrega como se estivesse
  // na frente. Quando a pessoa abre a aba, volta tudo ao normal.
  const real = Object.getOwnPropertyDescriptor(Document.prototype, 'visibilityState').get, escondida = () => real.call(document) === 'hidden';
  if (escondida() && /\/my-bets\/?$/.test(location.pathname)) {
    const quadro = window.requestAnimationFrame.bind(window);
    Object.defineProperty(document, 'visibilityState', {configurable: true, get: () => 'visible'});
    Object.defineProperty(document, 'hidden', {configurable: true, get: () => false});
    window.requestAnimationFrame = f => escondida() ? setTimeout(() => f(performance.now()), 16) : quadro(f);
    document.addEventListener('visibilitychange', () => { if (!escondida()) { delete document.visibilityState; delete document.hidden; } }, true);
  }
  const buscar = window.fetch.bind(window);
  let lendo = false, ultima = 0;

  async function ler(url, headers) {
    if (lendo || Date.now() - ultima < 15000) return;
    lendo = true;
    const hoje = new Date(), de = new Date(hoje.getFullYear(), hoje.getMonth() - 1, 1), apostas = [];  // para fechar o mes atual e o anterior
    let completo = true;
    try {
      for (const status of ['open', 'settled']) for (let n = 0; ; n++) {
        if (n >= MAX_PAGINAS) { completo = false; break; }
        const u = new URL(url); u.search = new URLSearchParams({status, cashout: 'true', take: POR_PAGINA, ...(n && {skip: n * POR_PAGINA})});
        const r = await buscar(u, {headers});
        if (!r.ok) throw new Error('HTTP ' + r.status);
        const d = await r.json();
        if (!Array.isArray(d.Purchases)) throw new Error('formato');
        apostas.push(...d.Purchases);
        if (!d.Purchases.length || (n + 1) * POR_PAGINA >= d.PurchasesCount) break;
        if (status === 'settled' && d.Purchases.every(b => new Date(b.CreationDate) < de)) break;
      }
    } catch { completo = false; }
    lendo = false;
    if (completo) ultima = Date.now();
    window.postMessage({brzvip: 'apostas', apostas, completo}, location.origin);
  }

  window.fetch = async (alvo, opcoes) => {
    let copia;
    try {
      const u = new URL(alvo instanceof Request ? alvo.url : String(alvo), location.href);
      // so a lista "Minhas apostas" (status e take); a busca de um bilhete so fica de fora
      if (u.origin === location.origin && LISTA.test(u.pathname) && u.searchParams.get('cashout') && !u.searchParams.get('purchaseId')) copia = new Request(alvo instanceof Request ? alvo.clone() : alvo, opcoes);
    } catch {}
    const r = await buscar(alvo, opcoes);
    if (copia?.method === 'GET' && r.ok) ler(copia.url, Object.fromEntries(copia.headers)).catch(() => {});
    return r;
  };
})();
