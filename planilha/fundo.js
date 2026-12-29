// Guarda as apostas lidas neste navegador. Nada delas sai do computador.
importScripts('contas.js', 'ligar.js');
let fila = Promise.resolve();
const naVez = f => fila = fila.then(f, f);  // uma gravacao por vez: duas casas juntas nao apagam uma a outra

async function achar(u) { juntarExtras((await chrome.storage.local.get('extras')).extras); return casaDe(u.hostname); }
async function guardarSaldo(u, valor) {
  const casa = await achar(u); if (!casa) return;
  const {saldos = {}, sites = {}} = await chrome.storage.local.get(['saldos', 'sites']);
  await chrome.storage.local.set({saldos: {...saldos, [casa]: {valor, quando: Date.now()}}, sites: {...sites, [casa]: u.origin}});
}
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
  });
});
