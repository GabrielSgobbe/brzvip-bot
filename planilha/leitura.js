// Le uma casa: abre as apostas dela numa aba ao fundo e fecha. Usado pela pagina (Atualizar tudo) e pela leitura automatica.
const historico = (c, E) => [...new Set(CASAS[c].extra && E.paginas[c] ? E.paginas[c] : CASAS[c].extra && E.links[c] ? [E.links[c].pagina] : [...CASAS[c].paginas, ...(E.paginas[c] || [])])].map(p => (E.sites[c] || CASAS[c].site) + p);

function esperar(onde, casa, desde, limite) {  // a casa terminou de ser lida? onde: lidas (apostas) ou saldos
  return new Promise(ok => {
    const fim = leu => { chrome.storage.onChanged.removeListener(ver); clearTimeout(t); ok(leu); };
    const ver = m => { const x = m[onde]?.newValue?.[casa]; if (x && x.quando >= desde) fim(true); };
    const t = setTimeout(() => fim(false), limite);
    chrome.storage.onChanged.addListener(ver);
  });
}
async function lerCasa(casa, E) {  // abre as apostas da casa numa aba ao fundo, le apostas e saldo e fecha so essa aba
  let leu = false, saldo = false;
  const base = (E.sites[casa] || CASAS[casa].site) + '/', curta = casa === 'Jogada7';
  const abrir = async (url, apostas) => {
    let aba;
    try {
      const desde = Date.now(), s = saldo || esperar('saldos', casa, desde, 20000), e = apostas && esperar('lidas', casa, desde, curta ? 15000 : 45000);
      aba = await chrome.tabs.create({url, active: false}); leu = await e || leu; saldo = await s;
    } catch {}
    if (aba) await chrome.tabs.remove(aba.id).catch(() => {});
  };
  if (CASAS[casa].extra && !E.paginas[casa]) {  // casa nova: abre o inicio para pegar o saldo e achar "Minhas apostas" no menu
    const l = esperar('links', casa, Date.now(), 20000); await abrir(base, false);
    if (E.links[casa] || await l) E.links = (await chrome.storage.local.get('links')).links;
  }
  for (const url of historico(casa, E)) await abrir(url, true);
  return {casa, leu, saldo};
}
async function guardarPonto(leituras) {
  const {saldos = {}, apostas = {}, lidas = {}, pontos = {}} = await chrome.storage.local.get(['saldos', 'apostas', 'lidas', 'pontos']), hoje = paraDia(new Date());
  const novos = Object.fromEntries(leituras.filter(l => l.saldo).map(l => [l.casa, saldos[l.casa].valor])), boas = leituras.filter(l => l.leu && lidas[l.casa].completo).map(l => l.casa);
  const ultimo = Object.keys(pontos).sort().at(-1), casas = retrato(novos, Object.values(apostas), boas, pontos[ultimo]?.casas);
  if (Object.keys(novos).length && Object.keys(casas).length) await chrome.storage.local.set({pontos: guardarRetrato(pontos, hoje, casas)});
}
