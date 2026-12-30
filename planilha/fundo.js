// Guarda as apostas lidas neste navegador e manda para o app do dono, so com o codigo dele. Le as casas sozinho enquanto o navegador esta aberto.
importScripts('contas.js', 'ligar.js', 'leitura.js');
let fila = Promise.resolve();
const naVez = f => fila = fila.then(f, f);  // uma gravacao por vez: duas casas juntas nao apagam uma a outra

async function achar(u) { juntarExtras((await chrome.storage.local.get('extras')).extras); return casaDe(u.hostname); }
async function guardarSaldo(u, valor) {
  const casa = await achar(u); if (!casa) return;
  const {saldos = {}, sites = {}} = await chrome.storage.local.get(['saldos', 'sites']);
  if (saldos[casa] && saldos[casa].valor !== valor) chrome.alarms.create('casa:' + casa, {delayInMinutes: .5});  // apostou, ou uma aposta fechou
  await chrome.storage.local.set({saldos: {...saldos, [casa]: {valor, quando: Date.now()}}, sites: {...sites, [casa]: u.origin}});
}

// ---------- mandar para o app ----------
async function mandar(so) {
  const {ligacao, apostas = {}} = await chrome.storage.local.get(['ligacao', 'apostas']);
  if (!ligacao) return;
  const lista = Object.values(apostas).filter(a => !so || a.casa === so);
  let erro = '';
  try {
    for (let i = 0; i < lista.length && !erro; i += 100) {
      const r = await fetch(ligacao.endereco + '/api/apostas', {method: 'POST', credentials: 'omit', headers: {'X-Extensao': ligacao.chave}, body: JSON.stringify({apostas: lista.slice(i, i + 100)})});
      if (!r.ok) erro = r.status === 401 || r.status === 403 ? 'O código não vale mais. Gere outro no app e cole aqui.' : 'O bot não aceitou as apostas agora. Tento de novo na próxima leitura.';
    }
  } catch { erro = 'Não achei o bot. Se continuar, gere outro código no app e cole aqui.'; }
  await chrome.storage.local.set({envio: {quando: Date.now(), erro}});
}

// ligacao.json: arquivo so deste computador, usado uma vez para ligar ao app sem colar o codigo. Depois de lido, apague.
chrome.storage.local.get('ligacao').then(async ({ligacao}) => {
  if (ligacao) return;
  const {endereco, chave} = await (await fetch(chrome.runtime.getURL('ligacao.json'))).json();
  if (!/^https:\/\/[a-z0-9-]+\.trycloudflare\.com$/.test(endereco) || !/^[\w-]{40,}$/.test(chave)) return;
  await chrome.storage.local.set({ligacao: {endereco, chave}});
  await mandar();
}).catch(() => {});  // o normal e o arquivo nao existir

// ---------- ler sozinho ----------
async function lerSozinho(so) {
  await navigator.locks.request('leitura', {ifAvailable: true}, async livre => {
    if (!livre) return;
    const E = {lidas: {}, sites: {}, paginas: {}, links: {}, saldos: {}, ...await chrome.storage.local.get(['lidas', 'sites', 'paginas', 'links', 'extras', 'saldos', 'automatico'])};
    if (E.automatico === false || !(await chrome.windows.getAll()).length) return;
    juntarExtras(E.extras);
    const acordado = setInterval(() => chrome.runtime.getPlatformInfo(), 20000), leituras = [];  // o navegador desliga a extensao parada ha 30 segundos
    try {
      // so as casas que a pessoa usa, uma de cada vez: nao enche o navegador de abas
      for (const c of Object.keys(CASAS).filter(c => so ? c === so : E.lidas[c] || E.saldos[c])) { leituras.push(await lerCasa(c, E)); await chrome.alarms.clear('casa:' + c); }
      await guardarPonto(leituras);
    } finally { clearInterval(acordado); }
  });
}
chrome.alarms.get('todas').then(a => a || chrome.alarms.create('todas', {delayInMinutes: 1, periodInMinutes: 15}));
chrome.alarms.onAlarm.addListener(a => a.name === 'todas' ? lerSozinho() : a.name.startsWith('casa:') && lerSozinho(a.name.slice(5)));

// o navegador esquece as casas colocadas pelo link quando a extensao muda de versao: liga de novo
chrome.runtime.onInstalled.addListener(async () => {
  const {extras = {}, sites = {}} = await chrome.storage.local.get(['extras', 'sites']);
  juntarExtras(extras);
  for (const url of [...Object.values(extras), ...Object.values(sites)]) await ligarSite(new URL(url).hostname).catch(() => {});
});

chrome.action.onClicked.addListener(async () => {
  const url = chrome.runtime.getURL('pagina.html'), [aberta] = await chrome.tabs.query({url});
  if (aberta) { chrome.tabs.update(aberta.id, {active: true}); chrome.windows.update(aberta.windowId, {focused: true}); } else chrome.tabs.create({url});
});

chrome.runtime.onMessage.addListener((m, quem) => {
  if (m.tipo === 'mandar') { mandar(); return; }
  if (m.tipo === 'saldo') { if (quem.tab && Number.isFinite(m.valor)) naVez(() => guardarSaldo(new URL(quem.url), m.valor)); return; }
  if (m.tipo === 'link') { if (quem.tab && typeof m.pagina === 'string' && m.pagina.startsWith('/')) naVez(async () => {
    const casa = await achar(new URL(quem.url)), {links = {}} = await chrome.storage.local.get('links');
    if (CASAS[casa]?.extra) await chrome.storage.local.set({links: {...links, [casa]: {pagina: m.pagina, quando: Date.now()}}});
  }); return; }
  if (m.tipo !== 'apostas' || !quem.tab || !Array.isArray(m.apostas)) return;
  const u = new URL(quem.url);
  naVez(async () => {
    const casa = await achar(u); if (!casa) return;
    const {apostas = {}, lidas = {}, sites = {}, paginas = {}} = await chrome.storage.local.get(['apostas', 'lidas', 'sites', 'paginas']);
    for (const b of m.apostas) { const a = CASAS[casa].arrumar(b, casa); if (a) apostas[a.chave] = a; }
    lidas[casa] = {quando: Date.now(), completo: !!m.completo};
    sites[casa] = u.origin;  // o endereco em que a pessoa esta logada
    // na Jogada7 cada filtro (abertas, resolvidas...) e um endereco: guarda os que a pessoa ja abriu para ler de novo depois
    if (casa === 'Jogada7' && /^\/(apostas|conta\/historico)/.test(m.pagina)) paginas[casa] = [...new Set([m.pagina, ...(paginas[casa] || [])])].slice(0, 6);
    if (CASAS[casa].extra) paginas[casa] = [m.pagina];  // casa colocada pelo link: aprende onde fica o historico dela
    await chrome.storage.local.set({apostas, lidas, sites, paginas});
    mandar(casa);
  });
});
