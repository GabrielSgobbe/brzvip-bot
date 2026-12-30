// Liga a leitura num endereco que nao veio de fabrica. So funciona onde a pessoa ja deu a permissao.
const deFabrica = site => chrome.runtime.getManifest().content_scripts.some(s => s.matches.includes(`https://*.${site}/*`));
async function ligarSite(host) {
  const site = siteDe(host), matches = [`https://*.${site}/*`], casa = casaDe(host), allFrames = !!CASAS[casa]?.quadros;
  if (!casa || deFabrica(site) || !await chrome.permissions.contains({origins: matches})) return;
  const s = [{id: 'gancho-' + site, matches, js: [CASAS[casa].gancho], world: 'MAIN', allFrames, runAt: 'document_start'}, {id: 'ponte-' + site, matches, js: ['ponte.js'], allFrames, runAt: 'document_start'}, {id: 'saldo-' + site, matches, js: ['saldo.js']}];
  await desligarSite(host);
  await chrome.scripting.registerContentScripts(s);
}
async function desligarSite(host) {
  const site = siteDe(host), ids = ['gancho-', 'ponte-', 'saldo-'].map(x => x + site), ha = (await chrome.scripting.getRegisteredContentScripts({ids})).map(x => x.id);
  if (ha.length) await chrome.scripting.unregisterContentScripts({ids: ha});
}
