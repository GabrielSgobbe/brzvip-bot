// Gera o .xlsx no modelo da planilha da pessoa: uma aba "Fechamento" e uma aba por dia. Sem biblioteca: um xlsx e um zip de XML.
const xml = t => String(t).replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/g, '').replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
const RS = '"R$ "#,##0.00;-"R$ "#,##0.00;"R$ "0.00', ULTIMA = 500;
// nome: [fonte, tamanho, negrito, cor da letra, fundo, formato, alinhamento]
const ESTILOS = {
  normal: ['Roboto', 10, 0, '161D1C', '', 'General', 'left'], titulo: ['Montserrat', 16, 1, '161D1C', '', 'General', 'left'], sub: ['Roboto', 10, 0, '324B48', '', 'General', 'left'],
  cab: ['Montserrat', 11, 1, 'FFFFFF', '006A63', 'General', 'center'], casa: ['Roboto', 10, 1, '161D1C', '', 'General', 'center'],
  txt: ['Roboto', 10, 1, '161D1C', 'CFE2F3', 'General', 'left'], meio: ['Roboto', 10, 1, '161D1C', 'CFE2F3', 'General', 'center'], odd: ['Roboto', 10, 1, '161D1C', 'CFE2F3', '0.00', 'right'], rs: ['Roboto', 10, 1, '161D1C', 'CFE2F3', RS, 'right'],
  qtd: ['Roboto', 10, 1, '161D1C', 'CFE2F3', '#,##0', 'center'], pct: ['Roboto', 10, 1, '161D1C', 'CFE2F3', '0.0%', 'right'],
  laranja: ['Roboto', 14, 1, '161D1C', 'F59E0B', '#,##0', 'center'], verde: ['Roboto', 14, 1, '000000', '00FF00', '#,##0', 'center'], vermelho: ['Roboto', 14, 1, '000000', 'FF0000', '#,##0', 'center'],
  amarelo: ['Roboto', 14, 1, '000000', 'FFFF00', 'General', 'center'], amareloPct: ['Roboto', 16, 1, '000000', 'FFFF00', '0.0%', 'center'], amareloRs: ['Roboto', 16, 1, '000000', 'FFFF00', RS, 'center'],
};
const NOMES_ESTILO = Object.keys(ESTILOS);
const CORES_CASA = {BETARO: ['FFFFFF', 'D93025'], VELVET: ['FFFFFF', '137333'], BR365: ['0D652D', '81C995'], '99PLAY': ['FFFFFF', '1A73E8'], BETOU: ['FFFFFF', '00796B'], JOGADA7: ['FFFFFF', '5F3DC4']};
const CORES_REGRA = [...Object.values(CORES_CASA), ['FFFFFF', '0D47A1'], ['137333', ''], ['C5221F', '']];

function estilos() {
  const L = Object.values(ESTILOS), formatos = [...new Set(L.map(e => e[5]))].filter(f => f !== 'General');
  return `<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><numFmts count="${formatos.length}">${formatos.map((f, i) => `<numFmt numFmtId="${164 + i}" formatCode="${xml(f)}"/>`).join('')}</numFmts>`
    + `<fonts count="${L.length}">${L.map(e => `<font>${e[2] ? '<b/>' : ''}<sz val="${e[1]}"/><color rgb="FF${e[3]}"/><name val="${e[0]}"/></font>`).join('')}</fonts>`
    + `<fills count="${L.length + 2}"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>${L.map(e => e[4] ? `<fill><patternFill patternType="solid"><fgColor rgb="FF${e[4]}"/></patternFill></fill>` : '<fill><patternFill patternType="none"/></fill>').join('')}</fills>`
    + `<borders count="1"><border/></borders><cellStyleXfs count="1"><xf/></cellStyleXfs><cellXfs count="${L.length}">${L.map((e, i) => `<xf numFmtId="${e[5] === 'General' ? 0 : 164 + formatos.indexOf(e[5])}" fontId="${i}" fillId="${i + 2}" borderId="0" xfId="0" applyNumberFormat="1" applyFont="1" applyFill="1" applyAlignment="1"><alignment horizontal="${e[6]}" vertical="center"/></xf>`).join('')}</cellXfs>`
    + `<dxfs count="${CORES_REGRA.length}">${CORES_REGRA.map(([l, f]) => `<dxf><font><color rgb="FF${l}"/></font>${f ? `<fill><patternFill patternType="solid"><fgColor rgb="FF${f}"/><bgColor rgb="FF${f}"/></patternFill></fill>` : ''}</dxf>`).join('')}</dxfs></styleSheet>`;
}

// celula = [valor, estilo] ou [valor, estilo, formula]; linhas = {numero: {coluna: celula}}
function aba(linhas, larguras, juntas = [], regras = '', listas = '', fixa = 0) {
  const cel = (ref, [v, e, f]) => {
    const s = `r="${ref}" s="${NOMES_ESTILO.indexOf(e)}"`;
    if (f) return typeof v === 'number' ? `<c ${s}><f>${xml(f)}</f><v>${v}</v></c>` : `<c ${s} t="str"><f>${xml(f)}</f><v>${xml(v ?? '')}</v></c>`;
    return v === '' || v == null ? `<c ${s}/>` : typeof v === 'number' ? `<c ${s}><v>${v}</v></c>` : `<c ${s} t="inlineStr"><is><t xml:space="preserve">${xml(v)}</t></is></c>`;
  };
  return `<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetViews><sheetView showGridLines="0" workbookViewId="0">${fixa ? `<pane ySplit="${fixa}" topLeftCell="A${fixa + 1}" activePane="bottomLeft" state="frozen"/>` : ''}</sheetView></sheetViews>`
    + `<cols>${larguras.map((l, i) => `<col min="${i + 1}" max="${i + 1}" width="${l}" customWidth="1"/>`).join('')}</cols><sheetData>${Object.keys(linhas).map(Number).sort((a, b) => a - b).map(n => `<row r="${n}">${Object.keys(linhas[n]).sort().map(c => cel(c + n, linhas[n][c])).join('')}</row>`).join('')}</sheetData>`
    + (juntas.length ? `<mergeCells count="${juntas.length}">${juntas.map(j => `<mergeCell ref="${j}"/>`).join('')}</mergeCells>` : '') + regras + listas + '</worksheet>';
}
const regraCasa = area => `<conditionalFormatting sqref="${area}">${Object.keys(CORES_CASA).map((c, i) => `<cfRule type="cellIs" dxfId="${i}" priority="${i + 10}" operator="equal"><formula>"${c}"</formula></cfRule>`).join('')}</conditionalFormatting>`;
const N = Object.keys(CORES_CASA).length;
const regraLucro = area => `<conditionalFormatting sqref="${area}"><cfRule type="cellIs" dxfId="${N + 1}" priority="1" operator="greaterThan"><formula>0</formula></cfRule><cfRule type="cellIs" dxfId="${N + 2}" priority="2" operator="lessThan"><formula>0</formula></cfRule></conditionalFormatting>`;
const opcoesDe = (area, itens) => `<dataValidation type="list" allowBlank="1" sqref="${area}"><formula1>"${itens.join(',')}"</formula1></dataValidation>`;

function abaDia(dia, apostas, grupo) {
  const r = resumo(apostas), ate = c => `${c}12:${c}${ULTIMA}`, L = {
    2: {B: [`Apostas de ${nomePeriodo(dia, 'dia')}`, 'titulo']}, 3: {B: ['Lido do histórico das casas pela extensão Minhas apostas.', 'sub']},
    5: {B: ['APOSTAS', 'laranja'], C: ['', 'laranja'], D: ['GREEN', 'verde'], E: ['RED', 'vermelho'], F: ['FINALIZADAS', 'laranja'], G: ['', 'laranja']},
    6: {B: [r.total, 'laranja', `COUNTA(${ate('C')})`], C: ['', 'laranja'], D: [r.green, 'verde', `COUNTIF(${ate('F')},"Green")`], E: [r.red, 'vermelho', `COUNTIF(${ate('F')},"Red")`], F: [r.total - r.pendente, 'laranja', `B6-COUNTIF(${ate('F')},"Pendente")`], G: ['', 'laranja']},
    8: {B: ['WINRATE', 'amarelo'], C: ['', 'amarelo'], D: ['LUCRO/PREJUIZO', 'amarelo'], E: ['', 'amarelo'], F: ['ROI (%)', 'amarelo'], G: ['', 'amarelo']},
    9: {B: [r.acerto || 0, 'amareloPct', 'IFERROR(D6/(D6+E6),0)'], C: ['', 'amareloPct'], D: [r.lucro, 'amareloRs', `SUM(${ate('G')})`], E: ['', 'amareloRs'], F: [r.roi || 0, 'amareloPct', `IFERROR(D9/(SUM(${ate('E')})-SUMIF(${ate('F')},"Pendente",${ate('E')})),0)`], G: ['', 'amareloPct']},
    11: Object.fromEntries(['CASA', 'APOSTA', 'ODD', 'Valor Apostado (R$)', 'RESULTADO', 'Lucro / Prejuízo (R$)', 'PAGO', 'PODE VOLTAR (R$)', 'NO GRUPO'].map((t, i) => ['BCDEFGHIJ'[i], [t, 'cab']])),
  };
  apostas.forEach((a, i) => {
    const pend = a.situacao === 'pendente';
    L[12 + i] = {B: [CASAS[a.casa].planilha, 'casa'], C: [curto(a) + (a.gratis ? ' (GRÁTIS)' : ''), 'txt'], D: [a.odd, 'odd'], E: [a.valor, 'rs'], F: [a.situacao[0].toUpperCase() + a.situacao.slice(1), 'meio'],
      G: [pend ? '' : lucro(a), 'rs'], H: [a.voltou > 0 ? 'SIM' : '', 'meio'], I: [pend ? a.possivel : '', 'rs'], J: [conferir(a, grupo).texto.replace('—', ''), 'txt']};
  });
  const pago = `<conditionalFormatting sqref="${ate('H')}"><cfRule type="cellIs" dxfId="${N}" priority="30" operator="equal"><formula>"SIM"</formula></cfRule></conditionalFormatting>`;
  return aba(L, [2.8, 14.5, 46, 12, 21, 17, 23, 9, 19, 30], ['B2:G2', 'B3:G3', 'B5:C5', 'F5:G5', 'B6:C6', 'F6:G6', 'B8:C8', 'D8:E8', 'F8:G8', 'B9:C9', 'D9:E9', 'F9:G9'],
    regraCasa(ate('B')) + pago + regraLucro(ate('G')), `<dataValidations count="3">${opcoesDe(ate('B'), Object.keys(CORES_CASA))}${opcoesDe(ate('F'), ['Green', 'Red', 'Pendente', 'Cashout', 'Devolvida'])}${opcoesDe(ate('H'), ['SIM'])}</dataValidations>`, 11);
}

function abaFechamento(titulo, abas, apostas) {
  const L = {2: {B: ['Fechamento', 'titulo']}, 3: {B: [titulo, 'sub']}}, COL = 'BCDEFGHI', TIT = ['APOSTAS', 'GREEN', 'RED', 'PENDENTE', 'APOSTADO (R$)', 'LUCRO (R$)', 'ROI (%)'];
  let n = 5;
  const valores = r => [[r.total, 'qtd'], [r.green, 'qtd'], [r.red, 'qtd'], [r.pendente, 'qtd'], [r.apostado, 'rs'], [r.lucro, 'rs']];
  // ROI so do que ja fechou, igual a tela; por isso usa o valor em aberto de cada aba
  const bloco = (nome, linhas, estilo) => {
    L[n] = Object.fromEntries([nome, ...TIT].map((t, i) => [COL[i], [t, 'cab']]));
    const ini = ++n;
    for (const [rotulo, r, f, aberto] of linhas) {
      L[n] = {B: [rotulo, estilo]}; valores(r).forEach(([v, e], i) => { L[n][COL[i + 1]] = [v, e, f(i)]; });
      L[n].I = [r.roi || 0, 'pct', `IFERROR(H${n}/(G${n}-(${aberto})),0)`]; n++;
    }
    const t = resumo(apostas), abertos = abas.map(a => `SUMIF('${a.nome}'!$F$12:$F$${ULTIMA},"Pendente",'${a.nome}'!$E$12:$E$${ULTIMA})`).join('+');
    L[n] = {B: ['TOTAL', 'casa']}; valores(t).forEach(([v, e], i) => { const c = COL[i + 1]; L[n][c] = [v, e, `SUM(${c}${ini}:${c}${n - 1})`]; });
    L[n].I = [t.roi || 0, 'pct', `IFERROR(H${n}/(G${n}-(${abertos})),0)`]; n += 3;
  };
  const faixa = (a, c) => `'${a.nome}'!$${c}$12:$${c}$${ULTIMA}`, soma = f => abas.map(f).join('+');
  const S = ['Green', 'Red', 'Pendente'];
  bloco('CASA', separar(apostas, a => a.casa).map(([c, r]) => { const k = `"${CASAS[c].planilha}"`; return [CASAS[c].planilha, r, i => soma(a =>
    i === 0 ? `COUNTIF(${faixa(a, 'B')},${k})` : i < 4 ? `COUNTIFS(${faixa(a, 'B')},${k},${faixa(a, 'F')},"${S[i - 1]}")` : `SUMIF(${faixa(a, 'B')},${k},${faixa(a, i === 4 ? 'E' : 'G')})`), soma(a => `SUMIFS(${faixa(a, 'E')},${faixa(a, 'B')},${k},${faixa(a, 'F')},"Pendente")`)]; }), 'casa');
  bloco('DIA', abas.map(a => [nomePeriodo(a.dia, 'dia'), resumo(a.apostas), i => [`'${a.nome}'!B6`, `'${a.nome}'!D6`, `'${a.nome}'!E6`, `COUNTIF(${faixa(a, 'F')},"Pendente")`, `SUM(${faixa(a, 'E')})`, `'${a.nome}'!D9`][i], `SUMIF(${faixa(a, 'F')},"Pendente",${faixa(a, 'E')})`]), 'casa');
  return aba(L, [2.8, 16, 12, 11, 11, 13, 20, 18, 12], [], regraCasa(`B6:B${n}`) + regraLucro(`H6:H${n}`));
}

const TABELA_CRC = Array.from({length: 256}, (_, n) => { for (let k = 0; k < 8; k++) n = n & 1 ? n >>> 1 ^ 0xEDB88320 : n >>> 1; return n >>> 0; });
function zipar(arquivos) {  // zip sem compressao
  const cod = new TextEncoder(), partes = [], indice = []; let pos = 0, tamIndice = 0;
  for (const [nome, conteudo] of arquivos) {
    const n = cod.encode(nome), d = cod.encode(conteudo); let crc = 0xFFFFFFFF;
    for (const b of d) crc = TABELA_CRC[(crc ^ b) & 255] ^ crc >>> 8;
    const comum = new DataView(new ArrayBuffer(26)); [[0, 20], [2, 0x0800], [8, 0x5C21]].forEach(([p, v]) => comum.setUint16(p, v, true));
    comum.setUint32(10, (crc ^ 0xFFFFFFFF) >>> 0, true); comum.setUint32(14, d.length, true); comum.setUint32(18, d.length, true); comum.setUint16(22, n.length, true);
    const c = new Uint8Array(comum.buffer), fim = new DataView(new ArrayBuffer(14)); fim.setUint32(10, pos, true);
    partes.push(new Uint8Array([80, 75, 3, 4]), c, n, d); indice.push(new Uint8Array([80, 75, 1, 2, 20, 0]), c, new Uint8Array(fim.buffer), n);
    pos += 30 + n.length + d.length; tamIndice += 46 + n.length;
  }
  const f = new DataView(new ArrayBuffer(22)); f.setUint32(0, 0x06054B50, true); f.setUint16(8, arquivos.length, true); f.setUint16(10, arquivos.length, true); f.setUint32(12, tamIndice, true); f.setUint32(16, pos, true);
  return new Blob([...partes, ...indice, new Uint8Array(f.buffer)], {type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'});
}
function gerarPlanilha(titulo, apostas, grupo) {
  const anos = new Set(apostas.map(a => diaDe(a.criada).slice(0, 4)));
  const abas = [...new Set(apostas.map(a => diaDe(a.criada)))].sort().map(dia => { const [a, m, d] = dia.split('-'); return {dia, nome: `${d}-${m}` + (anos.size > 1 ? `-${a}` : ''), apostas: emOrdem(apostas.filter(x => diaDe(x.criada) === dia))}; });
  const folhas = [['Fechamento', abaFechamento(titulo, abas, emOrdem(apostas))], ...abas.map(a => [a.nome, abaDia(a.dia, a.apostas, grupo)])], cab = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n';
  const REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships', PAC = 'http://schemas.openxmlformats.org/package/2006', TIPO = 'application/vnd.openxmlformats-officedocument.spreadsheetml.';
  return zipar([
    ['[Content_Types].xml', `<Types xmlns="${PAC}/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="${TIPO}sheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="${TIPO}styles+xml"/>${folhas.map((_, i) => `<Override PartName="/xl/worksheets/sheet${i + 1}.xml" ContentType="${TIPO}worksheet+xml"/>`).join('')}</Types>`],
    ['_rels/.rels', `<Relationships xmlns="${PAC}/relationships"><Relationship Id="rId1" Type="${REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>`],
    ['xl/workbook.xml', `<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="${REL}"><sheets>${folhas.map(([n], i) => `<sheet name="${n}" sheetId="${i + 1}" r:id="rId${i + 1}"/>`).join('')}</sheets><calcPr fullCalcOnLoad="1"/></workbook>`],
    ['xl/_rels/workbook.xml.rels', `<Relationships xmlns="${PAC}/relationships">${folhas.map((_, i) => `<Relationship Id="rId${i + 1}" Type="${REL}/worksheet" Target="worksheets/sheet${i + 1}.xml"/>`).join('')}<Relationship Id="rId${folhas.length + 1}" Type="${REL}/styles" Target="styles.xml"/></Relationships>`],
    ['xl/styles.xml', estilos()], ...folhas.map(([, x], i) => [`xl/worksheets/sheet${i + 1}.xml`, x]),
  ].map(([n, x]) => [n, cab + x]));
}
