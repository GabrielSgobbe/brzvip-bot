// Gera o .xlsx com tres abas: Resumo, Apostas (uma lista so, com filtro) e Saldo. Sem biblioteca: um xlsx e um zip de XML.
const xml = t => String(t).replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/g, '').replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
const RS = '"R$ "#,##0.00;-"R$ "#,##0.00;"R$ "0.00';
// nome: [tamanho, negrito, cor da letra, fundo, formato, alinhamento, linha embaixo]
const ESTILOS = {
  titulo: [18, 1, '161D1C', '', 'General', 'left'], sub: [10, 0, '5F6B69', '', 'General', 'left'], cab: [10, 1, 'FFFFFF', '1F3A37', 'General', 'center'],
  rotulo: [9, 0, '5F6B69', 'F1F4F3', 'General', 'center'], cartao: [14, 1, '161D1C', 'F1F4F3', '#,##0', 'center'], cartaoRs: [14, 1, '161D1C', 'F1F4F3', RS, 'center'], cartaoPct: [14, 1, '161D1C', 'F1F4F3', '0.0%', 'center'],
  txt: [10, 0, '161D1C', '', 'General', 'left', 1], meio: [10, 0, '161D1C', '', 'General', 'center', 1], casa: [10, 1, '161D1C', '', 'General', 'center', 1], data: [10, 0, '161D1C', '', 'dd/mm/yyyy', 'center', 1], hora: [10, 0, '161D1C', '', 'hh:mm', 'center', 1],
  odd: [10, 0, '161D1C', '', '0.00', 'right', 1], rs: [10, 0, '161D1C', '', RS, 'right', 1], qtd: [10, 0, '161D1C', '', '#,##0', 'center', 1], pct: [10, 0, '161D1C', '', '0.0%', 'right', 1],
  tTxt: [10, 1, '161D1C', 'E3E9E8', 'General', 'center'], tQtd: [10, 1, '161D1C', 'E3E9E8', '#,##0', 'center'], tRs: [10, 1, '161D1C', 'E3E9E8', RS, 'right'], tPct: [10, 1, '161D1C', 'E3E9E8', '0.0%', 'right'],
};
const NOMES_ESTILO = Object.keys(ESTILOS);
const CORES_CASA = {BETARO: ['FFFFFF', 'D93025'], VELVET: ['FFFFFF', '137333'], BR365: ['0D652D', '81C995'], '99PLAY': ['FFFFFF', '1A73E8'], BETOU: ['FFFFFF', '00796B'], JOGADA7: ['FFFFFF', '5F3DC4'], FORBET: ['0B1B24', '22C7DB']};
const coresCasa = () => Object.fromEntries(Object.values(CASAS).map(c => [c.planilha, CORES_CASA[c.planilha] || ['FFFFFF', '455A64']]));  // casa colocada pelo link: cinza
const coresRegra = () => [...Object.values(coresCasa()), ['137333', ''], ['C5221F', ''], ['B26A00', '']];

function estilos() {
  const L = Object.values(ESTILOS), CORES_REGRA = coresRegra(), formatos = [...new Set(L.map(e => e[4]))].filter(f => f !== 'General');
  return `<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><numFmts count="${formatos.length}">${formatos.map((f, i) => `<numFmt numFmtId="${164 + i}" formatCode="${xml(f)}"/>`).join('')}</numFmts>`
    + `<fonts count="${L.length}">${L.map(e => `<font>${e[1] ? '<b/>' : ''}<sz val="${e[0]}"/><color rgb="FF${e[2]}"/><name val="Calibri"/></font>`).join('')}</fonts>`
    + `<fills count="${L.length + 2}"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>${L.map(e => e[3] ? `<fill><patternFill patternType="solid"><fgColor rgb="FF${e[3]}"/></patternFill></fill>` : '<fill><patternFill patternType="none"/></fill>').join('')}</fills>`
    + `<borders count="2"><border/><border><left/><right/><top/><bottom style="thin"><color rgb="FFDDE3E2"/></bottom></border></borders><cellStyleXfs count="1"><xf/></cellStyleXfs><cellXfs count="${L.length}">${L.map((e, i) => `<xf numFmtId="${e[4] === 'General' ? 0 : 164 + formatos.indexOf(e[4])}" fontId="${i}" fillId="${i + 2}" borderId="${e[6] || 0}" xfId="0" applyNumberFormat="1" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="${e[5]}" vertical="center"/></xf>`).join('')}</cellXfs>`
    + `<dxfs count="${CORES_REGRA.length}">${CORES_REGRA.map(([l, f]) => `<dxf><font><color rgb="FF${l}"/></font>${f ? `<fill><patternFill patternType="solid"><fgColor rgb="FF${f}"/><bgColor rgb="FF${f}"/></patternFill></fill>` : ''}</dxf>`).join('')}</dxfs></styleSheet>`;
}

// celula = [valor, estilo] ou [valor, estilo, formula]; linhas = {numero: {coluna: celula}}
function aba(linhas, larguras, {juntas = [], regras = '', filtro = '', fixa = 0} = {}) {
  const cel = (ref, [v, e, f]) => {
    const s = `r="${ref}" s="${NOMES_ESTILO.indexOf(e)}"`;
    if (f) return typeof v === 'number' ? `<c ${s}><f>${xml(f)}</f><v>${v}</v></c>` : `<c ${s} t="str"><f>${xml(f)}</f><v>${xml(v ?? '')}</v></c>`;
    return v === '' || v == null ? `<c ${s}/>` : typeof v === 'number' ? `<c ${s}><v>${v}</v></c>` : `<c ${s} t="inlineStr"><is><t xml:space="preserve">${xml(v)}</t></is></c>`;
  };
  return `<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetPr><pageSetUpPr fitToPage="1"/></sheetPr><sheetViews><sheetView showGridLines="0" workbookViewId="0">${fixa ? `<pane ySplit="${fixa}" topLeftCell="A${fixa + 1}" activePane="bottomLeft" state="frozen"/>` : ''}</sheetView></sheetViews>`
    + `<cols>${larguras.map((l, i) => `<col min="${i + 1}" max="${i + 1}" width="${l}" customWidth="1"/>`).join('')}</cols><sheetData>${Object.keys(linhas).map(Number).sort((a, b) => a - b).map(n => `<row r="${n}">${Object.keys(linhas[n]).sort().map(c => cel(c + n, linhas[n][c])).join('')}</row>`).join('')}</sheetData>`
    + (filtro ? `<autoFilter ref="${filtro}"/>` : '') + (juntas.length ? `<mergeCells count="${juntas.length}">${juntas.map(j => `<mergeCell ref="${j}"/>`).join('')}</mergeCells>` : '') + regras + '<pageMargins left="0.4" right="0.4" top="0.5" bottom="0.5" header="0.3" footer="0.3"/><pageSetup paperSize="9" orientation="landscape" fitToWidth="1" fitToHeight="0"/></worksheet>';
}
const regraCasa = area => `<conditionalFormatting sqref="${area}">${Object.keys(coresCasa()).map((c, i) => `<cfRule type="cellIs" dxfId="${i}" priority="${i + 10}" operator="equal"><formula>"${c}"</formula></cfRule>`).join('')}</conditionalFormatting>`;
const nCasas = () => Object.keys(coresCasa()).length;
const corLucro = area => `<conditionalFormatting sqref="${area}"><cfRule type="cellIs" dxfId="${nCasas()}" priority="1" operator="greaterThan"><formula>0</formula></cfRule><cfRule type="cellIs" dxfId="${nCasas() + 1}" priority="2" operator="lessThan"><formula>0</formula></cfRule></conditionalFormatting>`;
const corResultado = area => `<conditionalFormatting sqref="${area}">${['Green', 'Red', 'Pendente'].map((t, i) => `<cfRule type="cellIs" dxfId="${nCasas() + i}" priority="${i + 3}" operator="equal"><formula>"${t}"</formula></cfRule>`).join('')}</conditionalFormatting>`;
const titulos = (letras, nomes) => Object.fromEntries(nomes.map((t, i) => [letras[i], [t, 'cab']]));
const serie = (a, m, d) => Date.UTC(a, m - 1, d) / 864e5 + 25569;  // a data do jeito que o Excel conta

function abaApostas(titulo, apostas) {
  const L = {2: {B: ['Apostas', 'titulo']}, 3: {B: [titulo, 'sub']}, 5: titulos('BCDEFGHIJKLM', ['DIA', 'HORA', 'CASA', 'APOSTA', 'JOGO', 'ODD', 'VALOR', 'RESULTADO', 'VOLTOU', 'PODE VOLTAR', 'LUCRO', 'NO GRUPO'])}, fim = 5 + apostas.length;
  apostas.forEach(({a, grupo}, i) => {
    const d = instante(a.criada), pend = a.situacao === 'pendente';
    L[6 + i] = {B: [serie(d.getFullYear(), d.getMonth() + 1, d.getDate()), 'data'], C: [(d.getHours() * 60 + d.getMinutes()) / 1440, 'hora'], D: [CASAS[a.casa].planilha, 'casa'], E: [curto(a) + (a.gratis ? ' (GRÁTIS)' : ''), 'txt'], F: [[...new Set(a.jogos.map(j => j.jogo))].join(' / '), 'txt'],
      G: [a.odd, 'odd'], H: [a.valor, 'rs'], I: [a.situacao[0].toUpperCase() + a.situacao.slice(1), 'meio'], J: [pend ? '' : a.voltou, 'rs'], K: [pend ? a.possivel : '', 'rs'], L: [pend ? '' : lucro(a), 'rs'], M: [grupo.replace('—', ''), 'txt']};
  });
  return aba(L, [2.8, 12, 8, 13, 52, 40, 8, 13, 13, 13, 14, 13, 30], {regras: regraCasa(`D6:D${fim}`) + corLucro(`L6:L${fim}`) + corResultado(`I6:I${fim}`), filtro: `B5:M${fim}`, fixa: 5});
}
function abaResumo(titulo, apostas) {
  const r = resumo(apostas), fim = 5 + apostas.length, f = c => `Apostas!$${c}$6:$${c}$${fim}`, L = {2: {B: ['Fechamento', 'titulo']}, 3: {B: [titulo, 'sub']}}, COL = 'BCDEFGHIJ';
  const linha = (n, rotulo, estilo, r, criterio, t = '') => {  // tudo e formula: se corrigir uma aposta na lista, o resumo acompanha
    const nomes = t ? ['tQtd', 'tRs', 'tPct'] : ['qtd', 'rs', 'pct'], conta = s => `COUNTIFS(${criterio}${s ? `,${f('I')},"${s}"` : ''})`, soma = c => `SUMIFS(${f(c)},${criterio})`;
    L[n] = {B: [rotulo, estilo], C: [r.total, nomes[0], conta('')], D: [r.green, nomes[0], conta('Green')], E: [r.red, nomes[0], conta('Red')], F: [r.pendente, nomes[0], conta('Pendente')], G: [r.apostado, nomes[1], soma('H')], H: [r.voltou, nomes[1], soma('J')], I: [r.lucro, nomes[1], soma('L')],
      J: [r.roi || 0, nomes[2], `IFERROR(I${n}/(G${n}-SUMIFS(${f('H')},${criterio},${f('I')},"Pendente")),0)`]};
  };
  let n = 9; const lugares = [];
  const bloco = (nome, coluna, estilo, grupos) => {
    L[n] = titulos(COL, [nome, 'APOSTAS', 'GREEN', 'RED', 'PENDENTE', 'APOSTADO', 'VOLTOU', 'LUCRO', 'ROI']); const ini = n + 1;
    for (const [rotulo, x] of grupos) { n++; linha(n, rotulo, estilo, x, `${f(coluna)},$B${n}`); }
    n++; linha(n, 'TOTAL', 'tTxt', r, `${f('D')},"<>"`, 1); lugares.push([ini, n]); const total = n; n += 3; return total;
  };
  const porCasa = separar(apostas, a => CASAS[a.casa].planilha), porDia = separar(apostas, a => diaDe(a.criada)).sort(([x], [y]) => x < y ? -1 : 1).map(([d, x]) => [serie(...d.split('-').map(Number)), x]);
  const t = bloco('CASA', 'D', 'casa', porCasa); bloco('DIA', 'B', 'data', porDia);
  L[5] = Object.fromEntries(['APOSTAS', 'GREEN', 'RED', 'PENDENTE', 'APOSTADO', 'VOLTOU', 'LUCRO', 'ACERTO', 'ROI'].map((x, i) => [COL[i], [x, 'rotulo']]));
  L[6] = {B: [r.total, 'cartao', `C${t}`], C: [r.green, 'cartao', `D${t}`], D: [r.red, 'cartao', `E${t}`], E: [r.pendente, 'cartao', `F${t}`], F: [r.apostado, 'cartaoRs', `G${t}`], G: [r.voltou, 'cartaoRs', `H${t}`], H: [r.lucro, 'cartaoRs', `I${t}`], I: [r.acerto || 0, 'cartaoPct', `IFERROR(C6/(C6+D6),0)`], J: [r.roi || 0, 'cartaoPct', `J${t}`]};
  return aba(L, [2.8, 15, 12, 12, 12, 16, 16, 16, 16, 12], {regras: regraCasa(`B${lugares[0][0]}:B${lugares[0][1]}`) + corLucro(`H6 ${lugares.map(([a, b]) => `I${a}:I${b}`).join(' ')}`)});
}
function abaSaldo(dias) {  // dias = evolucao(): um por linha, do mais antigo para o mais novo
  const L = {2: {B: ['Saldo', 'titulo']}, 3: {B: ['Total é o saldo livre mais as apostas em aberto, em todas as casas.', 'sub']}, 5: titulos('BCDEFG', ['DIA', 'SALDO LIVRE', 'EM ABERTO', 'TOTAL', 'LUCRO DAS APOSTAS', 'DEPÓSITOS, SAQUES E OUTROS'])};
  dias.forEach((d, i) => { const n = 6 + i; L[n] = {B: [serie(...d.dia.split('-').map(Number)), 'data'], C: [d.saldo, 'rs'], D: [d.aberto, 'rs'], E: [d.total, 'rs', `C${n}+D${n}`], F: [d.lucro, 'rs'], G: [d.fora, 'rs']}; });
  return aba(L, [2.8, 14, 16, 16, 16, 22, 32], {regras: corLucro(`F6:F${5 + dias.length}`), fixa: 5});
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
function gerarPlanilha(titulo, apostas, grupo, saldo = []) {
  const porData = [...apostas].sort((a, b) => instante(a.criada) - instante(b.criada)), cab = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n';
  const folhas = [['Resumo', abaResumo(titulo, porData)], ['Apostas', abaApostas(titulo, porData.map(a => ({a, grupo: conferir(a, grupo).texto})))], ...(saldo.length ? [['Saldo', abaSaldo(saldo)]] : [])];
  const REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships', PAC = 'http://schemas.openxmlformats.org/package/2006', TIPO = 'application/vnd.openxmlformats-officedocument.spreadsheetml.';
  return zipar([
    ['[Content_Types].xml', `<Types xmlns="${PAC}/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="${TIPO}sheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="${TIPO}styles+xml"/>${folhas.map((_, i) => `<Override PartName="/xl/worksheets/sheet${i + 1}.xml" ContentType="${TIPO}worksheet+xml"/>`).join('')}</Types>`],
    ['_rels/.rels', `<Relationships xmlns="${PAC}/relationships"><Relationship Id="rId1" Type="${REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>`],
    ['xl/workbook.xml', `<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="${REL}"><sheets>${folhas.map(([n], i) => `<sheet name="${n}" sheetId="${i + 1}" r:id="rId${i + 1}"/>`).join('')}</sheets><calcPr fullCalcOnLoad="1"/></workbook>`],
    ['xl/_rels/workbook.xml.rels', `<Relationships xmlns="${PAC}/relationships">${folhas.map((_, i) => `<Relationship Id="rId${i + 1}" Type="${REL}/worksheet" Target="worksheets/sheet${i + 1}.xml"/>`).join('')}<Relationship Id="rId${folhas.length + 1}" Type="${REL}/styles" Target="styles.xml"/></Relationships>`],
    ['xl/styles.xml', estilos()], ...folhas.map(([, x], i) => [`xl/worksheets/sheet${i + 1}.xml`, x]),
  ].map(([n, x]) => [n, cab + x]));
}
