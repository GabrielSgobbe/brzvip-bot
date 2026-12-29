const $ = s => document.querySelector(s), rs = v => v.toLocaleString('pt-BR', {style: 'currency', currency: 'BRL'}), pc = v => v === null ? '—' : v.toLocaleString('pt-BR', {style: 'percent', minimumFractionDigits: 1, maximumFractionDigits: 1});
const el = (tag, texto, classe) => { const e = document.createElement(tag); if (texto != null) e.textContent = texto; if (classe) e.className = classe; return e; };
const hora = t => new Date(t).toLocaleString('pt-BR', {day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit'});
const NOMES = {green: 'Green', red: 'Red', pendente: 'Pendente', cashout: 'Cashout', devolvida: 'Devolvida'};
let E = {}, lista = [], dias = [], falhas = {}, rodando = false;

function fechar(tabela, nome, grupos, rotulo) {  // uma linha por casa ou por dia, com o total no fim
  const linha = (n, r, tag = 'td') => {
    const tr = el('tr'), v = [n, r.total, r.green, r.red, r.pendente, rs(r.apostado), rs(r.voltou), rs(r.lucro), pc(r.acerto), pc(r.roi)];
    tr.append(...v.map((x, i) => el(tag, x, (i ? 'n ' : '') + (i === 7 ? r.lucro > 0 ? 'green' : r.lucro < 0 ? 'red' : '' : '')))); return tr;
  };
  const cab = el('tr'); cab.append(...[nome, 'Apostas', 'Green', 'Red', 'Pendente', 'Apostado', 'Voltou', 'Lucro', 'Acerto', 'ROI'].map((x, i) => el('th', x, i ? 'n' : '')));
  const thead = el('thead'), tbody = el('tbody'), tfoot = el('tfoot');
  thead.append(cab); tbody.append(...grupos.map(([k, r]) => linha(rotulo(k), r))); if (grupos.length > 1) tfoot.append(linha('Total', resumo(lista)));
  tabela.replaceChildren(thead, tbody, tfoot);
}

async function pintar() {
  E = {apostas: {}, lidas: {}, sites: {}, paginas: {}, ...await chrome.storage.local.get(['apostas', 'lidas', 'sites', 'paginas', 'grupo', 'ligacao'])};
  const todas = Object.values(E.apostas), grupo = E.grupo?.lista || null, hoje = paraDia(new Date()), tipo = $('#tipo').value;
  const atual = periodoDe(hoje, tipo), periodos = [...new Set([atual, ...todas.map(a => periodoDe(diaDe(a.criada), tipo))])].sort().reverse(), antes = $('#periodo').value;
  const AGORA = {dia: 'Hoje', semana: 'Esta semana', mes: 'Este mês'};
  $('#periodo').replaceChildren(...periodos.map(p => new Option(p === atual && AGORA[tipo] ? `${AGORA[tipo]} (${nomePeriodo(p, tipo)})` : nomePeriodo(p, tipo), p)));
  $('#periodo').value = periodos.includes(antes) ? antes : atual; $('#periodo').hidden = tipo === 'tudo';
  const periodo = $('#periodo').value;
  lista = emOrdem(todas.filter(a => periodoDe(diaDe(a.criada), tipo) === periodo));
  dias = separar(lista, a => diaDe(a.criada)).sort(([x], [y]) => x < y ? -1 : 1);
  $('#copiar').textContent = tipo === 'dia' ? 'Copiar para a planilha' : 'Copiar fechamento';
  $('#fechamento').hidden = !lista.length; $('#blocoDias').hidden = tipo === 'dia';
  fechar($('#porCasa'), 'Casa', separar(lista, a => a.casa), x => x);
  fechar($('#porDia'), 'Dia', dias, d => nomePeriodo(d, 'dia'));

  const r = resumo(lista), quadro = (nome, valor, classe, extra) => { const d = el('div'); d.append(el('span', nome), el('b', valor, classe)); if (extra) d.append(el('small', extra)); return d; };
  $('#numeros').replaceChildren(
    quadro('Apostado', rs(r.apostado), '', `${r.total} ${r.total === 1 ? 'aposta' : 'apostas'}`), quadro('Já voltou', rs(r.voltou)),
    quadro('Ainda pode voltar', rs(r.possivel), '', `${r.pendente} em aberto, ${rs(r.aberto)}`), quadro('Lucro', rs(r.lucro), r.lucro > 0 ? 'green' : r.lucro < 0 ? 'red' : ''),
    quadro('Acerto', pc(r.acerto), '', `${r.green} green, ${r.red} red`), quadro('ROI', pc(r.roi)));
  $('#copiar').disabled = $('#baixar').disabled = !lista.length;

  $('#tabela').hidden = !lista.length;
  $('#tabela tbody').replaceChildren(...lista.map(a => {
    const tr = el('tr'), aposta = el('td', curto(a)), c = conferir(a, grupo), l = lucro(a);
    if (a.gratis) aposta.append(' (GRÁTIS)');
    aposta.append(el('small', `${[...new Set(a.jogos.map(j => j.jogo))].join(' / ')} · ${hora(instante(a.criada))}`));
    const volta = el('td', a.situacao === 'pendente' ? '' : rs(a.voltou), 'n');
    if (a.situacao === 'pendente') volta.append(el('span', 'até ' + rs(a.possivel), 'fraco'));
    tr.append(el('td', a.casa), aposta, el('td', a.odd.toLocaleString('pt-BR', {minimumFractionDigits: 2, maximumFractionDigits: 2}), 'n'), el('td', rs(a.valor), 'n'), el('td', NOMES[a.situacao], a.situacao),
      volta, el('td', a.situacao === 'pendente' ? '' : rs(l), 'n ' + (l > 0 ? 'green' : l < 0 ? 'red' : '')), el('td', c.texto, c.tipo));
    return tr;
  }));

  const perdidas = grupo && tipo === 'dia' ? semApostar(grupo, todas, periodo) : [];
  $('#fora').hidden = !perdidas.length;
  $('#fora summary').textContent = `Saiu no grupo e você não apostou: ${perdidas.length}`;
  $('#perdidas').replaceChildren(...perdidas.map(g => { const li = el('li'); li.append(el('b', g.odd.toLocaleString('pt-BR', {minimumFractionDigits: 2})), el('span', g.pernas.map(p => `${p.escolha} (${p.mercado})`).join(' + ')), el('span', `${g.jogo} · ${g.casas.join(', ')}`, 'fraco')); return li; }));

  $('#casas').replaceChildren(...Object.keys(CASAS).map(c => {
    const li = el('li'), x = E.lidas[c], a = el('a', 'Abrir minhas apostas'); a.href = historico(c)[0]; a.target = '_blank'; a.rel = 'noreferrer';
    li.append(el('b', c), el('span', (falhas[c] ? c === 'Jogada7' ? 'Nenhuma aposta apareceu. Se você não apostou nela, está certo. ' : 'Não consegui ler agora. Entre na sua conta e tente de novo. ' : '') + (x ? `${todas.filter(a => a.casa === c).length} apostas, lida em ${hora(x.quando)}${x.completo ? '' : ', mas a lista veio incompleta'}` : falhas[c] ? '' : 'Ainda não lida'), falhas[c] || x && !x.completo ? 'pendente' : 'fraco'), a);
    return li;
  }));
  $('#ligado').textContent = !E.ligacao ? 'Sem o código, as apostas aparecem do mesmo jeito, mas sem a comparação com o grupo.' : E.grupo ? `Ligado. ${E.grupo.lista.length} odds do grupo, recebidas em ${hora(E.grupo.quando)}.` : 'Código salvo. Toque em Atualizar tudo.';
  if (!rodando && !todas.length && !$('#aviso').textContent) $('#aviso').textContent = 'Entre na sua conta em cada casa e toque em Atualizar tudo.';
}
const historico = c => [...new Set([...CASAS[c].paginas, ...(E.paginas[c] || [])])].map(p => (E.sites[c] || CASAS[c].site) + p);

function esperar(casa, desde, limite) {  // a casa terminou de ser lida?
  return new Promise(ok => {
    const fim = leu => { chrome.storage.onChanged.removeListener(ver); clearTimeout(t); ok(leu); };
    const ver = m => { const x = m.lidas?.newValue?.[casa]; if (x && x.quando >= desde) fim(true); };
    const t = setTimeout(() => fim(false), limite);
    chrome.storage.onChanged.addListener(ver);
  });
}
async function lerCasa(casa) {  // abre as apostas da casa numa aba ao fundo, le e fecha so essa aba
  let leu = false;
  for (const url of historico(casa)) {
    let aba;
    try { const e = esperar(casa, Date.now(), casa === 'Jogada7' ? 15000 : 45000); aba = await chrome.tabs.create({url, active: false}); leu = await e || leu; } catch {}
    if (aba) await chrome.tabs.remove(aba.id).catch(() => {});
  }
  if (leu) delete falhas[casa]; else falhas[casa] = true;
}
async function lerGrupo() {
  if (!E.ligacao) return '';
  try {
    const r = await fetch(E.ligacao.endereco + '/api/grupo', {credentials: 'omit', headers: {'X-Extensao': E.ligacao.chave}});
    if (r.status === 401 || r.status === 403) return ' O código do grupo não vale mais. Gere outro no app.';
    if (!r.ok) return r.status === 404 ? ' O bot do servidor ainda não tem a comparação com o grupo.' : ' O bot não respondeu, a comparação ficou com os dados de antes.';
    await chrome.storage.local.set({grupo: {quando: Date.now(), lista: (await r.json()).grupo}});
    return '';
  } catch { return ' Não achei o bot. Se continuar, gere outro código no app.'; }
}

$('#atualizar').onclick = async () => {
  if (rodando) return;
  rodando = true; $('#atualizar').disabled = true; $('#atualizar').textContent = 'Lendo…';
  $('#aviso').textContent = 'Lendo as casas. Vão abrir abas ao fundo, que fecham sozinhas.';
  const [erro] = await Promise.all([lerGrupo(), ...Object.keys(CASAS).map(lerCasa)]);
  rodando = false; $('#atualizar').disabled = false; $('#atualizar').textContent = 'Atualizar tudo';
  const ruins = Object.keys(falhas).filter(c => c !== 'Jogada7'), vazia = falhas.Jogada7 ? ' Na Jogada7 não apareceu nenhuma aposta.' : '';
  $('#aviso').textContent = (ruins.length ? `Não consegui ler: ${ruins.join(', ')}. Entre na conta e tente de novo.` : 'Tudo lido.') + vazia + erro;
  pintar();
};
function baixar() {
  const tipo = $('#tipo').value, p = $('#periodo').value, a = el('a');
  a.href = URL.createObjectURL(gerarPlanilha(tipo === 'tudo' ? 'Todas as apostas lidas' : nomePeriodo(p, tipo), lista, E.grupo?.lista || null));
  a.download = `Minhas apostas ${tipo === 'tudo' ? 'tudo' : p}.xlsx`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 60000);
  $('#aviso').textContent = `Planilha salva na pasta Downloads: ${a.download}`;
}
$('#baixar').onclick = baixar;
$('#copiar').onclick = async () => {
  const dia = $('#tipo').value === 'dia';
  await navigator.clipboard.writeText(dia ? linhas(lista) : linhasFechamento(dias));
  $('#aviso').textContent = dia ? `${lista.length} ${lista.length === 1 ? 'linha copiada' : 'linhas copiadas'}. Na planilha, clique na célula B12 do dia e cole (Ctrl+V).` : 'Fechamento copiado, uma linha por dia. Cole numa aba vazia da planilha (Ctrl+V).';
};
$('#tipo').onchange = pintar; $('#periodo').onchange = pintar;
$('#ligar').onsubmit = async e => {
  e.preventDefault();
  let l = null;
  try {
    const [endereco, chave] = atob($('#codigo').value.trim().replace(/-/g, '+').replace(/_/g, '/')).split('|');
    if (/^https:\/\/[a-z0-9-]+\.trycloudflare\.com$/.test(endereco) && /^[\w-]{40,}$/.test(chave)) l = {endereco, chave};  // so aceita o endereco do bot
  } catch {}
  if (!l) { $('#aviso').textContent = 'Código incompleto. Copie de novo no app.'; return; }
  await chrome.storage.local.set({ligacao: l}); E.ligacao = l; $('#codigo').value = '';
  $('#aviso').textContent = await lerGrupo() || 'Ligado ao grupo.'; pintar();
};
$('#endereco').onsubmit = async e => {
  e.preventDefault();
  let u = null; const v = $('#novo').value.trim();
  try { u = new URL(/^https?:/.test(v) ? v : 'https://' + v); } catch {}
  const casa = u && casaDe(u.hostname);
  if (!casa) { $('#aviso').textContent = 'Esse endereço não parece ser de uma das casas do grupo.'; return; }
  const site = siteDe(u.hostname), alvo = [`https://*.${site}/*`];
  if (!chrome.runtime.getManifest().content_scripts.some(s => s.matches.includes(alvo[0]))) {
    if (!await chrome.permissions.request({origins: alvo})) return;
    const ids = ['gancho-' + site, 'ponte-' + site];
    await chrome.scripting.unregisterContentScripts({ids}).catch(() => {});
    await chrome.scripting.registerContentScripts([{id: ids[0], matches: alvo, js: [CASAS[casa].gancho], world: 'MAIN', runAt: 'document_start'}, {id: ids[1], matches: alvo, js: ['ponte.js'], runAt: 'document_start'}]);
  }
  await chrome.storage.local.set({sites: {...E.sites, [casa]: 'https://' + u.hostname}});
  $('#novo').value = ''; $('#aviso').textContent = `Endereço da ${casa} salvo.`;
};
chrome.storage.onChanged.addListener(pintar);
if (location.hash === '#recarregar') chrome.runtime.reload();  // depois de trocar os arquivos da extensao
else pintar().then(async () => {
  if (location.hash !== '#fechar-mes') return;  // atalho: le tudo e ja baixa a planilha do mes
  $('#tipo').value = 'mes'; await $('#atualizar').onclick(); await pintar();
  const aviso = $('#aviso').textContent;
  if (lista.length) { baixar(); $('#aviso').textContent += '. ' + aviso; }
});
