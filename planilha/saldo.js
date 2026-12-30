// Le um unico numero: o saldo que a casa mostra no topo da pagina. So clica se a pessoa pedir para mostrar onde fica, e o clique nao chega no site.
const LUGAR = 'onde:' + location.hostname.split('.').slice(-3).join('.').replace(/^www\./, '');
let onde = null;
function dinheiro(el) {
  const m = /^(?:R\$\s*)?(\d{1,3}(?:\.\d{3})+|\d+),(\d{2})$/.exec((el?.innerText || '').replace(/\u00a0/g, ' ').trim());
  return m ? Number(m[1].replace(/\./g, '') + '.' + m[2]) : null;
}
function procurar() {  // no topo, um valor sozinho ao lado de "Saldo", "Depositar" ou "Carteira". Dois valores diferentes: nao adivinha
  const textos = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT), achados = [];
  while (textos.nextNode()) {
    if (!/\d,\d{2}\s*$/.test(textos.currentNode.data)) continue;
    let e = textos.currentNode.parentElement; const r = e.getBoundingClientRect();
    if (!r.width || r.top < 0 || r.top > 140 || dinheiro(e) === null) continue;
    for (let pai = e.parentElement, i = 0; pai && i < 5; pai = pai.parentElement, i++) {
      const t = pai.innerText || '';
      if (t.length > 80) break;
      if (/b[oô]nus/i.test(t)) break;
      if (/saldo|dep[oó]sit|carteira/i.test(t)) { achados.push(e); break; }
    }
  }
  return new Set(achados.map(dinheiro)).size === 1 ? achados[0] : null;
}
function achar() {
  try { const e = onde && document.querySelector(onde); if (e && dinheiro(e) !== null) return e; } catch {}
  return procurar();
}
// casa colocada pelo link: descobre no menu do site onde ficam as apostas da pessoa
let linkMandado = '';
function acharLink() {
  const ps = [...document.querySelectorAll('a[href]')].map(a => { try { const u = new URL(a.href); return u.origin === location.origin ? [u.pathname + u.search + u.hash, a.textContent.trim()] : null; } catch { return null; } }).filter(Boolean);
  const l = (ps.find(([p]) => /minhas[-_]?apostas|my[-_]?bets|bet[-_]?history|historico[-_]?(de[-_]?)?apostas/i.test(p)) || ps.find(([, t]) => /^(minhas apostas|hist[oó]rico de apostas)$/i.test(t)) || [''])[0];
  if (l && l !== linkMandado) { linkMandado = l; mandar({tipo: 'link', pagina: l}); }
}
let ultimo = null, iguais = 0, mandado = null;
function ler() {  // so manda valor firme: enquanto carrega, a casa pode mostrar R$ 0,00
  const v = dinheiro(achar());
  iguais = v !== null && v === ultimo ? iguais + 1 : 0; ultimo = v;
  if (v === null || v === mandado || iguais < (v ? 1 : 4)) return;
  mandado = v; mandar({tipo: 'saldo', valor: v});
}
function mandar(m) { try { chrome.runtime.sendMessage(m).catch(() => {}); } catch {} }  // extensao atualizada: recarregar a pagina

function aviso(t, some) {
  let d = document.getElementById('minhas-apostas-aviso');
  if (!d) {
    d = document.createElement('div'); d.id = 'minhas-apostas-aviso';
    d.style.cssText = 'position:fixed;z-index:2147483647;left:50%;bottom:24px;transform:translateX(-50%);max-width:90vw;background:#f2f2f2;color:#141414;font:600 15px system-ui;padding:12px 18px;border-radius:8px;pointer-events:none';
    document.body.append(d);
  }
  d.textContent = t; if (some) setTimeout(() => d.remove(), 4000);
}
function caminho(el) {
  const p = [];
  for (; el && el !== document.body; el = el.parentElement) {
    if (el.id && !/\d/.test(el.id)) { p.unshift('#' + CSS.escape(el.id)); return p.join('>'); }
    p.unshift(`${el.tagName.toLowerCase()}:nth-of-type(${[...el.parentElement.children].filter(x => x.tagName === el.tagName).indexOf(el) + 1})`);
  }
  return 'body>' + p.join('>');
}
let parar = null;
function escolher() {
  parar?.(); aviso('Clique em cima do número do seu saldo. Esc cancela.');
  let marcado = null, antes = '';
  const limpar = () => { if (marcado) marcado.style.outline = antes; marcado = null; };
  const passar = e => { limpar(); marcado = e.target; antes = marcado.style.outline; marcado.style.outline = '3px solid #a3a3a3'; };
  const engolir = e => { e.preventDefault(); e.stopImmediatePropagation(); };
  const clicar = e => {
    engolir(e);
    let el = e.target;
    for (let i = 0; i < 4 && el && dinheiro(el) === null; i++) el = el.parentElement;
    if (!el || dinheiro(el) === null) return aviso('Aí não tem um valor. Clique bem em cima do número, com o saldo visível.');
    parar(); onde = caminho(el); chrome.storage.local.set({[LUGAR]: onde}); mandado = dinheiro(el); mandar({tipo: 'saldo', valor: mandado});
    aviso('Pronto! Saldo: R$ ' + mandado.toLocaleString('pt-BR', {minimumFractionDigits: 2}) + '. Pode voltar para Minhas apostas.', true);
  };
  const tecla = e => { if (e.key === 'Escape') { parar(); aviso('Cancelado.', true); } };
  const ouvir = [['mouseover', passar], ['pointerdown', engolir], ['mousedown', engolir], ['click', clicar], ['keydown', tecla]];
  parar = () => { limpar(); ouvir.forEach(([n, f]) => removeEventListener(n, f, true)); parar = null; };
  ouvir.forEach(([n, f]) => addEventListener(n, f, true));
}
chrome.runtime.onMessage.addListener((m, _, responder) => { if (m.tipo === 'escolher') { escolher(); responder(true); } });
chrome.storage.local.get(LUGAR).then(g => { onde = g[LUGAR] || (/(^|\.)jogada7/.test(location.hostname) ? '.wallet-balance' : null); });
setInterval(() => { ler(); acharLink(); }, 1500);
