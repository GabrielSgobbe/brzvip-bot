// Roda dentro da pagina da casa. Quando a propria pagina pede "Minhas apostas", repete o mesmo pedido
// desde o comeco do mes passado (em aberto e resolvidas) e entrega so a lista. Nao clica, nao aposta e nao guarda o acesso.
(() => {
  const HISTORICO = /^https:\/\/[^/]*\.biahosted\.com\/.*\/WidgetReports\/widget(Expanded)?BetHistory(\?|$)/i;
  // os mesmos grupos que o site usa: em aberto e resolvidas. 14 = cashout parcial
  const GRUPOS = [[0, 10, 3, 17, 20, 14], [1, 8, 21, 2, 4, 18]];
  const MAX_PAGINAS = 100;
  const buscar = window.fetch.bind(window);
  let lendo = false, ultima = 0;

  async function ler(url, cabecalhos, corpo, resposta) {
    if (lendo || Date.now() - ultima < 15000) return;
    let base;
    try { base = JSON.parse(corpo); } catch { return; }
    if (!base || typeof base !== 'object' || base.eventId) return;
    lendo = true;
    const hoje = new Date(), de = new Date(hoje.getFullYear(), hoje.getMonth() - 1, 1);  // para fechar o mes atual e o anterior
    const ate = new Date(); ate.setHours(23, 59, 59, 999);
    const apostas = [];
    let completo = true;
    try {
      for (const statuses of GRUPOS) for (let pageNumber = 1; ; pageNumber++) {
        // sempre 10 por pagina, como o site: com 20 a casa responde uma lista vazia, sem erro
        const r = await buscar(url, {method: 'POST', headers: cabecalhos,
          body: JSON.stringify({...base, dateFrom: de.toISOString(), dateTo: ate.toISOString(), liveOnly: false, statuses, pageNumber, pageSize: 10})});
        if (!r.ok) throw new Error('HTTP ' + r.status);
        const d = await r.json();
        if (!Array.isArray(d.bets)) throw new Error('formato');
        apostas.push(...d.bets);
        if (d.isLastPage || !d.bets.length) break;
        if (pageNumber >= MAX_PAGINAS) { completo = false; break; }
      }
    } catch { completo = false; }
    try { if (!apostas.length && JSON.parse(resposta).bets.length) completo = false; } catch {}  // a pagina mostrou aposta e aqui veio vazio: tem algo errado
    lendo = false;
    if (completo) ultima = Date.now();
    window.postMessage({brzvip: 'apostas', apostas, completo}, location.origin);
  }

  window.fetch = async (alvo, opcoes) => {
    const url = alvo instanceof Request ? alvo.url : String(alvo);
    if (!HISTORICO.test(url)) return buscar(alvo, opcoes);
    let copia;
    try { copia = new Request(alvo instanceof Request ? alvo.clone() : alvo, opcoes); } catch {}
    const r = await buscar(alvo, opcoes);
    if (r.ok && copia?.method === 'POST') Promise.all([copia.text(), r.clone().text()]).then(([t, d]) => ler(url, Object.fromEntries(copia.headers), t, d)).catch(() => {});
    return r;
  };

  // algumas casas podem usar o jeito antigo de pedir dados
  const X = XMLHttpRequest.prototype, {open, setRequestHeader, send} = X, pedidos = new WeakMap();
  X.open = function (metodo, url, ...resto) { pedidos.set(this, {metodo, url: String(url), cab: {}}); return open.call(this, metodo, url, ...resto); };
  X.setRequestHeader = function (n, v) { const p = pedidos.get(this); if (p) p.cab[n] = v; return setRequestHeader.call(this, n, v); };
  X.send = function (corpo) {
    const p = pedidos.get(this);
    if (p && HISTORICO.test(p.url) && /^post$/i.test(p.metodo) && typeof corpo === 'string')
      this.addEventListener('load', () => { if (this.status === 200) ler(p.url, p.cab, corpo, typeof this.response === 'string' ? this.response : JSON.stringify(this.response)); });
    return send.call(this, corpo);
  };
})();
