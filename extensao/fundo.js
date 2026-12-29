// Recebe o saldo lido na pagina e manda para o bot, com o codigo da pessoa.
importScripts('casas.js');
const enviando = new Set(), abertas = new Map();  // abertas: aba que nos abrimos so para ler -> avisa que leu

let fila = Promise.resolve();
const naVez = f => fila = fila.then(f, f);  // uma gravacao por vez: duas casas juntas nao apagam uma a outra

async function mandar(casa, valor, forcar) {
  const {ligacao, lidos = {}} = await chrome.storage.local.get(['ligacao', 'lidos']);
  const antes = lidos[casa];
  if (!ligacao || enviando.has(casa)) return;
  if (!forcar && antes && antes.valor === valor && Date.now() - antes.quando < 300000) return;  // igual: no maximo a cada 5 minutos
  enviando.add(casa);
  let erro = '';
  try {
    const r = await fetch(ligacao.endereco + '/api/saldo', {method: 'POST', credentials: 'omit', headers: {'Content-Type': 'application/json', 'X-Extensao': ligacao.chave}, body: JSON.stringify({casa, saldo: valor})});
    if (r.status === 401) erro = 'O código não vale mais. Gere outro no app e cole aqui.';
    else if (r.status === 403) erro = 'Seu acesso à banca terminou. Fale com o dono do grupo.';
    else if (!r.ok) erro = 'O bot não respondeu agora. Se continuar, gere outro código no app.';
  } catch { erro = 'Não achei o bot. Se continuar, gere outro código no app.'; }
  finally { enviando.delete(casa); }
  await naVez(async () => {
    const atual = (await chrome.storage.local.get('lidos')).lidos || {};
    if (!erro) atual[casa] = {valor, quando: Date.now()};
    await chrome.storage.local.set({erro, lidos: atual});
  });
  return !erro;
}

async function guardarSite(casa, origem) {  // o endereco que a pessoa usa em cada casa
  const {sites = {}} = await chrome.storage.local.get('sites');
  if (sites[casa] !== origem) await chrome.storage.local.set({sites: {...sites, [casa]: origem}});
}

async function atualizarTodas() {  // abre cada casa ja usada numa aba ao fundo, le o saldo e fecha so essa aba
  const {sites = {}, atualizando} = await chrome.storage.local.get(['sites', 'atualizando']);
  if (atualizando && Date.now() - atualizando < 60000) return;
  await chrome.storage.local.set({atualizando: Date.now(), falhas: []});
  const falhas = [];
  const pode = [];  // casa que a pessoa nao deixou no automatico: so pelo botao da pagina
  for (const s of Object.entries(sites)) if (await liberado(new URL(s[1]).hostname)) pode.push(s);
  await Promise.all(pode.map(async ([casa, origem]) => {
    let aba;
    try {
      aba = await chrome.tabs.create({url: origem + '/', active: false});
      const leu = await new Promise(r => { abertas.set(aba.id, () => r(true)); setTimeout(() => r(false), 25000); });
      if (!leu) falhas.push(casa);
    } catch { falhas.push(casa); }
    if (aba) { abertas.delete(aba.id); await chrome.tabs.remove(aba.id).catch(() => {}); }
  }));
  await chrome.storage.local.set({atualizando: 0, falhas});
}

async function ativar(origens) {  // casa nova que a pessoa deixou no automatico
  for (const o of origens) {
    const site = siteDe(new URL(o.replace('*.', '')).hostname);
    if (conhecido(site) || site.startsWith('trycloudflare.')) continue;
    const s = {id: 'casa-' + site, matches: [`https://*.${site}/*`], js: ['casas.js', 'leitor.js'], persistAcrossSessions: true};
    await chrome.scripting.registerContentScripts([s]).catch(() => {});  // ja registrado
  }
}
chrome.permissions.onAdded.addListener(p => ativar(p.origins || []));
chrome.runtime.onInstalled.addListener(async () => ativar(((await chrome.permissions.getAll()).origins || []).filter(o => /^https:\/\/\*\.[^*]+$/.test(o))));

chrome.runtime.onMessage.addListener((m, quem) => {
  if (m.tipo === 'todas' && !quem.tab) { atualizarTodas(); return; }
  if (m.tipo !== 'saldo' || !quem.tab || typeof m.valor !== 'number') return;
  const u = new URL(quem.url), casa = nomeDe(u.hostname);
  naVez(() => guardarSite(casa, u.origin));
  mandar(casa, m.valor, m.forcar || abertas.has(quem.tab.id)).then(foi => foi && abertas.get(quem.tab.id)?.());
});
