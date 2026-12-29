const $ = s => document.querySelector(s), rs = v => 'R$ ' + v.toLocaleString('pt-BR', {minimumFractionDigits: 2, maximumFractionDigits: 2});

function abrirCodigo(t) {  // so aceita o endereco do bot
  try {
    const [endereco, chave] = atob(t.trim().replace(/-/g, '+').replace(/_/g, '/')).split('|');
    return /^https:\/\/[a-z0-9-]+\.trycloudflare\.com$/.test(endereco) && /^[\w-]{40,}$/.test(chave) ? {endereco, chave} : null;
  } catch { return null; }
}

async function pagina() {
  const [aba] = await chrome.tabs.query({active: true, currentWindow: true});
  const host = aba?.url?.startsWith('https://') ? new URL(aba.url).hostname : null;
  return {aba, host, casa: host && nomeDe(host)};
}
const falar = (aba, tipo) => chrome.tabs.sendMessage(aba.id, {tipo}).catch(() => null);

async function pintar() {
  const {ligacao, lidos = {}, erro = '', sites = {}, atualizando = 0, falhas = []} = await chrome.storage.local.get(['ligacao', 'lidos', 'erro', 'sites', 'atualizando', 'falhas']);
  const rodando = Date.now() - atualizando < 60000;
  $('#ligar').hidden = !!ligacao; $('#ligada').hidden = !ligacao; $('#erro').textContent = ligacao ? erro : '';
  if (!ligacao) return;
  $('#lidos').replaceChildren(...Object.entries(lidos).map(([c, l]) => {
    const li = document.createElement('li'), a = document.createElement('span'), b = document.createElement('b');
    a.textContent = c + ' · ' + new Date(l.quando).toLocaleString('pt-BR', {day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit'}); b.textContent = rs(l.valor); li.append(a, b); return li;
  }));
  const {aba, host, casa} = await pagina(), nova = casa && !casaDe(host) && !sites[casa], e = casa && await falar(aba, 'estado');
  $('#atualizar').hidden = !casa;
  $('#escolher').hidden = !e || e.valor !== null;
  $('#sempre').hidden = !e || e.valor === null || await liberado(host); $('#sempre').dataset.site = casa ? siteDe(host) : '';
  $('#todas').hidden = !Object.keys(sites).length; $('#todas').disabled = rodando; $('#todas').textContent = rodando ? 'Atualizando…' : 'Atualizar todas as casas';
  $('#falhas').textContent = !rodando && falhas.length ? 'Não consegui ler: ' + falhas.join(', ') + '. Entre na conta e tente de novo.' : '';
  $('#pagina').textContent = !casa ? 'Abra uma das casas e entre na sua conta.' : e?.valor != null ? `${casa}: ${rs(e.valor)}` : nova ? `${casa} ainda não está na sua banca. Se for uma casa de aposta e você já entrou na conta, toque no botão para adicionar.` : `${casa}: entre na sua conta e toque no botão.`;
}

$('#salvar').onclick = async () => {
  const ligacao = abrirCodigo($('#codigo').value);
  if (!ligacao) { $('#erro').textContent = 'Código incompleto. Copie de novo no app.'; return; }
  await chrome.storage.local.set({ligacao, lidos: {}, erro: ''}); pintar();
};
$('#trocar').onclick = async () => { await chrome.storage.local.remove(['ligacao', 'lidos', 'erro']); pintar(); };
$('#escolher').onclick = async () => {
  const [aba] = await chrome.tabs.query({active: true, currentWindow: true});
  await chrome.tabs.sendMessage(aba.id, {tipo: 'escolher'}); window.close();
};
$('#atualizar').onclick = async () => {
  const b = $('#atualizar'), {aba, casa} = await pagina();
  b.disabled = true; b.textContent = 'Lendo…';
  if (!await falar(aba, 'estado')) {  // endereco novo, ou pagina aberta antes da extensao: comeca a ler agora, sem recarregar
    await chrome.scripting.executeScript({target: {tabId: aba.id}, files: ['casas.js', 'leitor.js']}).catch(() => {});
    await new Promise(r => setTimeout(r, 300));
  }
  const r = await falar(aba, 'atualizar');
  await pintar();
  b.disabled = false; b.textContent = r?.leu ? '✓ Saldo enviado' : 'Tentar de novo';
  if (!r?.leu) $('#pagina').textContent = `Não achei o saldo na ${casa}. Entre na conta e deixe o valor visível. Se ele já aparece, toque em "Mostrar onde está o saldo".`;
};
$('#sempre').onclick = e => chrome.permissions.request({origins: [`https://*.${e.target.dataset.site}/*`]}).then(() => pintar());
$('#todas').onclick = () => { chrome.runtime.sendMessage({tipo: 'todas'}); };
chrome.storage.onChanged.addListener(pintar);
pintar();
