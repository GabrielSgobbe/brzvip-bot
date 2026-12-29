// Roda na pagina da casa. Le um unico numero, o saldo que ja esta na tela. Nao clica, nao preenche e nao le mais nada.
const site = siteDe(location.hostname);
let onde = casaDe(location.hostname) === 'Jogada7' ? '.wallet-balance' : null;  // nas outras procura pela palavra "Saldo"

function dinheiro(el) {
  const m = /^(?:R\$\s*)?(\d{1,3}(?:\.\d{3})+|\d+),(\d{2})$/.exec((el?.innerText || '').replace(/\u00a0/g, ' ').trim());
  return m ? Number(m[1].replace(/\./g, '') + '.' + m[2]) : null;
}
function procurar() {  // no topo da pagina, um bloco que tenha so "Saldo" e um valor. Qualquer coisa a mais: nao adivinha
  const textos = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (textos.nextNode()) {
    if (!/^\s*saldo( total)?:?\s*$/i.test(textos.currentNode.data)) continue;
    let pai = textos.currentNode.parentElement; const r = pai.getBoundingClientRect(), so = textos.currentNode.data.trim().length;
    if (!r.width || r.top < 0 || r.top > 140) continue;
    while (pai && pai.innerText.trim().length <= so) pai = pai.parentElement;  // o primeiro bloco que tem mais que a palavra "Saldo"
    if (!pai || !/^saldo( total)?:?\s*(R\$\s*)?[\d.]+,\d{2}$/i.test(pai.innerText.trim())) continue;
    const v = [...pai.querySelectorAll('*')].find(e => dinheiro(e) !== null);
    if (v) return v;
  }
  return null;
}
function achar() {
  try { const e = onde && document.querySelector(onde); if (e && dinheiro(e) !== null) return e; } catch {}
  return procurar();
}

function caminho(el) {
  const p = [];
  for (; el && el !== document.body; el = el.parentElement) {
    if (el.id && !/\d/.test(el.id)) { p.unshift('#' + CSS.escape(el.id)); return p.join('>'); }
    const iguais = [...el.parentElement.children].filter(x => x.tagName === el.tagName);
    p.unshift(el.tagName.toLowerCase() + `:nth-of-type(${iguais.indexOf(el) + 1})`);
  }
  return 'body>' + p.join('>');
}

let ultimo = null, iguais = 0;
function ler(forcar) {  // so manda valor firme: enquanto carrega, a casa pode mostrar R$ 0,00
  const valor = dinheiro(achar());
  iguais = valor !== null && valor === ultimo ? iguais + 1 : 0; ultimo = valor;
  if (valor === null || !forcar && iguais < (valor ? 1 : 4)) return false;
  try { chrome.runtime.sendMessage({tipo: 'saldo', valor, forcar: !!forcar}).catch(() => {}); } catch {}  // a extensao foi atualizada: recarregar a pagina
  return true;
}

function aviso(t) {
  let d = document.getElementById('oddnamira-aviso');
  if (!d) {
    d = document.createElement('div'); d.id = 'oddnamira-aviso';
    d.style.cssText = 'position:fixed;z-index:2147483647;left:50%;bottom:24px;transform:translateX(-50%);max-width:90vw;background:linear-gradient(145deg,#f5f5f5,#b8b8b8);color:#101010;box-shadow:0 6px 18px #0008;font:600 15px system-ui;padding:12px 18px;border-radius:14px;pointer-events:none';
    document.body.append(d);
  }
  d.textContent = t; clearTimeout(aviso.t); return d;
}

let parar = null;
function escolher() {
  parar?.();
  aviso('Clique em cima do número do seu saldo. Esc cancela.');
  let marcado = null, antes = '';
  const limpar = () => { if (marcado) marcado.style.outline = antes; marcado = null; };
  const passar = e => { limpar(); marcado = e.target; antes = marcado.style.outline; marcado.style.outline = '3px solid #a3a3a3'; };
  const clicar = e => {
    e.preventDefault(); e.stopImmediatePropagation();
    let el = e.target;
    for (let i = 0; i < 4 && el && dinheiro(el) === null; i++) el = el.parentElement;
    if (!el || dinheiro(el) === null) return aviso('Aí não tem um valor. Clique bem em cima do número, com o saldo visível.');
    const c = caminho(el), v = dinheiro(el);
    parar();
    onde = c; chrome.storage.local.set({['onde:' + site]: c});
    aviso('Pronto! Saldo encontrado: R$ ' + v.toLocaleString('pt-BR', {minimumFractionDigits: 2}));
    aviso.t = setTimeout(() => document.getElementById('oddnamira-aviso')?.remove(), 4000);
    ler(true);
  };
  const tecla = e => { if (e.key === 'Escape') { parar(); document.getElementById('oddnamira-aviso')?.remove(); } };
  parar = () => { limpar(); removeEventListener('mouseover', passar, true); removeEventListener('click', clicar, true); removeEventListener('keydown', tecla, true); parar = null; };
  addEventListener('mouseover', passar, true); addEventListener('click', clicar, true); addEventListener('keydown', tecla, true);
}

chrome.runtime.onMessage.addListener((m, _, responder) => {
  if (m.tipo === 'escolher') { escolher(); responder({ok: true}); }
  if (m.tipo === 'atualizar') responder({leu: ler(true)});
  if (m.tipo === 'estado') responder({valor: dinheiro(achar())});
});
chrome.storage.local.get('onde:' + site).then(g => { onde = g['onde:' + site] || onde; ler(); });
setInterval(() => { if (!document.hidden || performance.now() < 40000) ler(); }, 2000);
