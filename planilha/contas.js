// Contas puras: arrumar a aposta que veio da casa, casar com o grupo, somar e montar as linhas da planilha.
const CASAS = {
  BR365: {re: /^br365$/, site: 'https://br365.cyou', planilha: 'BR365'},
  '99play': {re: /^99play$/, site: 'https://99play.io', planilha: '99PLAY'},
  VelvetSpin: {re: /^velvetspin$/, site: 'https://velvetspin.fun', planilha: 'VELVET'},
  Betou: {re: /^bee?tou$/, site: 'https://beetou.fun', planilha: 'BETOU'},
  Betaro: {re: /^betaro(bet)?$/, site: 'https://betarobet.com', planilha: 'BETARO'},
};
const siteDe = host => host.split('.').slice(/\.(com|bet|net|org)\.br$/.test(host) ? -3 : -2).join('.');
const casaDe = host => Object.keys(CASAS).find(c => CASAS[c].re.test(siteDe(host).split('.')[0])) || null;

const centavos = v => Math.round((v + Number.EPSILON) * 100) / 100;
const num = v => Number.isFinite(Number(v)) ? Number(v) : 0;
const simples = t => String(t ?? '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/\([^)]*prorrogacao[^)]*\)/g, '').replace(/\s+/g, ' ').trim();
const instante = t => new Date(/(Z|[+-]\d\d:?\d\d)$/.test(t) ? t : t + 'Z');
const diaDe = t => { const d = instante(t); return [d.getFullYear(), d.getMonth() + 1, d.getDate()].map(n => String(n).padStart(2, '0')).join('-'); };

// 0 em aberto, 1 ganha, 2 perdida, 4 cashout, 8/18/21 devolvida. O resto ainda esta em andamento.
const SITUACAO = {1: 'green', 2: 'red', 4: 'cashout', 8: 'devolvida', 18: 'devolvida', 21: 'devolvida'};

function arrumar(b, casa) {
  if (!b || b.id == null || !b.createdDate || isNaN(instante(String(b.createdDate))) || !Array.isArray(b.selections) || !(num(b.totalStake) > 0)) return null;
  const situacao = SITUACAO[b.status] || 'pendente', valor = num(b.totalStake);
  const odd = num(b.totalOdds) || b.selections.reduce((t, s) => t * (num(s.price) || 1), 1);
  const cheio = centavos(valor * odd);
  const voltou = {green: num(b.totalWin) || cheio, red: 0, cashout: num(b.totalWin) || num(b.cashOutValue), devolvida: num(b.totalWin) || valor, pendente: 0}[situacao];
  return {
    chave: casa + '|' + b.id, casa, id: String(b.ticket || b.id), criada: String(b.createdDate), situacao, valor, odd,
    voltou: centavos(voltou), possivel: situacao === 'pendente' ? centavos(num(b.openPotWin) || num(b.totalWin) || cheio) : 0,
    jogos: b.selections.map(s => ({
      evento: num(s.eventId), jogo: String(s.eventName ?? '').replace(' vs. ', ' x '),
      pernas: (s.isBetBuilder && s.bbOdds?.length ? s.bbOdds.map(o => ({id: num(o.id), mercado: o.marketName, escolha: o.oddName}))
        : [{id: num(s.id), mercado: s.marketName, escolha: s.name}]).map(p => ({...p, mercado: String(p.mercado ?? '').trim(), escolha: time(p, s.eventName)})),
    })),
  };
}
function time(p, jogo) {  // algumas casas escrevem 1/X/2 no lugar do time
  const e = String(p.escolha ?? '').trim(), t = String(jogo ?? '').split(/\s+vs?\.?\s+/i);
  return t.length === 2 && /^vencedor|1x2$/i.test(String(p.mercado ?? '').trim()) ? {1: t[0], 2: t[1], X: 'Empate'}[e] || e : e;
}

// ---------- casar com o grupo ----------
const igual = (a, b) => a.length === b.length && a.every((x, i) => x === b[i]);
const texto = ps => ps.map(p => simples(p.mercado) + '|' + simples(p.escolha)).sort();

function noGrupo(a, grupo) {
  if (a.jogos.length !== 1) return null;  // multipla: o grupo so manda aposta de um jogo
  const {evento, pernas} = a.jogos[0], ids = pernas.map(p => p.id).sort((x, y) => x - y);
  const achados = grupo.filter(g => g.evento === evento && (igual([...g.odds].sort((x, y) => x - y), ids) || igual(texto(g.pernas), texto(pernas))));
  const daCasa = achados.filter(g => g.casas.includes(a.casa)), lista = daCasa.length ? daCasa : achados;
  if (!lista.length) return null;
  const feita = instante(a.criada), antes = lista.filter(g => instante(g.criada) <= feita);
  const g = (antes.length ? antes : lista).reduce((x, y) => instante(y.criada) > instante(x.criada) ? y : x);
  return {...g, mesmaCasa: daCasa.length > 0};
}
function conferir(a, grupo) {  // {tipo, texto, g}
  if (!grupo) return {tipo: 'nada', texto: '—'};
  if (a.jogos.length !== 1) return {tipo: 'nada', texto: 'Múltipla'};
  const g = noGrupo(a, grupo);
  if (!g) {
    const primeira = grupo.reduce((m, x) => x.criada < m ? x.criada : m, '9');
    return primeira === '9' || instante(a.criada) < instante(primeira) ? {tipo: 'nada', texto: 'Sem registro do grupo'} : {tipo: 'fora', texto: 'Não saiu no grupo'};
  }
  const o = v => v.toLocaleString('pt-BR', {minimumFractionDigits: 2, maximumFractionDigits: 2}), onde = g.mesmaCasa ? '' : ` (saiu na ${g.casas.join(', ')})`;
  const dif = centavos(a.odd) - centavos(g.odd);
  return Math.abs(dif) < 0.005 ? {tipo: 'igual', texto: 'Odd igual' + onde, g} : {tipo: dif > 0 ? 'maior' : 'menor', texto: `Grupo ${o(g.odd)}, você ${o(a.odd)}${onde}`, g};
}
const semApostar = (grupo, apostas, dia) => {  // saiu no grupo naquele dia e a pessoa nao pegou em casa nenhuma
  const k = g => g.evento + ':' + [...g.odds].sort().join(), pegas = new Set(apostas.map(a => noGrupo(a, grupo)).filter(Boolean).map(k)), saida = new Map();
  for (const g of grupo) if (diaDe(g.criada) === dia && !pegas.has(k(g))) { const s = saida.get(k(g)); saida.set(k(g), s ? {...s, casas: [...new Set([...s.casas, ...g.casas])]} : g); }
  return [...saida.values()];
};

// ---------- somas, iguais as da planilha ----------
const lucro = a => a.situacao === 'pendente' ? 0 : centavos(a.voltou - a.valor);
function resumo(lista) {
  const soma = f => centavos(lista.reduce((t, a) => t + f(a), 0)), qtd = s => lista.filter(a => a.situacao === s).length;
  const green = qtd('green'), red = qtd('red'), fechado = soma(a => a.situacao === 'pendente' ? 0 : a.valor), l = soma(lucro);
  return {total: lista.length, green, red, pendente: qtd('pendente'), apostado: soma(a => a.valor), voltou: soma(a => a.voltou), aberto: soma(a => a.situacao === 'pendente' ? a.valor : 0),
    possivel: soma(a => a.possivel), lucro: l, acerto: green + red ? green / (green + red) : null, roi: fechado ? l / fechado : null};
}

// ---------- texto curto, no jeito da planilha: EVAN MOBLEY 10 REBOT/ASSIST ----------
const CURTO = [[/^pts-reb-ast/, 'PRA'], [/^pts-reb/, 'PONT/REBOT'], [/^pts-ast/, 'PONT/ASSIST'], [/^reb\.?-ast/, 'REBOT/ASSIST'], [/^pontos/, 'PONTOS'], [/^rebotes/, 'REBOT'], [/^assist/, 'ASSIST'], [/3 pontos|cestas? de (3|tres)|triplos/, 'CESTA DE 3']];
function curto(a) {
  return a.jogos.map(j => {
    let dono = false;
    const t = j.pernas.map(p => {
      const m = simples(p.mercado), jogador = /^(.+?) \([A-Za-z]{2,4}\) mais (?:de )?(\d+),5$/i.exec(p.escolha), dele = /^(.+?) - (.+?) \([A-Za-z]{2,4}\)/.exec(p.mercado), mais = /^mais de (\d+),5$/i.exec(p.escolha);
      if (jogador) { dono = true; return `${jogador[1]} ${Number(jogador[2]) + 1} ${(CURTO.find(([r]) => r.test(m)) || [])[1] || p.mercado.replace(/\s*\([^)]*\)/g, '')}`; }
      if (dele) { dono = true; return `${dele[2]} ${mais ? Number(mais[1]) + 1 : p.escolha} ${dele[1]}`; }
      if (/^vencedor do encontro/.test(m)) { dono = p.escolha !== 'Empate'; return dono ? `Vitoria ${p.escolha}` : 'Empate'; }
      return `${p.escolha} ${p.mercado.replace(/\s*\([^)]*prorroga[^)]*\)/gi, '')}`;
    }).join(' + ');
    return dono ? t : `${t} - ${j.jogo}`;
  }).join(' / ').toUpperCase();
}

const ORDEM = Object.keys(CASAS);
const emOrdem = lista => [...lista].sort((a, b) => ORDEM.indexOf(a.casa) - ORDEM.indexOf(b.casa) || instante(a.criada) - instante(b.criada));
function linhas(lista) {  // colunas B a H: casa, aposta, odd, valor, resultado, lucro, pago
  const n = v => v.toFixed(2).replace('.', ',');
  return emOrdem(lista).map(a => [
    CASAS[a.casa].planilha,
    (curto(a) + ({cashout: ' (CASHOUT)', devolvida: ' (DEVOLVIDA)'}[a.situacao] || '')).replace(/[\t\r\n]+/g, ' ').replace(/^[=+@-]/, "'$&"),  // nunca vira formula
    n(a.odd), n(a.valor), {green: 'Green', red: 'Red', pendente: 'Pendente'}[a.situacao] || '',  // a planilha so aceita esses tres
    a.situacao === 'pendente' ? '' : n(lucro(a)), a.voltou > 0 ? 'SIM' : '',
  ].join('\t')).join('\n');
}
