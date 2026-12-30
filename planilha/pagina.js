const $ = s => document.querySelector(s), rs = v => v.toLocaleString('pt-BR', {style: 'currency', currency: 'BRL'}), pc = v => v === null ? '—' : v.toLocaleString('pt-BR', {style: 'percent', minimumFractionDigits: 1, maximumFractionDigits: 1});
const el = (tag, texto, classe) => { const e = document.createElement(tag); if (texto != null) e.textContent = texto; if (classe) e.className = classe; return e; };
const hora = t => new Date(t).toLocaleString('pt-BR', {day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit'});
const NOMES = {green: 'Green', red: 'Red', pendente: 'Pendente', cashout: 'Cashout', devolvida: 'Devolvida'};
let E = {}, lista = [], noPeriodo = [], dias = [], falhas = {}, rodando = false;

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

const quadro = (nome, valor, classe, extra) => { const d = el('div'); d.append(el('span', nome), el('b', valor, classe)); if (extra) d.append(el('small', extra)); return d; };
const sinal = v => v > 0 ? 'green' : v < 0 ? 'red' : '';
const tipoDe = a => a.jogos.length > 1 ? 'Múltipla' : 'Simples';
const odd2 = v => v.toLocaleString('pt-BR', {minimumFractionDigits: 2, maximumFractionDigits: 2});
const NOVA = 'Só li o saldo. Abra "Minhas apostas" dentro dela uma vez e tente de novo. Se continuar assim, o sistema dessa casa é outro e as apostas dela não dão para ler.';

let tela = 'resumo', ordem = {coluna: 1, desce: true};
function abrirTela(t) {
  tela = t; if (!rodando) $('#aviso').textContent = '';
  document.querySelectorAll('section[data-tela]').forEach(s => s.hidden = s.dataset.tela !== t);
  document.querySelectorAll('nav button').forEach(b => b.setAttribute('aria-selected', b.dataset.tela === t));
  $('#quando').hidden = $('#filtros').hidden = $('#pdf').hidden = $('#baixar').hidden = $('#copiar').hidden = t === 'saldo' || t === 'lugares';
  if (t === 'saldo') pintarSaldo();  // o grafico precisa da largura da tela
}
document.querySelectorAll('nav button').forEach(b => b.onclick = () => abrirTela(b.dataset.tela));

function cartoes(lista) {
  const r = resumo(lista), melhor = lista.filter(a => lucro(a) > 0).reduce((m, a) => !m || lucro(a) > lucro(m) ? a : m, null);
  return [quadro('Apostado', rs(r.apostado), '', `${r.total} ${r.total === 1 ? 'aposta' : 'apostas'}`), quadro('Já voltou', rs(r.voltou)),
    quadro('Ainda pode voltar', rs(r.possivel), '', `${r.pendente} em aberto, ${rs(r.aberto)}`), quadro('Lucro', rs(r.lucro), sinal(r.lucro)),
    quadro('Acerto', pc(r.acerto), '', `${r.green} green, ${r.red} red`), quadro('ROI', pc(r.roi)),
    quadro('Aposta média', r.total ? rs(centavos(r.apostado / r.total)) : '—', '', r.total ? `Odd média ${odd2(lista.reduce((t, a) => t + a.odd, 0) / r.total)}` : ''), quadro('Maior lucro', melhor ? rs(lucro(melhor)) : '—', '', melhor?.casa)];
}

async function pintar() {
  E = {apostas: {}, lidas: {}, sites: {}, paginas: {}, extras: {}, saldos: {}, pontos: {}, links: {}, ...await chrome.storage.local.get(['apostas', 'lidas', 'sites', 'paginas', 'grupo', 'ligacao', 'extras', 'saldos', 'pontos', 'links'])};
  juntarExtras(E.extras);
  const todas = Object.values(E.apostas).filter(a => CASAS[a.casa]), grupo = E.grupo?.lista || null, hoje = paraDia(new Date()), tipo = $('#tipo').value;
  const atual = periodoDe(hoje, tipo), periodos = [...new Set([atual, ...todas.map(a => periodoDe(diaDe(a.criada), tipo))])].sort().reverse(), antes = $('#periodo').value;
  const AGORA = {dia: 'Hoje', semana: 'Esta semana', mes: 'Este mês'};
  $('#periodo').replaceChildren(...periodos.map(p => new Option(p === atual && AGORA[tipo] ? `${AGORA[tipo]} (${nomePeriodo(p, tipo)})` : nomePeriodo(p, tipo), p)));
  $('#periodo').value = periodos.includes(antes) ? antes : atual; $('#periodo').hidden = tipo === 'tudo' || tipo === 'datas'; $('#datas').hidden = tipo !== 'datas';
  const periodo = $('#periodo').value, de = $('#de').value || '0', ate = $('#ate').value || '9';
  noPeriodo = emOrdem(todas.filter(a => { const d = diaDe(a.criada); return tipo === 'datas' ? d >= de && d <= ate : periodoDe(d, tipo) === periodo; }));
  pintarFiltros(); lista = filtrar(noPeriodo);  // o filtro vale para tudo: resumo, tabela, PDF e Excel
  dias = separar(lista, a => diaDe(a.criada)).sort(([x], [y]) => x < y ? -1 : 1);
  $('#copiar').textContent = tipo === 'dia' ? 'Copiar para a planilha' : 'Copiar fechamento';
  $('#fechamento').hidden = !lista.length; $('#blocoDias').hidden = tipo === 'dia';
  fechar($('#porCasa'), 'Casa', separar(lista, a => a.casa), x => x);
  fechar($('#porDia'), 'Dia', dias, d => nomePeriodo(d, 'dia'));
  const faixas = FAIXAS.map(f => f[1]);
  fechar($('#porOdd'), 'Odd', separar(lista, faixaDe).sort(([x], [y]) => faixas.indexOf(x) - faixas.indexOf(y)), x => x);
  fechar($('#porTipo'), 'Tipo', separar(lista, tipoDe).sort(([x], [y]) => x < y ? 1 : -1), x => x);

  $('#numeros').replaceChildren(...cartoes(lista));
  $('#copiar').disabled = $('#pdf').disabled = $('#baixar').disabled = !lista.length;
  pintarTabela();

  const perdidas = grupo && tipo === 'dia' ? semApostar(grupo, todas, periodo) : [];
  $('#fora').hidden = !perdidas.length;
  $('#fora summary').textContent = `Saiu no grupo e você não apostou: ${perdidas.length}`;
  $('#perdidas').replaceChildren(...perdidas.map(g => { const li = el('li'); li.append(el('b', odd2(g.odd)), el('span', g.pernas.map(p => `${p.escolha} (${p.mercado})`).join(' + ')), el('span', `${g.jogo} · ${g.casas.join(', ')}`, 'fraco')); return li; }));

  if (tela === 'saldo') pintarSaldo();
  pintarCasas(todas);
  $('#ligado').textContent = !E.ligacao ? 'Sem o código, as apostas aparecem do mesmo jeito, mas sem a comparação com o grupo.' : E.grupo ? `Ligado. ${E.grupo.lista.length} odds do grupo, recebidas em ${hora(E.grupo.quando)}.` : 'Código salvo. Toque em Atualizar tudo.';
  if (!rodando && !todas.length && !$('#aviso').textContent) $('#aviso').textContent = 'Entre na sua conta em cada casa e toque em Atualizar tudo.';
}

// ---------- Apostas: tabela no jeito de planilha ----------
const COLUNAS = [  // [titulo, valor para ordenar, e numero?]
  ['Data', a => +instante(a.criada)], ['Casa', a => a.casa], ['Aposta', a => curto(a)], ['Odd', a => a.odd, 1], ['Valor', a => a.valor, 1], ['Resultado', a => NOMES[a.situacao]],
  ['Voltou', a => a.voltou, 1], ['Pode voltar', a => a.possivel, 1], ['Lucro', a => lucro(a), 1], ['No grupo', a => conferir(a, E.grupo?.lista || null).texto],
];
function pintarFiltros() {  // as casas e faixas mudam com o tempo; a escolha da pessoa fica
  const encher = (s, nome, itens) => { const v = $(s).value; $(s).replaceChildren(new Option(nome, ''), ...itens.map(x => new Option(x, x))); $(s).value = itens.includes(v) ? v : ''; };
  encher('#fCasa', 'Todas as casas', Object.keys(CASAS)); encher('#fOdd', 'Todas as odds', FAIXAS.map(f => f[1]));
  $('#fGrupo').hidden = !E.grupo; if (!E.grupo) $('#fGrupo').value = '';
}
const FILTROS = ['#busca', '#fCasa', '#fSituacao', '#fOdd', '#fTipo', '#fGrupo'];
function filtrar(lista) {
  const palavras = simples($('#busca').value).split(' ').filter(Boolean), casa = $('#fCasa').value, sit = $('#fSituacao').value, odd = $('#fOdd').value, tipo = $('#fTipo').value, g = $('#fGrupo').value;
  return lista.filter(a => (!casa || a.casa === casa) && (!sit || a.situacao === sit) && (!odd || faixaDe(a) === odd) && (!tipo || tipoDe(a) === tipo)
    && (!g || (g === 'sim' ? !!conferir(a, E.grupo.lista).g : conferir(a, E.grupo.lista).tipo === 'fora'))
    && (!palavras.length || (t => palavras.every(p => t.includes(p)))(simples([a.casa, curto(a), a.id, ...a.jogos.flatMap(j => [j.jogo, ...j.pernas.flatMap(p => [p.mercado, p.escolha])])].join(' ')))));
}
function pintarTabela() {
  const valor = COLUNAS[ordem.coluna - 1][1], comparar = (x, y) => typeof x === 'string' ? x.localeCompare(y, 'pt-BR') : x - y;
  const ver = [...lista].sort((a, b) => comparar(valor(a), valor(b)) * (ordem.desce ? -1 : 1) || instante(b.criada) - instante(a.criada)), r = resumo(ver), cab = el('tr');
  cab.append(el('th', ''), ...COLUNAS.map(([nome, , num], i) => {
    const th = el('th', null, num ? 'n' : ''), b = el('button', nome + (ordem.coluna === i + 1 ? ordem.desce ? ' ↓' : ' ↑' : ''));
    if (ordem.coluna === i + 1) th.setAttribute('aria-sort', ordem.desce ? 'descending' : 'ascending');
    b.onclick = () => { ordem = {coluna: i + 1, desce: ordem.coluna === i + 1 ? !ordem.desce : !!num || !i}; pintarTabela(); $('#tabela thead').querySelectorAll('button')[i].focus(); };
    th.append(b); return th;
  }));
  $('#tabela thead').replaceChildren(cab);
  $('#tabela tbody').replaceChildren(...ver.map((a, i) => {
    const tr = el('tr'), aposta = el('td', curto(a) + (a.gratis ? ' (GRÁTIS)' : '')), c = conferir(a, E.grupo?.lista || null), pend = a.situacao === 'pendente';
    aposta.append(el('small', [...new Set(a.jogos.map(j => j.jogo))].join(' / ')));
    tr.append(el('td', i + 1, 'n fraco'), el('td', hora(instante(a.criada))), el('td', a.casa), aposta, el('td', odd2(a.odd), 'n'), el('td', rs(a.valor), 'n'), el('td', NOMES[a.situacao], a.situacao),
      el('td', pend ? '' : rs(a.voltou), 'n'), el('td', pend ? rs(a.possivel) : '', 'n'), el('td', pend ? '' : rs(lucro(a)), 'n ' + sinal(lucro(a))), el('td', c.texto, c.tipo));
    return tr;
  }));
  if (!ver.length) { const tr = el('tr'), td = el('td', noPeriodo.length ? 'Nenhuma aposta com esses filtros.' : 'Nenhuma aposta neste período.', 'fraco'); td.colSpan = 11; tr.append(td); $('#tabela tbody').append(tr); }
  const pe = el('tr');
  pe.append(el('td', ''), el('td', 'Total'), el('td', `${ver.length} de ${noPeriodo.length}`), el('td', `${r.green} green, ${r.red} red, ${r.pendente} em aberto`), el('td', ''), el('td', rs(r.apostado), 'n'), el('td', ''), el('td', rs(r.voltou), 'n'), el('td', rs(r.possivel), 'n'), el('td', rs(r.lucro), 'n ' + sinal(r.lucro)), el('td', r.roi === null ? '' : 'ROI ' + pc(r.roi)));
  $('#tabela tfoot').replaceChildren(pe);
}
for (const s of FILTROS) $(s).oninput = pintar;
$('#limpar').onclick = () => { for (const s of FILTROS) $(s).value = ''; pintar(); };

// ---------- Saldo ----------
function pintarSaldo() {
  const ev = evolucao(E.pontos), u = ev.at(-1), hoje = paraDia(new Date());
  $('#porSaldo').closest('.folha').hidden = $('#grafico').hidden = !u;
  if (!u) { $('#numerosSaldo').replaceChildren(quadro('Total', '—', '', 'Toque em Atualizar tudo para a primeira leitura')); return; }
  const soma = (tipo, f) => centavos(ev.filter(d => periodoDe(d.dia, tipo) === periodoDe(hoje, tipo)).reduce((t, d) => t + d[f], 0));
  const ganho = (nome, tipo) => { const l = soma(tipo, 'lucro'), f = soma(tipo, 'fora'); return quadro(nome, (l > 0 ? '+' : '') + rs(l), sinal(l), f ? `${f > 0 ? 'Entrou' : 'Saiu'} ${rs(Math.abs(f))} por fora` : l > 0 ? 'Ganhando' : l < 0 ? 'Perdendo' : 'Sem mudança'); };
  const pontos = E.pontos[u.dia].casas, fim = Math.max(...Object.values(pontos).map(x => x.quando));
  $('#numerosSaldo').replaceChildren(quadro('Total em todas as casas', rs(u.total), '', `Lido em ${hora(fim)}`), quadro('Saldo livre', rs(u.saldo)), quadro('Em apostas abertas', rs(u.aberto)),
    ganho('Apostas hoje', 'dia'), ganho('Apostas nesta semana', 'semana'), ganho('Apostas neste mês', 'mes'));
  const linha = (v, tag = 'td', cor = []) => { const tr = el('tr'); tr.append(...v.map((x, i) => { const c = el(tag, x, (i ? 'n ' : '') + (cor[i] || '')); if (tag === 'th') c.style.padding = '8px 10px'; return c; })); return tr; };
  const cab = el('thead'), corpo = el('tbody'); cab.append(linha(['Dia', 'Saldo livre', 'Em aberto', 'Total', 'Mudou', 'Lucro das apostas', 'Depósitos, saques e outros'], 'th'));
  corpo.append(...[...ev].reverse().map(d => linha([nomePeriodo(d.dia, 'dia'), rs(d.saldo), rs(d.aberto), rs(d.total), rs(d.variou), rs(d.lucro), rs(d.fora)], 'td', ['', '', '', '', '', sinal(d.lucro)])));
  $('#porSaldo').replaceChildren(cab, corpo);
  grafico(ev.slice(-90));
}
function grafico(ev) {
  const caixa = $('#grafico'), L = caixa.clientWidth, A = 240, E1 = 78, D = 16, T = 18, B = 26;
  if (ev.length < 2) { caixa.replaceChildren(el('p', 'O gráfico aparece a partir do segundo dia de leitura.', 'fraco')); return; }
  if (!L) return;
  const svg = (t, at, texto) => { const e = document.createElementNS('http://www.w3.org/2000/svg', t); for (const k in at) e.setAttribute(k, at[k]); if (texto != null) e.textContent = texto; return e; };
  const maior = Math.max(...ev.map(d => d.total), 1), base = 10 ** Math.floor(Math.log10(maior / 3)), passo = [1, 2, 5, 10].map(n => n * base).find(p => maior / p <= 4), topo = Math.ceil(maior / passo) * passo;
  const t0 = +doDia(ev[0].dia), t1 = +doDia(ev.at(-1).dia), x = d => E1 + (L - E1 - D) * (doDia(d.dia) - t0) / (t1 - t0), y = v => A - B - (A - B - T) * v / topo;
  const s = svg('svg', {viewBox: `0 0 ${L} ${A}`, role: 'img', 'aria-label': `Total por dia, de ${rs(ev[0].total)} a ${rs(ev.at(-1).total)}. Os números estão na tabela abaixo.`});
  for (let v = 0; v <= topo + passo / 2; v += passo) s.append(svg('line', {x1: E1, x2: L - D, y1: y(v), y2: y(v), stroke: '#333'}), svg('text', {x: E1 - 10, y: y(v) + 4, 'text-anchor': 'end'}, v.toLocaleString('pt-BR', {style: 'currency', currency: 'BRL', maximumFractionDigits: passo < 1 ? 2 : 0})));
  const curta = d => nomePeriodo(d.dia, 'dia').slice(0, 5);
  s.append(svg('text', {x: E1, y: A - 6}, curta(ev[0])), svg('text', {x: L - D, y: A - 6, 'text-anchor': 'end'}, curta(ev.at(-1))));
  s.append(svg('polyline', {points: ev.map(d => `${x(d)},${y(d.total)}`).join(' '), fill: 'none', stroke: '#3987e5', 'stroke-width': 2, 'stroke-linejoin': 'round'}));
  const risco = svg('line', {y1: T, y2: A - B, stroke: '#777', visibility: 'hidden'}), bola = svg('circle', {r: 5, fill: '#3987e5', stroke: '#141414', 'stroke-width': 2, cx: x(ev.at(-1)), cy: y(ev.at(-1).total)}), dica = el('div'); dica.id = 'dica'; dica.hidden = true;
  s.append(risco, bola); caixa.replaceChildren(s, dica);
  s.onpointermove = e => {
    const px = e.clientX - s.getBoundingClientRect().left, d = ev.reduce((m, q) => Math.abs(x(q) - px) < Math.abs(x(m) - px) ? q : m), cx = x(d);
    risco.setAttribute('x1', cx); risco.setAttribute('x2', cx); risco.setAttribute('visibility', 'visible'); bola.setAttribute('cx', cx); bola.setAttribute('cy', y(d.total));
    dica.hidden = false; dica.textContent = `${nomePeriodo(d.dia, 'dia')}\nTotal ${rs(d.total)}\nLucro das apostas ${rs(d.lucro)}\nDepósitos, saques e outros ${rs(d.fora)}`;
    dica.style.left = Math.max(0, cx + dica.offsetWidth + 12 > L ? cx - dica.offsetWidth - 12 : cx + 12) + 'px';
  };
  s.onpointerleave = () => { risco.setAttribute('visibility', 'hidden'); dica.hidden = true; bola.setAttribute('cx', x(ev.at(-1))); bola.setAttribute('cy', y(ev.at(-1).total)); };
}
addEventListener('resize', () => tela === 'saldo' && pintarSaldo());

// ---------- Casas ----------
function pintarCasas(todas) {
  const cab = el('thead'), corpo = el('tbody'), trc = el('tr');
  trc.append(...['Casa', 'Saldo', 'Em aberto', 'Apostas', 'Leitura', ''].map((x, i) => el('th', x, i && i < 4 ? 'n' : ''))); cab.append(trc);
  corpo.append(...Object.keys(CASAS).map(c => {
    const tr = el('tr'), x = E.lidas[c], s = E.saldos[c], dela = todas.filter(a => a.casa === c), acoes = el('div', null, 'acoes'), botao = (t, f) => { const b = el('button', t); b.onclick = f; return b; };
    const falta = c === 'Jogada7' ? 'Nenhuma aposta apareceu. Se você não apostou nela, está certo.' : CASAS[c].extra && !x && s ? NOVA : 'Não consegui ler agora. Entre na sua conta e tente de novo.';
    const estado = [falhas[c] || CASAS[c].extra && !x && s ? falta : '', x ? `Apostas lidas em ${hora(x.quando)}${x.completo ? '' : ', mas a lista veio incompleta'}.` : falhas[c] || s ? '' : 'Ainda não lida.', s ? `Saldo lido em ${hora(s.quando)}.` : 'Saldo ainda não lido.'].filter(Boolean).join(' ');
    const a = el('a', 'Abrir'); a.href = historico(c)[0]; a.target = '_blank'; a.rel = 'noreferrer';
    acoes.append(a, botao('Mostrar onde fica o saldo', () => mostrarSaldo(c))); if (CASAS[c].extra) acoes.append(botao('Tirar', () => tirarCasa(c, dela.length)));
    const fim = el('td'); fim.append(acoes);
    tr.append(el('td', c), el('td', s ? rs(s.valor) : '—', 'n'), el('td', rs(resumo(dela).aberto), 'n'), el('td', dela.length, 'n'), el('td', estado, falhas[c] || x && !x.completo ? 'pendente' : 'fraco'), fim);
    return tr;
  }));
  $('#casas').replaceChildren(cab, corpo);
}
async function mostrarSaldo(casa) {  // a pessoa clica no numero e a extensao aprende o lugar
  const aba = await chrome.tabs.create({url: (E.sites[casa] || CASAS[casa].site) + '/'});
  for (let i = 0; i < 40; i++) {
    await new Promise(r => setTimeout(r, 500));
    const t = await chrome.tabs.get(aba.id).catch(() => null); if (!t) return;
    if (t.status === 'complete' && await chrome.tabs.sendMessage(aba.id, {tipo: 'escolher'}).catch(() => false)) return;
  }
  $('#aviso').textContent = `Não consegui abrir a ${casa}. Confira o link dela.`;
}
async function tirarCasa(casa, n) {
  if (!confirm(`Tirar a ${casa}? ${n ? `As ${n} apostas dela e o` : 'O'} saldo guardado somem daqui. Na casa nada muda.`)) return;
  for (const url of [E.extras[casa], E.sites[casa]].filter(Boolean)) await desligarSite(new URL(url).hostname).catch(() => {});
  const g = await chrome.storage.local.get(['apostas', 'lidas', 'sites', 'paginas', 'extras', 'saldos', 'pontos', 'links']);
  for (const k of ['lidas', 'sites', 'paginas', 'extras', 'saldos', 'links']) if (g[k]) delete g[k][casa];
  for (const k in g.apostas) if (g.apostas[k].casa === casa) delete g.apostas[k];
  for (const p of Object.values(g.pontos || {})) { delete p.casas[casa]; if (p.abre) delete p.abre[casa]; }
  delete falhas[casa]; await chrome.storage.local.set(g);
  $('#aviso').textContent = `${casa} tirada da lista.`;
}
const historico = c => [...new Set(CASAS[c].extra && E.paginas[c] ? E.paginas[c] : CASAS[c].extra && E.links[c] ? [E.links[c].pagina] : [...CASAS[c].paginas, ...(E.paginas[c] || [])])].map(p => (E.sites[c] || CASAS[c].site) + p);

function esperar(onde, casa, desde, limite) {  // a casa terminou de ser lida? onde: lidas (apostas) ou saldos
  return new Promise(ok => {
    const fim = leu => { chrome.storage.onChanged.removeListener(ver); clearTimeout(t); ok(leu); };
    const ver = m => { const x = m[onde]?.newValue?.[casa]; if (x && x.quando >= desde) fim(true); };
    const t = setTimeout(() => fim(false), limite);
    chrome.storage.onChanged.addListener(ver);
  });
}
async function lerCasa(casa) {  // abre as apostas da casa numa aba ao fundo, le apostas e saldo e fecha so essa aba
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
  for (const url of historico(casa)) await abrir(url, true);
  if (leu) delete falhas[casa]; else falhas[casa] = true;
  return {casa, leu, saldo};
}
async function guardarPonto(leituras) {
  const {saldos = {}, apostas = {}, lidas = {}, pontos = {}} = await chrome.storage.local.get(['saldos', 'apostas', 'lidas', 'pontos']), hoje = paraDia(new Date());
  const novos = Object.fromEntries(leituras.filter(l => l.saldo).map(l => [l.casa, saldos[l.casa].valor])), boas = leituras.filter(l => l.leu && lidas[l.casa].completo).map(l => l.casa);
  const ultimo = Object.keys(pontos).sort().at(-1), casas = retrato(novos, Object.values(apostas), boas, pontos[ultimo]?.casas);
  if (Object.keys(novos).length && Object.keys(casas).length) await chrome.storage.local.set({pontos: guardarRetrato(pontos, hoje, casas)});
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
  const [erro, ...leituras] = await Promise.all([lerGrupo(), ...Object.keys(CASAS).map(lerCasa)]);
  await guardarPonto(leituras);
  rodando = false; $('#atualizar').disabled = false; $('#atualizar').textContent = 'Atualizar tudo';
  const ruins = Object.keys(falhas).filter(c => c !== 'Jogada7' && CASAS[c] && !(CASAS[c].extra && !E.lidas[c] && leituras.find(l => l.casa === c)?.saldo)), semSaldo = leituras.filter(l => !l.saldo && !ruins.includes(l.casa)).map(l => l.casa), vazia = falhas.Jogada7 ? ' Na Jogada7 não apareceu nenhuma aposta.' : '';
  $('#aviso').textContent = (ruins.length ? `Não consegui ler: ${ruins.join(', ')}. Entre na conta e tente de novo.` : 'Tudo lido.') + (semSaldo.length ? ` Não achei o saldo de: ${semSaldo.join(', ')}. Em Casas, use "Mostrar onde fica o saldo".` : '') + vazia + erro;
  pintar();
};
function rotulos() {  // o nome do arquivo e a frase que diz o que esta nele
  const tipo = $('#tipo').value, c = d => nomePeriodo(d, 'dia'), pontas = [dias[0][0], dias.at(-1)[0]], p = $('#periodo').value;
  const filtros = FILTROS.filter(s => $(s).value).map(s => s === '#busca' ? `"${$(s).value.trim()}"` : $(s).selectedOptions[0].text);
  const arquivo = `Minhas apostas ${tipo === 'tudo' ? 'tudo' : tipo === 'datas' ? pontas.join(' a ') : tipo === 'semana' ? 'semana ' + p : p}${filtros.length ? ' - ' + filtros.join(', ') : ''}`.replace(/[\\/:*?"<>|]/g, '').slice(0, 120);
  const semana = tipo === 'semana' ? 'Semana de ' : '';
  return {arquivo, titulo: (tipo === 'tudo' ? 'Todas as apostas lidas' : tipo === 'datas' ? pontas.map(c).join(' a ') : semana + nomePeriodo(p, tipo)) + (filtros.length ? ` · Filtro: ${filtros.join(', ')}` : '')};
}
function baixar() {
  const {arquivo, titulo} = rotulos(), a = el('a');
  a.href = URL.createObjectURL(gerarPlanilha(titulo, lista, E.grupo?.lista || null, evolucao(E.pontos)));
  a.download = arquivo + '.xlsx'; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 60000);
  $('#aviso').textContent = `Excel salvo na pasta Downloads: ${a.download}`;
}
$('#baixar').onclick = baixar;
function montarRelatorio() {
  const {titulo} = rotulos(), cartao = el('div', null, 'numeros'), partes = [el('h1', 'Fechamento das apostas'), el('p', `${titulo} · Gerado em ${hora(Date.now())}`), cartao], tab = (nome, encher) => { const t = el('table'); encher(t); partes.push(el('h2', nome), t); };
  cartao.append(...cartoes(lista));
  tab('Por casa', t => fechar(t, 'Casa', separar(lista, a => a.casa), x => x));
  if (dias.length > 1) tab('Por dia', t => fechar(t, 'Dia', dias, d => nomePeriodo(d, 'dia')));
  tab('Apostas', t => {
    const cab = el('thead'), corpo = el('tbody'), tr = el('tr'); cab.append(tr);
    tr.append(...['Data', 'Casa', 'Aposta', 'Odd', 'Valor', 'Resultado', 'Voltou', 'Lucro'].map((x, i) => el('th', x, [3, 4, 6, 7].includes(i) ? 'n' : '')));
    corpo.append(...[...lista].sort((a, b) => instante(a.criada) - instante(b.criada)).map(a => {
      const l = el('tr'), ap = el('td', curto(a) + (a.gratis ? ' (GRÁTIS)' : '')), pend = a.situacao === 'pendente'; ap.append(el('small', [...new Set(a.jogos.map(j => j.jogo))].join(' / ')));
      l.append(el('td', hora(instante(a.criada))), el('td', a.casa), ap, el('td', odd2(a.odd), 'n'), el('td', rs(a.valor), 'n'), el('td', NOMES[a.situacao], a.situacao), el('td', pend ? 'até ' + rs(a.possivel) : rs(a.voltou), pend ? 'n fraco' : 'n'), el('td', pend ? '' : rs(lucro(a)), 'n ' + sinal(lucro(a)))); return l;
    }));
    t.append(cab, corpo);
  });
  const u = evolucao(E.pontos).at(-1);
  if (u) { const s = el('div', null, 'numeros'); s.append(quadro('Total em todas as casas', rs(u.total)), quadro('Saldo livre', rs(u.saldo)), quadro('Em apostas abertas', rs(u.aberto))); partes.push(el('h2', `Saldo em ${nomePeriodo(u.dia, 'dia')}`), s); }
  $('#relatorio').replaceChildren(...partes);
}
$('#pdf').onclick = () => {
  montarRelatorio();
  const antes = document.title; document.title = rotulos().arquivo;  // vira o nome do arquivo
  $('#aviso').textContent = 'Na janela que abriu, em Destino, escolha "Salvar como PDF" e clique em Salvar.';
  setTimeout(() => { print(); document.title = antes; }, 50);
};
$('#copiar').onclick = async () => {
  const dia = $('#tipo').value === 'dia';
  await navigator.clipboard.writeText(dia ? linhas(lista) : linhasFechamento(dias));
  $('#aviso').textContent = dia ? `${lista.length} ${lista.length === 1 ? 'linha copiada' : 'linhas copiadas'}. Na planilha, clique na célula B12 do dia e cole (Ctrl+V).` : 'Fechamento copiado, uma linha por dia. Cole numa aba vazia da planilha (Ctrl+V).';
};
for (const s of ['#tipo', '#periodo', '#de', '#ate']) $(s).onchange = pintar;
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
  if (!u || !/^[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z][a-z0-9-]*$/.test(u.hostname)) { $('#aviso').textContent = 'Esse link não está certo. Copie o endereço que aparece no navegador quando você está na casa.'; return; }
  const origem = 'https://' + u.hostname, site = siteDe(u.hostname), nova = !casaDe(u.hostname), casa = casaDe(u.hostname) || nomeDoSite(u.hostname);
  if (!deFabrica(site) && !await chrome.permissions.request({origins: [`https://*.${site}/*`]})) { $('#aviso').textContent = 'Sem a permissão do navegador não dá para ler essa casa.'; return; }
  const {extras = {}, sites = {}} = await chrome.storage.local.get(['extras', 'sites']);
  if (nova) { extras[casa] = origem; juntarExtras(extras); }
  await ligarSite(u.hostname);  // antes de abrir a casa, para ja pegar a primeira pagina
  await chrome.storage.local.set({extras, sites: {...sites, [casa]: origem}});
  $('#novo').value = '';
  $('#aviso').textContent = nova ? `${casa} adicionada e aberta em outra aba. Entre na sua conta lá, volte aqui e toque em Atualizar tudo.` : `Endereço da ${casa} salvo.`;
  if (nova) chrome.tabs.create({url: origem + '/'});
};
abrirTela('resumo');
chrome.storage.onChanged.addListener(pintar);
if (location.hash === '#recarregar') chrome.runtime.reload();  // depois de trocar os arquivos da extensao
else pintar().then(async () => {
  if (location.hash !== '#fechar-mes') return;  // atalho: le tudo e ja baixa a planilha do mes
  $('#tipo').value = 'mes'; await $('#atualizar').onclick(); await pintar();
  const aviso = $('#aviso').textContent;
  if (lista.length) { baixar(); $('#aviso').textContent += '. ' + aviso; }
});
