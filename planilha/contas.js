// Contas puras: arrumar a aposta que veio da casa, casar com o grupo, somar e montar as linhas da planilha.
// Tem que ter todas as casas do grupo (config.json); o test_bot.py confere.
const CASAS = {
  BR365: {re: /^br365$/, site: 'https://br365.cyou', planilha: 'BR365'},
  '99play': {re: /^99play$/, site: 'https://99play.io', planilha: '99PLAY'},
  VelvetSpin: {re: /^velvetspin$/, site: 'https://velvetspin.fun', planilha: 'VELVET'},
  Betou: {re: /^bee?tou$/, site: 'https://beetou.fun', planilha: 'BETOU'},
  Betaro: {re: /^betaro(bet)?$/, site: 'https://betarobet.com', planilha: 'BETARO'},
  Jogada7: {re: /^jogada7(-\d+)?$/, site: 'https://jogada7.fun', planilha: 'JOGADA7', arrumar: arrumarJ7, gancho: 'gancho-jogada7.js', paginas: ['/apostas']},
  Forbet: {re: /^forbet$/, site: 'https://forbet.me', planilha: 'FORBET', paginas: ['/esportes/minhas-apostas']},  // nao sai no grupo; a pessoa usa
  BingoEmCasa: {re: /^bingoemcasa\d*$/, site: 'https://www.bingoemcasa19.com', planilha: 'BINGO EM CASA', arrumar: arrumarBingo, gancho: 'gancho-bingo.js', quadros: true, paginas: ['/pt-BR/sb/my-bets']},  // idem; o numero do endereco muda
};
const completar = c => { c.arrumar ??= arrumar; c.gancho ??= 'gancho.js'; c.paginas ??= ['/sports?bt-path=%2Fbets#/betHistory']; return c; };
Object.values(CASAS).forEach(completar);
function juntarExtras(extras = {}) {  // casas que a pessoa colocou pelo link: {Farbet: 'https://farbet.com'}
  for (const c in CASAS) if (CASAS[c].extra) delete CASAS[c];
  for (const [nome, site] of Object.entries(extras)) {
    const rotulo = siteDe(new URL(site).hostname).split('.')[0];
    if (!CASAS[nome] && !casaDe(new URL(site).hostname)) CASAS[nome] = completar({re: new RegExp(`^${rotulo.replace(/[^a-z0-9]/g, '\\$&')}$`), site, planilha: nome.toUpperCase(), extra: true});
  }
}
const siteDe = host => host.split('.').slice(/\.(com|bet|net|org)\.br$/.test(host) ? -3 : -2).join('.');
const nomeDoSite = host => siteDe(host).split('.')[0].replace(/^./, l => l.toUpperCase()).slice(0, 30);
const casaDe = host => Object.keys(CASAS).find(c => CASAS[c].re.test(siteDe(host).split('.')[0])) || null;

const centavos = v => Math.round((v + Number.EPSILON) * 100) / 100;
const num = v => Number.isFinite(Number(v)) ? Number(v) : 0;
const simples = t => String(t ?? '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/\([^)]*prorrogacao[^)]*\)/g, '').replace(/\s+/g, ' ').trim();
const instante = t => new Date(/(Z|[+-]\d\d:?\d\d)$/.test(t) ? t : t + 'Z');
const quandoComeca = t => t && !isNaN(instante(String(t))) ? instante(String(t)).toISOString() : null;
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
      evento: num(s.eventId), inicio: quandoComeca(s.eventDate), esporte: num(s.sportId), jogo: String(s.eventName ?? '').replace(' vs. ', ' x '),
      pernas: (s.isBetBuilder && s.bbOdds?.length ? s.bbOdds.map(o => ({id: num(o.id), mercado: o.marketName, escolha: o.oddName}))
        : [{id: num(s.id), mercado: s.marketName, escolha: s.name}]).map(p => ({...p, mercado: String(p.mercado ?? '').trim(), escolha: time(p, s.eventName)})),
    })),
  };
}
function arrumarJ7(b, casa) {
  const feita = b?.validatedAt || b?.createdAt;
  if (!b?.code || !feita || isNaN(instante(String(feita))) || !Array.isArray(b.groups) || !(num(b.stake) > 0)) return null;
  // so conta o bilhete que valeu: codigo ainda nao validado, vencido ou recusado nao e aposta
  const situacao = b.status === 'validated' ? {won: 'green', lost: 'red', void: 'devolvida', cashout: 'cashout'}[b.result] || 'pendente' : b.status === 'cancelled' && b.validatedAt ? 'devolvida' : null;
  if (!situacao) return null;
  const gratis = !!b.freeBet, valor = gratis ? 0 : num(b.stake), odd = num(b.priceFinal ?? b.pricePre);  // aposta gratis nao tira dinheiro da pessoa
  const cheio = centavos(num(b.stake) * (gratis ? odd - 1 : odd));
  const nome = t => typeof t === 'string' ? t : t?.name || '';
  return {
    chave: casa + '|' + b.code, casa, id: b.code, criada: String(feita), situacao, valor, odd, gratis,
    voltou: centavos({green: num(b.payout) || cheio, red: 0, cashout: num(b.payout), devolvida: gratis ? 0 : num(b.payout) || valor, pendente: 0}[situacao]),
    possivel: situacao === 'pendente' ? num(b.payoutPotential) || cheio : 0,
    jogos: b.groups.map(g => ({
      evento: num(g.matchId), inicio: quandoComeca(g.start ?? g.startsAt), esporte: 0, jogo: [nome(g.teams?.home ?? g.home), nome(g.teams?.away ?? g.away)].filter(Boolean).join(' x '),
      pernas: (g.legs || []).map(l => ({id: 'j7:' + String(l.key ?? '').split('|').slice(1).join('|'), mercado: String(l.market ?? '').trim(), escolha: String(l.label ?? '').trim()})),
    })),
  };
}
// 0 em aberto, 1 perdida, 2 ganha, 3 empate, 4 cancelada, 6 retirada, 16 perdeu metade, 17 ganhou metade, 32 cashout. Recusada ou ainda em analise nao e aposta
const SIT_BINGO = {0: 'pendente', 1: 'red', 2: 'green', 3: 'devolvida', 4: 'devolvida', 6: 'devolvida', 16: 'red', 17: 'green', 32: 'cashout'};
function arrumarBingo(b, casa) {
  const id = b?.BetTicketId || b?.PurchaseTicketId, situacao = b?.IsPartialCashOut ? 'cashout' : SIT_BINGO[b?.BetStatusId], pago = num(b?.TotalStake || b?.Stake);
  if (!id || !situacao || !b.CreationDate || isNaN(instante(String(b.CreationDate))) || !Array.isArray(b.Selections) || !(pago > 0)) return null;
  const gratis = !!b.FreeBet && !b.FreeBet.IsRiskFreeBet, valor = gratis ? 0 : pago, odd = num(b.BetTrueOdds) || b.Selections.reduce((t, s) => t * (num(s.SelectionTrueOdds) || 1), 1);
  const cheio = num(b.Gain) + num(b.ComboBonus?.Gain) || pago * (gratis ? odd - 1 : odd), veio = num(b.CurrentBetBalance);
  const voltou = {16: veio || valor / 2, 17: veio || (cheio + valor) / 2}[b.BetStatusId] ?? {green: veio || cheio, red: 0, cashout: veio, devolvida: veio || valor, pendente: 0}[situacao];
  return {
    chave: casa + '|' + id, casa, id: String(b.PurchaseTicketId || id), criada: String(b.CreationDate), situacao, valor, odd, gratis,
    voltou: centavos(voltou), possivel: situacao === 'pendente' ? centavos(cheio) : 0,
    jogos: b.Selections.map(s => {
      const futebol = s.EnSportName === 'Soccer', mercado = String(s.MarketName ?? '').trim();
      // os nomes que o placar ao vivo do app conhece
      const p = {id: String(s.SelectionId ?? ''), mercado: futebol && s.EnMarketName === 'Total Goals O/U' ? 'Total de gols' : futebol && mercado === 'Resultado Final' ? 'Vencedor do encontro' : mercado,
        escolha: String(s.SelectionName ?? '').trim().replace(/(\d)\.(\d)/g, '$1,$2')};
      return {evento: String(s.EventId ?? 0), inicio: quandoComeca(s.StartEventDate), esporte: {Soccer: 66, Basketball: 67}[s.EnSportName] || 0,  // evento em texto: o numero nao cabe no JavaScript
        jogo: s.Team2name ? `${s.Team1name} x ${s.Team2name}` : String(s.EventName ?? ''), pernas: [{...p, escolha: time(p, s.EventName)}]};
    }),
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
  const {evento, pernas} = a.jogos[0], ids = pernas.map(p => String(p.id)).sort();
  const achados = grupo.filter(g => g.evento === evento && (igual(g.odds.map(String).sort(), ids) || igual(texto(g.pernas), texto(pernas))));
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

// ---------- fechamento: dia, semana (segunda a domingo) e mes ----------
const doDia = d => { const [a, m, n] = d.split('-').map(Number); return new Date(a, m - 1, n); };
const paraDia = d => [d.getFullYear(), d.getMonth() + 1, d.getDate()].map(n => String(n).padStart(2, '0')).join('-');
function periodoDe(dia, tipo) {  // o codigo do periodo em que o dia cai; em ordem de texto = em ordem de data
  if (tipo === 'mes') return dia.slice(0, 7);
  if (tipo !== 'semana') return tipo === 'dia' ? dia : 'tudo';
  const d = doDia(dia); d.setDate(d.getDate() - (d.getDay() + 6) % 7); return paraDia(d);
}
function nomePeriodo(p, tipo) {
  const c = d => d.toLocaleDateString('pt-BR', {day: '2-digit', month: '2-digit'});
  if (tipo === 'mes') { const t = doDia(p + '-01').toLocaleDateString('pt-BR', {month: 'long', year: 'numeric'}); return t[0].toUpperCase() + t.slice(1); }
  if (tipo === 'semana') { const i = doDia(p), f = doDia(p); f.setDate(f.getDate() + 6); return `${c(i)} a ${c(f)}`; }
  return tipo === 'dia' ? p.split('-').reverse().join('/') : 'Tudo';
}
function separar(lista, chave) {  // [[grupo, resumo]]
  const m = new Map();
  for (const a of lista) { const k = chave(a); m.set(k, [...(m.get(k) || []), a]); }
  return [...m].map(([k, l]) => [k, resumo(l)]);
}
// ---------- saldo: um retrato por dia, com {saldo, aberto, lucro} de cada casa ----------
// total = saldo livre + apostas em aberto. O que mudou no total e nao veio das apostas e deposito, saque, cassino ou bonus.
function retrato(saldos, apostas, lidas, antes = {}, agora = Date.now()) {  // saldos e lidas: so o que foi lido agora
  const casas = {};
  for (const c in CASAS) {
    const dela = apostas.filter(a => a.casa === c);
    // saldo novo com apostas velhas daria lucro ou prejuizo falso: nesse caso fica o retrato anterior da casa
    if (saldos[c] === undefined || dela.length && !lidas.includes(c)) { if (antes[c]) casas[c] = antes[c]; continue; }
    const r = resumo(dela); casas[c] = {saldo: saldos[c], aberto: r.aberto, lucro: r.lucro, quando: agora};
  }
  return casas;
}
function guardarRetrato(pontos, dia, casas) {  // fica o ultimo de cada dia; no primeiro dia guarda tambem o de abertura
  const primeiro = !Object.keys(pontos).some(d => d < dia), abre = pontos[dia]?.abre || casas;
  return {...pontos, [dia]: {casas, ...(primeiro && {abre})}};
}
function evolucao(pontos) {
  let antes = null;
  return Object.keys(pontos).sort().map(dia => {
    const {casas, abre} = pontos[dia], base = antes || abre || casas, soma = (o, f) => centavos(Object.values(o).reduce((t, x) => t + f(x), 0)), total = x => x.saldo + x.aberto;
    const lucroDia = centavos(Object.keys(casas).reduce((t, c) => t + (base[c] ? casas[c].lucro - base[c].lucro : 0), 0)), variou = centavos(Object.keys(casas).reduce((t, c) => t + (base[c] ? total(casas[c]) - total(base[c]) : 0), 0));  // casa que acabou de entrar na lista nao e deposito
    antes = casas;
    return {dia, saldo: soma(casas, x => x.saldo), aberto: soma(casas, x => x.aberto), total: soma(casas, total), lucro: lucroDia, fora: centavos(variou - lucroDia), variou};
  });
}

const FAIXAS = [[1.5, 'Até 1,50'], [2, '1,51 a 2,00'], [3, '2,01 a 3,00'], [Infinity, 'Acima de 3,00']];
const faixaDe = a => FAIXAS.find(([f]) => centavos(a.odd) <= f)[1];

function linhasFechamento(dias) {  // colunas: dia, apostas, green, red, pendente, apostado, voltou, lucro, ROI
  const n = v => v.toFixed(2).replace('.', ',');
  return [['Dia', 'Apostas', 'Green', 'Red', 'Pendente', 'Apostado', 'Voltou', 'Lucro', 'ROI'],
    ...dias.map(([d, r]) => [d.split('-').reverse().join('/'), r.total, r.green, r.red, r.pendente, n(r.apostado), n(r.voltou), n(r.lucro), r.roi === null ? '' : n(r.roi * 100) + '%'])].map(l => l.join('\t')).join('\n');
}

// ---------- texto curto, no jeito da planilha: EVAN MOBLEY 10 REBOT/ASSIST ----------
const CURTO = [[/^pts-reb-ast/, 'PRA'], [/^pts-reb/, 'PONT/REBOT'], [/^pts-ast/, 'PONT/ASSIST'], [/^reb\.?-ast/, 'REBOT/ASSIST'], [/^pontos/, 'PONTOS'], [/^rebotes/, 'REBOT'], [/^assist/, 'ASSIST'], [/^3pt|3 pontos|cestas? de (3|tres)|triplos/, 'CESTA DE 3']];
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
    return dono || !j.jogo ? t : `${t} - ${j.jogo}`;
  }).join(' / ').toUpperCase();
}

const emOrdem = (lista, ORDEM = Object.keys(CASAS)) => [...lista].sort((a, b) => ORDEM.indexOf(a.casa) - ORDEM.indexOf(b.casa) || instante(a.criada) - instante(b.criada));
function linhas(lista) {  // colunas B a H: casa, aposta, odd, valor, resultado, lucro, pago
  const n = v => v.toFixed(2).replace('.', ',');
  return emOrdem(lista).map(a => [
    CASAS[a.casa].planilha,
    (curto(a) + (a.gratis ? ' (GRATIS)' : '') + ({cashout: ' (CASHOUT)', devolvida: ' (DEVOLVIDA)'}[a.situacao] || '')).replace(/[\t\r\n]+/g, ' ').replace(/^[=+@-]/, "'$&"),  // nunca vira formula
    n(a.odd), n(a.valor), {green: 'Green', red: 'Red', pendente: 'Pendente'}[a.situacao] || '',  // a planilha so aceita esses tres
    a.situacao === 'pendente' ? '' : n(lucro(a)), a.voltou > 0 ? 'SIM' : '',
  ].join('\t')).join('\n');
}
