// Guarda as apostas lidas neste navegador. Nada delas sai do computador.
importScripts('contas.js');
let fila = Promise.resolve();
const naVez = f => fila = fila.then(f, f);  // uma gravacao por vez: duas casas juntas nao apagam uma a outra

chrome.action.onClicked.addListener(async () => {
  const url = chrome.runtime.getURL('pagina.html'), [aberta] = await chrome.tabs.query({url});
  if (aberta) { chrome.tabs.update(aberta.id, {active: true}); chrome.windows.update(aberta.windowId, {focused: true}); } else chrome.tabs.create({url});
});

chrome.runtime.onMessage.addListener((m, quem) => {
  if (m.tipo !== 'apostas' || !quem.tab || !Array.isArray(m.apostas)) return;
  const u = new URL(quem.url), casa = casaDe(u.hostname);
  if (!casa) return;
  naVez(async () => {
    const {apostas = {}, lidas = {}, sites = {}, paginas = {}} = await chrome.storage.local.get(['apostas', 'lidas', 'sites', 'paginas']);
    for (const b of m.apostas) { const a = CASAS[casa].arrumar(b, casa); if (a) apostas[a.chave] = a; }
    lidas[casa] = {quando: Date.now(), completo: !!m.completo};
    sites[casa] = u.origin;  // o endereco em que a pessoa esta logada
    // na Jogada7 cada filtro (abertas, resolvidas...) e um endereco: guarda os que a pessoa ja abriu para ler de novo depois
    if (casa === 'Jogada7' && /^\/(apostas|conta\/historico)/.test(m.pagina)) paginas[casa] = [...new Set([m.pagina, ...(paginas[casa] || [])])].slice(0, 6);
    await chrome.storage.local.set({apostas, lidas, sites, paginas});
  });
});
