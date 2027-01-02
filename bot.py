"""Bot de super odds em SIMULACAO: avisa, registra e confere. Nunca aposta.

  py bot.py --teste   uma rodada na tela, sem Telegram e sem gravar
  py bot.py           roda direto (precisa do arquivo token.txt)
"""
import html
import json
import logging
import queue
import re
import secrets
import socket
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import Counter
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path

import app
import jogada7
import resultados
import valor

PASTA = Path(__file__).resolve().parent
CFG = json.loads((PASTA / "config.json").read_text(encoding="utf-8"))
TOPICOS = {"valor": ("💎", "Odds de valor"), "arriscada": ("🎟", "Outras turbinadas"),
           "resultados": ("🏁", "Resultados"), "tabela": ("📝", "Tabela de lucro"),
           "menu": ("📈", "Minhas apostas")}
EMOJI = {"green": "✅", "red": "❌", "anulada": "🔄"}
NOME = {"green": "green", "red": "red", "anulada": "devolvida"}
FRASE = {"green": "GREEN · o bot acertou", "red": "RED · o bot errou", "anulada": "DEVOLVIDA · o valor da aposta volta",
         "pendente": "EM ANDAMENTO"}
FRASE_NAO = {"green": "GREEN · bateu, mas o bot não recomendava", "red": "RED · não bateu, e o bot não recomendava"}


def frase(r):
    """Acerto ou erro do bot so existe quando ele recomendou a entrada."""
    return FRASE_NAO.get(r["status"], FRASE[r["status"]]) if r["rec"] == "nao" else FRASE[r["status"]]
log = logging.getLogger("bot")
LIGOU = time.time()


def br(n, casas=2):
    return f"{n:,.{casas}f}".replace(",", "_").replace(".", ",").replace("_", ".")


def reais(n):
    return ("+" if n >= 0 else "-") + "R$ " + br(abs(n))


def agora():
    return datetime.now(timezone.utc)


def quando(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


# ---------- banco ----------

def abrir_banco(caminho):
    db = sqlite3.connect(caminho, timeout=30)
    db.row_factory = sqlite3.Row
    db.executescript("""
      CREATE TABLE IF NOT EXISTS apostas(
        id INTEGER PRIMARY KEY, chave TEXT UNIQUE, criada TEXT, inicio TEXT, jogo TEXT, liga TEXT, esporte INT,
        selo TEXT, pernas TEXT, casas TEXT, odd REAL, chance REAL, valor REAL, referencia TEXT, rec TEXT,
        stake REAL, status TEXT DEFAULT 'pendente', fechada TEXT, perguntada INT DEFAULT 0);
      CREATE TABLE IF NOT EXISTS salvas(usuario INT, aposta INT, PRIMARY KEY(usuario, aposta));
      CREATE TABLE IF NOT EXISTS estado(k TEXT PRIMARY KEY, v TEXT);""")
    app.preparar(db)
    tem = {r[1] for r in db.execute("PRAGMA table_info(apostas)")}
    for c in ("msg INT", "texto TEXT", "botoes TEXT", "extra TEXT", "visto TEXT", "encerrada TEXT", "avisada TEXT", "revista INT", "antecipada INT"):
        if c.split()[0] not in tem:
            db.execute(f"ALTER TABLE apostas ADD COLUMN {c}")
    db.commit()
    return db


def ler(db, k):
    r = db.execute("SELECT v FROM estado WHERE k=?", (k,)).fetchone()
    return r["v"] if r else None


def gravar(db, k, v):
    db.execute("INSERT OR REPLACE INTO estado VALUES(?,?)", (k, str(v)))
    db.commit()


# ---------- telegram ----------

class Telegram:
    def __init__(self, token):
        self.token = token
        self.url = f"https://api.telegram.org/bot{token}/"

    def __call__(self, metodo, foto=None, **dados):
        if foto:
            lim = secrets.token_hex(16)
            corpo = b"".join(
                f'--{lim}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n'
                f'{v if isinstance(v, str) else json.dumps(v)}\r\n'.encode() for k, v in dados.items())
            corpo += (f'--{lim}\r\nContent-Disposition: form-data; name="photo"; filename="entrada.png"\r\n'
                      f'Content-Type: image/png\r\n\r\n').encode() + foto + f"\r\n--{lim}--\r\n".encode()
            tipo = f"multipart/form-data; boundary={lim}"
        else:
            corpo, tipo = json.dumps(dados).encode(), "application/json"
        req = urllib.request.Request(self.url + metodo, corpo, {"Content-Type": tipo})
        for _ in range(3):
            try:
                with urllib.request.urlopen(req, timeout=40) as r:
                    return json.load(r)["result"]
            except urllib.error.HTTPError as e:
                erro = json.loads(e.read() or b"{}")
                if e.code == 429:
                    time.sleep(erro.get("parameters", {}).get("retry_after", 5) + 1)
                    continue
                raise RuntimeError(f"Telegram {metodo}: {erro.get('description', e.code)}") from None
        raise RuntimeError(f"Telegram {metodo}: limite de envios")


def enviar(db, tg, topico, texto, botoes=None, foto=None, **mais):
    d = {"chat_id": ler(db, "chat"), "parse_mode": "HTML", **mais}
    if ler(db, "topico_" + topico):
        d["message_thread_id"] = int(ler(db, "topico_" + topico))
    if botoes:
        d["reply_markup"] = {"inline_keyboard": botoes}
    if foto:
        return tg("sendPhoto", foto=foto, caption=texto, **d)
    return tg("sendMessage", text=texto, link_preview_options={"is_disabled": True}, **d)


# ---------- coleta ----------

_tinha = set()  # casas que ja mostraram super odds


def ler_casa(casa):
    odds, falhou = jogada7.super_odds(CFG) if casa == "Jogada7" else valor.super_odds(casa, CFG)
    if odds:
        _tinha.add(casa)
    elif casa in _tinha:  # o site as vezes responde vazio por um instante: nao pode encerrar tudo
        raise ValueError("resposta vazia")
    for p in odds:
        try:
            taxa = resultados.taxa_recente(p)
            if taxa is not None:
                valor.combinar(p, taxa, CFG)
        except Exception as e:  # sem historico, vale a chance das odds
            log.warning("historico na chance falhou: %r", e)
            if isinstance(e, OSError):
                break  # ESPN fora do ar: nao insiste jogador por jogador
    return odds, falhou


def vigiar(casa, fila):
    """Uma linha por casa: a rapida avisa na hora, sem esperar a lenta."""
    while True:
        comeco = time.time()
        try:
            odds, falhou = ler_casa(casa)
            fila.put((casa, odds, falhou))
            log.info("%s: %d super odds em %.0fs%s", casa, len(odds), time.time() - comeco,
                     f" ({len(falhou)} jogos falharam)" if falhou else "")
        except Exception as e:
            log.warning("casa %s fora: %r", casa, e)
        time.sleep(max(15, CFG["intervalo_segundos"] - (time.time() - comeco)))


def antigas(db):
    """{chave: casas} dos alertas de quando um cartao juntava varias casas (chave sem @casa). Seguem no mesmo cartao, sem repetir aviso."""
    return {r["chave"]: r["casas"].split(", ") for r in db.execute(
        "SELECT chave, casas FROM apostas WHERE chave NOT LIKE '%@%' AND (msg IS NOT NULL OR rec IN ('cheia','meia'))")}


def juntar(vivo, velhas={}):
    """{chave: super odds do cartao}. Cada casa tem o seu cartao; so os alertas antigos ('velhas') tem mais de uma, a melhor odd primeiro."""
    grupos = {}
    for hora, odds, _ in vivo.values():
        for p in odds if fresco(hora) else ():
            if quando(p["inicio"]) > agora() + timedelta(minutes=2):
                k = valor.chave(p)
                velha = k.rpartition("@")[0]
                grupos.setdefault(velha if p["casa"] in velhas.get(velha, ()) else k, []).append(p)
    for g in grupos.values():
        g.sort(key=lambda p: -p["odd"])
    return grupos


def fresco(hora):
    return time.time() - hora < 600


def golden(p):
    return p["selo"] == "Golden Boost"


def vale_avisar(p):
    """O padrao do grupo de referencia (264 alertas de 18 a 28/12/2026): toda Golden Boost sai, qualquer que seja a chance;
    so ficam de fora as iscas de odd 10. As outras turbinadas so saem com valor e com chance alta de bater."""
    if p["rec"] == "promo":
        return CFG["avisar_promocoes"]
    return golden(p) or (p["rec"] in ("cheia", "meia") and p["chance"] >= CFG["chance_turbinada"])


def aba(p):
    """Golden Boost na aba principal; as outras turbinadas ficam separadas."""
    return "valor" if golden(p) else "arriscada"


def stake_de(p):
    cheia = min(CFG["stake"], p.get("limite") or CFG["stake"])
    if golden(p) and p["rec"] != "promo":  # valor fixo, como no grupo de referencia
        return cheia
    return {"cheia": cheia, "meia": cheia / 2, "promo": 1.0, "nao": 0.0}[p["rec"]]


def parecidas(db, p):
    """Como foram as super odds do mesmo esporte com chance parecida, no nosso proprio historico."""
    r = db.execute("""SELECT count(*) n, sum(g) g FROM (SELECT max(status='green') g FROM apostas WHERE status IN ('green','red')
                      AND rec!='promo' AND esporte=? AND abs(chance-?)<=0.05 GROUP BY jogo, inicio, pernas)""",  # a mesma odd em 3 casas conta uma vez
                   (p["esporte"], p["chance"])).fetchone()
    return f"{100 * r['g'] / r['n']:.0f}% ({r['n']} jogos)" if r["n"] >= 20 else None


def texto_alerta(g, historico=None, iguais=None, atualizada=None, lancada=None):
    p, e = g[0], html.escape
    hora = quando(p["inicio"]).astimezone().strftime("%d/%m · %H:%M")
    linhas = [f"🔥 <b>{e(CFG['nome'])}</b> 🔥", ""]
    jogo = [f"🏟 <b>{e(p['jogo'].replace(' vs. ', ' x '))}</b>",
              f"🗓 {e(p['liga'])} · {hora}"]
    jogo += [f"👉 {e(x['mercado'])}: <b>{e(x['escolha'])}</b>" for x in p["pernas"]]
    jogo += [f"💵 De {br(p['odd_base'])} por <b>{br(p['odd'])}</b>", ""]
    if not CFG["cartao"]:  # no cartao o jogo ja aparece na imagem
        linhas += jogo
    if stake_de(p):
        linhas += [f"💰 <b>VALOR:</b> {br(stake_de(p))}"]
        if p.get("limite"):
            linhas += [f"🚧 <b>LIMITE:</b> {br(p['limite'])}"]
        linhas += [""]
    linhas += [f"⚡ <b>Super Odd</b> · {e(' / '.join(x['casa'] for x in g))} · <b>{e(p['selo'])}</b>",
               f"🎯 <b>Chance de bater: {p['chance']:.0%}</b>",
               f"💡 Odd justa {br(p['justa'])} · a casa paga {br(p['odd'])}"]
    if "taxa" in p:
        linhas.append(f"🔎 Pelas odds: {p['chance_casa']:.0%} · pelos últimos jogos: {p['taxa']:.0%}")
    if historico:
        linhas.append(f"📊 Últimos jogos dele: {e(historico)}")
    if iguais:
        linhas.append(f"📈 Super Odds parecidas já bateram {iguais}")
    if p["referencia"] == "estimada":
        linhas.append("⚠️ Chance estimada: a casa não mostra o outro lado do mercado")
    uso = next((f" · {br(x['usadas'], 0)} de {br(x['maximo'], 0)} já usadas" for x in g if x.get("usadas") is not None and x.get("maximo")), "")
    linhas.append(f"🕐 Lançada em {(quando(lancada) if lancada else agora()).astimezone():%d/%m às %H:%M}")
    linhas.append(f"⏳ Vale até {quando(p['inicio']).astimezone():%d/%m %H:%M} ou esgotar{uso}")
    linhas += ["", {"cheia": "🟩 <b>O bot recomenda essa entrada</b>",
                    "meia": "🟨 <b>O bot recomenda meia banca nessa entrada</b>",
                    "nao": "🟥 <b>O bot não recomenda essa entrada</b>",
                    "promo": "🎁 <b>Promoção especial</b>: costuma ter limite de R$ 1 ou exigir cadastro novo. "
                             "Não entra na assertividade"}[p["rec"]]]
    if atualizada:
        linhas += ["", f"🔄 Atualizada às {atualizada}"]
    return "\n".join(linhas)


def link_de(p):
    """Bilhete pronto quando a casa permite; senao, a pagina do jogo."""
    if p.get("bilhete"):
        try:
            return jogada7.link_bilhete(p)
        except Exception as e:
            log.warning("bilhete pronto falhou: %r", e)
    return valor.link(p["casa"], p["evento_id"])


def religar(id_, evento, linhas):
    """Botoes com os enderecos de agora. A Jogada7 abre direto com o bilhete; as outras montam o bilhete dentro do Telegram,
    no app, e de la abrem a casa. Sem o app no ar, vao direto para o jogo na casa."""
    def novo(b):
        casa, codigo = app.casa_de(b["url"]) if "url" in b else (None, None)
        if not casa or not id_:
            return b
        if casa == "Jogada7":
            return dict(b, url=f"{valor.site(casa)}/c/{codigo}" if codigo else valor.link(casa, evento))
        return dict(b, url=direto(f"a{id_}-{casa}") or valor.link(casa, evento))
    casas = [[novo(b) for b in l] for l in linhas if not any(x in str(l) for x in ("Salvar aposta", "Minhas apostas"))]
    return casas + bool(CFG["minhas_apostas"]) * [linha_minhas(id_)]


DIRETO = {}  # app cadastrado no BotFather: {"bot", "nome", "url"}; abre direto do grupo


def direto(parametro):
    """Link que abre o app dentro do Telegram, sem passar pela conversa. So vale se o endereco cadastrado for o de agora."""
    return f"https://t.me/{DIRETO['bot']}/{DIRETO['nome']}?startapp={parametro}" if app.url and DIRETO.get("url") == app.url else None


def linha_minhas(id_):
    if direto("minhas"):
        return [{"text": "💾 Salvar aposta", "url": direto(f"s{id_}")}, {"text": "📊 Minhas apostas", "url": direto("minhas")}]
    return [{"text": "💾 Salvar aposta", "callback_data": f"salvar:{id_}"}, {"text": "📊 Minhas apostas", "callback_data": "minhas:"}]


def botoes(g, id_):
    um = len(g) == 1
    bs = [{"text": "🎯 APOSTAR AGORA" if um else f"🎯 {x['casa']} · {br(x['odd'])}",
           "url": link_de(x)} for x in g]
    return religar(id_, g[0]["evento_id"], [bs[i:i + 2] for i in range(0, len(bs), 2)])


def imagem(p):
    import cartao  # so precisa do Pillow se o cartao estiver ligado
    hora = quando(p["inicio"]).astimezone().strftime("%d/%m · %H:%M")
    return cartao.gerar(p, stake_de(p) or CFG["stake"], hora, CFG["nome"], br)


def historico_de(p):
    try:
        return resultados.ultimos_jogos(p)
    except Exception as e:
        log.warning("historico falhou: %r", e)


def retrato(g):
    """O que, quando muda, faz a mensagem ser editada."""
    p = g[0]
    uso = max((100 * x["usadas"] // x["maximo"] // 25 for x in g if x.get("usadas") is not None and x.get("maximo")), default=0)
    return {"casas": [[x["casa"], x["odd"]] for x in g], "base": p["odd_base"], "chance": round(100 * p["chance"]), "rec": p["rec"], "uso": uso}


def mudou(antes, depois):
    pequena = abs(antes["chance"] - depois["chance"]) < 2 and abs(antes["base"] / depois["base"] - 1) < 0.02
    return any(antes[k] != depois[k] for k in ("casas", "rec", "uso")) or not pequena


def processar(db, tg, grupos):
    for k, g in grupos.items():
        p = g[0]
        r = db.execute("SELECT id, rec, msg FROM apostas WHERE chave=?", (k,)).fetchone()
        # Cada odd sai uma vez so. Recomendada no banco = ja saiu, mesmo sem 'msg': os primeiros alertas nao guardavam o numero da mensagem.
        if r and (r["msg"] or r["rec"] in ("cheia", "meia") or not vale_avisar(p) or not (golden(p) or r["rec"] == "nao")):
            continue
        dados = {"criada": agora().isoformat(), "inicio": p["inicio"], "jogo": p["jogo"], "liga": p["liga"], "esporte": p["esporte"],
                 "selo": p["selo"], "pernas": json.dumps(p["pernas"], ensure_ascii=False), "casas": ", ".join(x["casa"] for x in g),
                 "odd": p["odd"], "chance": p["chance"], "valor": p["valor"], "referencia": p["referencia"], "rec": p["rec"], "stake": stake_de(p)}
        if r:
            id_ = r["id"]
            db.execute(f"UPDATE apostas SET {','.join(c + '=?' for c in dados)} WHERE id=?", (*dados.values(), id_))
        else:
            id_ = db.execute(f"INSERT INTO apostas(chave,{','.join(dados)}) VALUES(?{',?' * len(dados)})", (k, *dados.values())).lastrowid
        try:
            if vale_avisar(p):
                extra = [historico_de(p), parecidas(db, p)]
                texto, bs = texto_alerta(g, *extra, lancada=dados["criada"]), botoes(g, id_)
                m = enviar(db, tg, aba(p), texto, bs, imagem(p) if CFG["cartao"] else None)
                db.execute("UPDATE apostas SET msg=?, texto=?, botoes=?, extra=?, visto=? WHERE id=?",
                           (m["message_id"], texto, json.dumps(bs), json.dumps(extra), json.dumps(retrato(g)), id_))
                db.commit()
                time.sleep(3)  # o Telegram limita a 20 mensagens por minuto em grupo
        except Exception:
            db.rollback()  # nao saiu no Telegram: tenta de novo na proxima rodada
            raise
        db.commit()


def editar(db, tg, r, texto, bs, foto=None, escrita=False):
    d = {"chat_id": ler(db, "chat"), "message_id": r["msg"], "reply_markup": {"inline_keyboard": bs}}
    try:
        if foto:
            tg("editMessageMedia", foto=foto, media={"type": "photo", "media": "attach://photo", "caption": texto, "parse_mode": "HTML"}, **d)
        elif CFG["cartao"] and not escrita:
            tg("editMessageCaption", caption=texto, parse_mode="HTML", **d)
        else:
            tg("editMessageText", text=texto, parse_mode="HTML", link_preview_options={"is_disabled": True}, **d)
    except RuntimeError as e:  # mensagem apagada, por exemplo: segue a vida
        log.warning("%s", e)
    time.sleep(1)


def atualizar(db, tg, grupos, vivo):
    """Mantem as mensagens ja enviadas iguais ao que a casa mostra agora. O placar usa a odd do primeiro aviso."""
    for r in db.execute("SELECT * FROM apostas WHERE msg IS NOT NULL AND status='pendente' "
                        "AND (encerrada IS NULL OR inicio>?)", (agora().strftime("%Y-%m-%dT%H:%M:%SZ"),)).fetchall():
        if db.execute("SELECT status FROM apostas WHERE id=?", (r["id"],)).fetchone()[0] != "pendente":
            continue  # o resultado saiu agora mesmo, na outra thread: o alerta ja mostra green ou red
        g, hora = grupos.get(r["chave"]), f"{datetime.now():%H:%M}"
        if not g:
            if r["encerrada"]:
                continue
            comecou = quando(r["inicio"]) <= agora() + timedelta(minutes=2)
            sabe = all(c in vivo and fresco(vivo[c][0]) and r["chave"].split(":")[0] not in vivo[c][2] for c in r["casas"].split(", "))
            if not comecou and not sabe:
                continue  # a casa nao respondeu: nao da para dizer que acabou
            motivo = "o jogo vai começar" if comecou else "esgotou ou a casa tirou do ar"
            editar(db, tg, r, f"⛔ <b>ENCERRADA às {hora}</b> · {motivo}\n\n{r['texto']}", json.loads(r["botoes"])[-1:] if CFG["minhas_apostas"] else [])
            db.execute("UPDATE apostas SET encerrada=? WHERE id=?", (agora().isoformat(), r["id"]))
            db.commit()
            continue
        antes, depois = json.loads(r["visto"]), retrato(g)
        ligando = not app.url and time.time() - LIGOU < 900  # espera o endereco ser conferido antes de mexer
        atuais = json.loads(r["botoes"])
        bs = atuais if ligando else religar(r["id"], r["chave"].split(":")[0], atuais)
        if not r["encerrada"] and not mudou(antes, depois):
            if bs != atuais:
                try:
                    tg("editMessageReplyMarkup", chat_id=ler(db, "chat"), message_id=r["msg"], reply_markup={"inline_keyboard": bs})
                except RuntimeError as e:
                    log.warning("%s", e)
                db.execute("UPDATE apostas SET botoes=? WHERE id=?", (json.dumps(bs), r["id"]))
                db.commit()
                time.sleep(1)
            continue
        texto = texto_alerta(g, *json.loads(r["extra"]), hora, r["criada"])
        if antes["casas"] != depois["casas"]:
            bs = botoes(g, r["id"])
        trocou = antes["casas"][0] != depois["casas"][0] or antes["base"] != depois["base"]
        editar(db, tg, r, texto, bs, imagem(g[0]) if CFG["cartao"] and trocou else None)
        casas = r["casas"].split(", ")
        db.execute("UPDATE apostas SET texto=?, botoes=?, visto=?, encerrada=NULL, casas=? WHERE id=?",
                   (texto, json.dumps(bs), json.dumps(depois), ", ".join(casas + [x["casa"] for x in g if x["casa"] not in casas]), r["id"]))
        db.commit()


# ---------- resultados e placar ----------

def fechar(db, id_, status):
    db.execute("UPDATE apostas SET status=?, fechada=? WHERE id=?", (status, agora().isoformat(), id_))
    db.commit()


def com_resultado(r):
    """O alerta com a situacao no topo, no lugar do que so servia antes do jogo."""
    linhas = [l for l in r["texto"].split("\n") if not l.startswith(("⏳", "🔄"))]
    corpo = "\n".join(linhas).replace("O bot recomenda", "O bot recomendou").replace("O bot não recomenda ", "O bot não recomendou ").strip()
    return f"{EMOJI.get(r['status'], '🔴')} <b>{frase(r)}</b>\n\n{corpo}"


def linhas_resultado(r):
    escolha = " + ".join(f"{x['mercado']}: {x['escolha']}" for x in json.loads(r["pernas"]))
    ganho = f" · <b>{reais(lucro(r))}</b>" if r["status"] in ("green", "red") else ""
    return (f"{EMOJI.get(r['status'], '🔴')} <b>{frase(r)}</b>\n👉 {html.escape(escolha)}\n"
            f"💵 {html.escape(r['casas'])} · odd {br(r['odd'])}{ganho}")


def dados_do_cartao(rs, sit):
    """O que o cartao do jogo mostra. Tambem serve para saber se algo mudou desde a ultima edicao."""
    times = sit["times"] if sit else [[n, None, None] for n in re.split(r"\s+vs\.?\s+", rs[0]["jogo"])][:2]
    linhas, iguais = [], {}  # a mesma aposta, com a mesma odd, em varias casas: uma linha so, com o nome de todas
    for r, feitas in zip(rs, sit["pernas"] if sit else [[None] * 9] * len(rs)):
        iguais.setdefault((r["pernas"], r["odd"], r["status"], r["rec"]), []).append((r, feitas))
    for grupo in iguais.values():
        r, feitas = grupo[0]
        casas = ", ".join(dict.fromkeys(x["casas"] for x, _ in grupo))
        pernas = json.loads(r["pernas"])
        nomes = [resultados.titulo_perna(p) for p in pernas]
        citados = [t for t in times if len(pernas) == 1 and any(resultados.mesmo_nome(t[0], x) for x in (pernas[0]["escolha"], nomes[0][0]))]
        pe = f"{br(r['odd'])} · {casas}" + (" · o bot não recomendava" if r["rec"] == "nao" else "")
        linhas.append({"titulo": nomes[0][0] if len(pernas) == 1 else f"Múltipla · {len(pernas)} seleções",
                       "sub": f"{nomes[0][1]} · {pe}" if len(pernas) == 1 else pe, "status": r["status"],
                       "foto": next((f.foto for f in feitas if getattr(f, "foto", None)), None),
                       "escudo": citados[0][2] if len(citados) == 1 else None,
                       "pernas": [{"texto": f"{n[0]} · {n[1]}", "res": f if r["status"] != "pendente" or getattr(f, "certo", False) else None, "feito": getattr(f, "feito", None),
                                   "linha": getattr(f, "linha", None), "falta": resultados.faltam(f) if r["status"] == "pendente" and sit and sit["fase"] == "vivo" else None, "nota": getattr(f, "nota", None) if r["status"] != "pendente" else None}
                                  for n, f in zip(nomes, feitas)]})
    return {"fase": sit["fase"] if sit else "final", "tempo": sit["tempo"] if sit else "", "relogio": sit.get("relogio") if sit else None, "times": times, "linhas": linhas,
            "nome": CFG["nome"], "data": f"{quando(rs[0]['inicio']).astimezone():%d/%m}"}


def legenda(rs, c):
    (a, ga, _), (b, gb, _) = c["times"]
    titulo = html.escape(f"{a} {ga} x {gb} {b}" if ga is not None and gb is not None else f"{a} x {b}")
    n = Counter(r["status"] for r in rs)
    conta = [f"{EMOJI[s]} {n[s]} {nome}{'s' * (n[s] > 1 and s == 'anulada')}" for s, nome in NOME.items() if n[s]]
    if c["fase"] == "vivo":
        conta.append(f"⏳ {n['pendente']} em jogo")
        linhas = [f"🔴 <b>EM ANDAMENTO</b>{' · ' + c['tempo'] if c['tempo'] else ''}", f"📊 <b>{titulo}</b>", " · ".join(conta)]
    else:
        conta += [f"⏳ {n['pendente']} conferindo"] * bool(n["pendente"])
        linhas = [f"📊 <b>{titulo}</b>", " · ".join(conta)] + [f"💰 Nesse jogo: <b>{reais(sum(map(lucro, rs)))}</b>"] * bool(n["green"] + n["red"])
    if not CFG["cartao"]:  # sem imagem, as apostas vao escritas
        linhas += [""] + ["\n\n".join(map(linhas_resultado, rs[:12]))]
    return "\n".join(linhas)


def apagar(db, tg, msg):
    try:
        tg("deleteMessage", chat_id=ler(db, "chat"), message_id=msg)
    except RuntimeError as e:
        log.warning("%s", e)


def apagar_cartoes(db, tg, chaves):
    for k in chaves:
        apagar(db, tg, json.loads(ler(db, k))["msg"])
        db.execute("DELETE FROM estado WHERE k=?", (k,))
    db.commit()


def mostrar_jogo(db, tg, k, rs, c, velhos=(), tarde=False):
    """Um cartao por jogo, na aba Resultados. Durante o jogo ele e editado em silencio; no fim sai um novo, que toca o aviso, no lugar do antigo.
    Com 'tarde' (jogo de muitas horas atras) o final tambem entra em silencio, no mesmo cartao.
    'velhos' sao os cartoes que sairam nas abas de alerta, antes de existir a Resultados: mudam de aba em silencio."""
    antes = json.loads(ler(db, k) or "null")
    visto = json.dumps([dict(c, relogio=None), len(rs)], ensure_ascii=False)  # so o relogio ter andado nao vale uma edicao
    if antes and antes["visto"] == visto:
        return
    texto, foto = legenda(rs, c), None
    if CFG["cartao"]:
        import cartao
        foto = cartao.jogo(dict(c, linhas=c["linhas"][:10]))
    vivo = c["fase"] == "vivo"
    if antes and (vivo or tarde or not antes["vivo"]):
        gravar(db, k, json.dumps({"msg": antes["msg"], "vivo": vivo, "visto": visto, "so_valor": True}))
        editar(db, tg, antes, texto, [], foto)
        return
    m = enviar(db, tg, "resultados", texto, foto=foto, disable_notification=vivo or bool(velhos))
    gravar(db, k, json.dumps({"msg": m["message_id"], "vivo": vivo, "visto": visto, "so_valor": True}))
    if antes:
        apagar(db, tg, antes["msg"])
    apagar_cartoes(db, tg, velhos)
    time.sleep(3)  # o Telegram limita a 20 mensagens por minuto em grupo


def acompanhar(db, tg):
    """Na aba Resultados, o cartao do jogo, do 'em andamento' ate o green, red ou devolvida. O alerta so e editado com a situacao, sem mensagem nova.
    So as Odds de valor (Golden Boost) tem cartao; as outras turbinadas, que incluem toda a Jogada7, mostram o resultado no proprio alerta.
    Cartao de antes dessa regra (sem 'so_valor') que tenha turbinada e refeito sem ela, ou apagado se so tinha turbinada.
    O cartao 'em andamento' com tudo decidido continua ate o placar final: as odds costumam bater antes de o jogo acabar.
    'avisada' guarda a ultima situacao escrita no alerta; o que falhar no Telegram sai na proxima volta.
    Devolve quantos cartoes estao com o jogo rolando."""
    ao_vivo = 0
    iso = lambda h: (agora() - timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")
    jogos, antigas = {}, ("cartao:valor:", "cartao:arriscada:")
    for r in db.execute(f"""SELECT * FROM apostas WHERE {app.ENTRADA} AND ((status='pendente' AND inicio<=? AND inicio>?)
                            OR (status IN ('green','red','anulada') AND avisada IS NOT status)
                            OR EXISTS(SELECT 1 FROM estado WHERE k IN (?||jogo||':'||inicio, ?||jogo||':'||inicio))
                            OR (status IN ('green','red','anulada') AND inicio>? AND EXISTS(SELECT 1 FROM estado
                                WHERE k='cartao:'||jogo||':'||inicio AND v LIKE '%"vivo": true%'))
                            OR (selo IS NOT 'Golden Boost' AND status!='sem_resultado' AND EXISTS(SELECT 1 FROM estado
                                WHERE k='cartao:'||jogo||':'||inicio AND v NOT LIKE '%"so_valor"%'))) ORDER BY id""", (iso(0), iso(6), *antigas, iso(96))).fetchall():
        jogos.setdefault((r["jogo"], r["inicio"]), r)
    for (jogo, inicio), um in jogos.items():
        rs = [no_maximo(r) for r in db.execute(f"SELECT * FROM apostas WHERE jogo=? AND inicio=? AND {app.ENTRADA} "
                                    "AND status!='sem_resultado' ORDER BY id", (jogo, inicio))]
        chave, velhos = f"cartao:{jogo}:{inicio}", [v for a in antigas if ler(db, v := f"{a}{jogo}:{inicio}")]
        if not any(map(golden, rs)):
            apagar_cartoes(db, tg, velhos + [chave] * bool(ler(db, chave)))
        resolvidas = any(r["status"] != "pendente" for r in rs)
        try:
            sit = resultados.situacao(jogo, inicio, um["esporte"], [json.loads(r["pernas"]) for r in rs])
        except Exception as e:
            log.warning("situacao do jogo falhou: %r", e)
            if inicio > iso(12):
                continue  # ESPN fora do ar: tenta na proxima volta
            sit = None
        if not resolvidas and (not sit or sit["fase"] != "vivo"):
            continue  # nao comecou, ou acabou e o resultado ainda nao foi conferido
        ouro = [i for i, r in enumerate(rs) if golden(r)]
        do_cartao = [rs[i] for i in ouro]
        try:
            if any(r["status"] != "pendente" for r in do_cartao) or (ouro and sit and sit["fase"] == "vivo"):
                ao_vivo += bool(sit and sit["fase"] == "vivo")
                so_ouro = sit and dict(sit, pernas=[sit["pernas"][i] for i in ouro])
                mostrar_jogo(db, tg, chave, do_cartao, dados_do_cartao(do_cartao, so_ouro), velhos, inicio < iso(6))
        except Exception as e:  # um jogo com problema nao segura os outros
            log.warning("cartao do jogo falhou %s: %r", jogo, e)
            continue
        for r in rs:
            if r["avisada"] != r["status"]:
                if r["msg"]:
                    editar(db, tg, r, com_resultado(r), [linha_minhas(r["id"])[1:]] if CFG["minhas_apostas"] else [])
                db.execute("UPDATE apostas SET avisada=? WHERE id=?", (r["status"], r["id"]))
                db.commit()
    return ao_vivo


def dono(db, tg):
    """Quem criou o grupo: so essa pessoa responde os resultados que a ESPN nao mostra."""
    if not ler(db, "dono"):
        gravar(db, "dono", next((a["user"]["id"] for a in tg("getChatAdministrators", chat_id=ler(db, "chat")) if a["status"] == "creator"), 0))
    return int(ler(db, "dono"))


def perguntar(db, tg, r, texto):
    bs = [[{"text": t, "callback_data": f"{s}:{r['id']}"} for t, s in (("✅ Green", "green"), ("❌ Red", "red"), ("🔄 Devolvida", "anulada"))]]
    try:
        tg("sendMessage", chat_id=dono(db, tg), text=texto, parse_mode="HTML", reply_markup={"inline_keyboard": bs})
    except RuntimeError as e:  # conversa com o bot fechada: pergunta na aba Resultados
        log.warning("%s", e)
        enviar(db, tg, "resultados", texto, bs)


MESMA = "(jogo,inicio,pernas)=(SELECT jogo,inicio,pernas FROM apostas WHERE id=?)"  # a mesma aposta, em qualquer casa
_quase = {}  # aposta -> (green/red por gol, quando foi visto): so vale se continuar igual 2 minutos depois, porque o VAR pode anular
VAR = 110  # segundos


def apurar_juntas(apostas):
    """{id: resultado}. Consulta varios jogos ao mesmo tempo: um de cada vez atrasava o green. O que falhar tenta de novo na proxima volta."""
    def uma(a):
        try:
            return resultados.apurar(a)
        except Exception as e:
            log.warning("resultado falhou %s: %r", a["id"], e)
            return "aguardar"
    with ThreadPoolExecutor(6) as juntas:
        return dict(zip([a["id"] for a in apostas], juntas.map(uma, apostas)))


def conferir(db, tg, tudo=True):
    """Entradas avisadas: desde o comeco do jogo, para o green ou red sair na hora em que se decide. As outras sao so estatistica.
    Com tudo=False a estatistica e as ja perguntadas ficam para depois. Devolve quantos cartoes estao com o jogo rolando.
    A que ja foi perguntada ao dono continua sendo tentada por 3 dias: a fonte as vezes mostra o resultado mais tarde."""
    antes = lambda **t: (agora() - timedelta(**t)).strftime("%Y-%m-%dT%H:%M:%SZ")
    rs = db.execute(f"""SELECT *, id IN (SELECT aposta FROM salvas) salva, {app.ENTRADA} enviada FROM apostas WHERE status='pendente' AND (perguntada=0 OR inicio>?)
                            AND inicio<CASE WHEN {app.ENTRADA} OR id IN (SELECT aposta FROM salvas) THEN ? ELSE ? END""",
                        (antes(days=3) if tudo else "9", antes(minutes=1), antes(hours=2, minutes=30) if tudo else "")).fetchall()
    saiu = apurar_juntas([dict(r, pernas=json.loads(r["pernas"])) for r in rs])
    for r in rs:
        a, res = dict(r, pernas=json.loads(r["pernas"])), saiu[r["id"]]
        espera = agora() - quando(r["inicio"])
        cedo = getattr(res, "certo", False)
        if cedo and res.gol:
            visto = _quase.get(r["id"])
            if not visto or visto[0] != res:
                visto = _quase[r["id"]] = (res, time.time())
            if time.time() - visto[1] < VAR:
                continue
        _quase.pop(r["id"], None)
        if res in EMOJI:
            db.execute("UPDATE apostas SET antecipada=?, perguntada=0 WHERE id=?", (int(cedo), r["id"]))
            fechar(db, r["id"], str(res))
        elif r["perguntada"]:
            continue  # ja perguntou: so espera a resposta ou a fonte
        elif espera > timedelta(hours=12) or (res is None and espera > timedelta(hours=4)):
            if r["rec"] == "promo" or not (r["enviada"] or r["salva"]):  # ninguem viu: e so estatistica
                fechar(db, r["id"], "sem_resultado")
                continue
            pernas = "\n".join(f"▪️ {html.escape(x['mercado'])}: <b>{html.escape(x['escolha'])}</b>" for x in a["pernas"])
            if not db.execute(f"SELECT 1 FROM apostas WHERE perguntada=1 AND status='pendente' AND {MESMA}", (r["id"],)).fetchone():  # uma pergunta vale para todas as casas
                perguntar(db, tg, r, f"❓ <b>Qual foi o resultado?</b>\n{html.escape(r['jogo'])}\n{pernas}\n"
                                     f"odd {br(r['odd'])} · {html.escape(r['casas'])}")
            db.execute("UPDATE apostas SET perguntada=1 WHERE id=?", (r["id"],))
            db.commit()
    revisar(db)
    return acompanhar(db, tg)


def revisar(db):
    """Confere de novo no fim do jogo o que saiu antes, e tudo 3 horas depois: a estatistica as vezes e corrigida.
    O que a pessoa respondeu nao muda."""
    for r in db.execute(f"SELECT * FROM apostas WHERE {app.ENTRADA} AND status IN ('green','red','anulada') AND perguntada=0 "
                        "AND revista IS NULL AND (antecipada=1 OR fechada<?)", ((agora() - timedelta(hours=3)).isoformat(),)).fetchall():
        try:
            res = resultados.apurar(dict(r, pernas=json.loads(r["pernas"])))
        except Exception as e:
            log.warning("revisao falhou %s: %r", r["id"], e)
            continue
        if (res == "aguardar" or getattr(res, "certo", False)) and quando(r["inicio"]) > agora() - timedelta(hours=12):
            continue  # o jogo ainda nao acabou
        if res in EMOJI and res != r["status"]:
            log.info("resultado corrigido %s: %s -> %s", r["id"], r["status"], res)
            db.execute("UPDATE apostas SET status=? WHERE id=?", (res, r["id"]))
        db.execute("UPDATE apostas SET antecipada=0, revista=? WHERE id=?", (None if r["antecipada"] else 1, r["id"]))
        db.commit()


def lucro(r):
    return {"green": r["stake"] * (r["odd"] - 1), "red": -r["stake"]}.get(r["status"], 0)


def numeros(rs):
    """(greens, reds, anuladas, lucro, roi em %, acerto em %)"""
    c = Counter(r["status"] for r in rs)
    d = [r for r in rs if r["status"] in ("green", "red")]
    total, apostado = sum(map(lucro, d)), sum(r["stake"] for r in d)
    return c["green"], c["red"], c["anulada"], total, 100 * total / apostado if d else 0, 100 * c["green"] / len(d) if d else 0


def linha_total(rs):
    g, r, a, total, roi, acerto = numeros(rs)
    return (f"✅ {g} green{'s' * (g != 1)} · ❌ {r} red{'s' * (r != 1)}" + (f" · 🔄 {a} devolvida{'s' * (a != 1)}" if a else "") +
            f"\n💰 Lucro: <b>{reais(total)}</b>\n🎯 Acerto: <b>{br(acerto, 1)}%</b>\n📈 ROI: <b>{'+' if roi >= 0 else ''}{br(roi, 1)}%</b>")


def no_maximo(r):
    """A aposta com o maior valor permitido (R$ 50 ou o limite da odd). So a 'meia' guarda metade; a Golden Boost, so nos primeiros alertas."""
    meia = r["rec"] == "meia" and (not golden(r) or r["stake"] < CFG["stake"])
    return dict(r, stake=r["stake"] * 2) if meia else dict(r)


def do_grupo(db, ini, fim):
    """Tudo o que saiu no grupo, pelo dia do jogo: o jogo que vira a noite e o resultado que atrasa contam no dia certo."""
    utc = lambda d: d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return [no_maximo(r) for r in db.execute(f"SELECT * FROM apostas WHERE {app.ENTRADA} AND inicio>=? AND inicio<? ORDER BY inicio, id", (utc(ini), utc(fim)))]


def confiabilidade(rs):
    """Diz se o resultado ja e estatistica ou ainda pode ser sorte."""
    d = [r for r in rs if r["status"] in ("green", "red")]
    if len(d) < 30:
        return f"<i>Só {len(d)} entradas até agora: ainda pode ser sorte ou azar</i>"
    rets = [lucro(r) / r["stake"] for r in d]
    media = sum(rets) / len(rets)
    erro = 1.96 * (sum((x - media) ** 2 for x in rets) / (len(rets) - 1) / len(rets)) ** .5
    return (f"Pra empatar precisa de {br(100 * sum(1 / r['odd'] for r in d) / len(d), 1)}% de acerto; "
            f"o bot previa {br(100 * sum(r['chance'] for r in d) / len(d), 1)}%\nMargem de erro do ROI: ±{br(100 * erro, 1)} pontos")


def meia_noite(dias=0):
    return datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=dias)


MESES = ("Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro")
DIAS = ("segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo")
SEMANA = ("SEG", "TER", "QUA", "QUI", "SEX", "SÁB", "DOM")


def tabela(db, tipo, dia):
    """(dados da imagem, texto) do lucro ate 'dia', entrando em todas as super odds do grupo. Como no grupo de referencia:
    'dia', 'semana' e 'mes' sao imagens; 'lista' e a mensagem que vem depois da imagem do dia, com cada odd."""
    fim, mes = dia + timedelta(days=1), dia.replace(day=1)
    rs = do_grupo(db, datetime(2020, 1, 1), fim)
    por_dia = {}
    for r in rs:
        por_dia.setdefault(quando(r["inicio"]).astimezone().date(), []).append(r)
    desde = lambda d: [r for k, x in por_dia.items() if k >= d.date() for r in x]
    ini = {"semana": dia - timedelta(days=dia.weekday()), "mes": mes}.get(tipo, dia)
    foco, no_mes, nome_mes = desde(ini), desde(mes), MESES[dia.month - 1]
    n, m, todos = numeros(foco), numeros(no_mes), numeros(rs)
    periodo = {"semana": f"{ini:%d/%m} a {dia:%d/%m}", "mes": f"{nome_mes} de {dia.year}"}.get(tipo, f"{dia:%d/%m} · {DIAS[dia.weekday()]}")
    pend = sum(r["status"] == "pendente" for r in rs)
    fecho = [f"🗓 Mês: {reais(m[3])}", f"🏆 <b>TOTAL ACUMULADO: {reais(todos[3])}</b>"] + [f"⏳ {pend} ainda sem resultado"] * bool(pend)
    if tipo == "lista":
        return None, "\n".join([f"📊 <b>PLACAR DO DIA</b> (simulação)\n{periodo}", ""] + lista_do_dia(foco) + [""] + fecho + por_casa(foco) + ["", confiabilidade(rs)])

    linhas, d, comeco = [], dia, max((ini if tipo == "semana" else mes).date(), min(por_dia, default=dia.date()))
    while d.date() >= comeco:
        x = por_dia.get(d.date(), [])
        fechou = any(r["status"] in EMOJI for r in x)
        linhas.append([f"{SEMANA[d.weekday()]} {d:%d/%m}" if tipo == "semana" else f"DIA {d.day}", round(sum(map(lucro, x)), 2) if fechou else None])
        d -= timedelta(days=1)
    q = m if tipo == "dia" else n  # o acerto acompanha o periodo da imagem; na do dia, o do mes
    c = {"nome": CFG["nome"], "titulo": {"dia": f"LUCRO DO DIA {dia:%d/%m}", "semana": "LUCRO DA SEMANA", "mes": f"LUCRO DE {nome_mes.upper()}"}[tipo],
         "sub": periodo.upper() if tipo == "semana" else "", "valor": round(n[3], 2),
         "titulo2": "TOTAL ACUMULADO" if tipo == "mes" else f"LUCRO DE {nome_mes.upper()}", "valor2": round((todos if tipo == "mes" else m)[3], 2),
         "titulo_acerto": "ACERTO NA SEMANA" if tipo == "semana" else "ACERTO NO MÊS", "acerto": f"{q[5]:.0f}%" if q[0] + q[1] else "—", "greens": q[0], "reds": q[1],
         "faixa": "SEMANA DIA A DIA" if tipo == "semana" else f"{nome_mes.upper()} DIA A DIA", "linhas": linhas, "destaque": tipo == "dia",
         "rodape": "TODAS AS SUPER ODDS DO GRUPO", "regra": f"simulação · R$ {br(CFG['stake'], 0)} em cada, ou o limite da odd"}
    t = [f"📝 <b>LUCRO {({'dia': 'DO DIA', 'semana': 'DA SEMANA', 'mes': 'DO MÊS'})[tipo]}</b> · {periodo} (simulação)"]
    if tipo != "dia":
        t += ["", linha_total(foco), ""] + (fecho if tipo == "semana" else fecho[1:])
    if not CFG["cartao"]:  # sem imagem, o dia a dia vai escrito
        t += [""] + [f"{a}: {'—' if v is None else reais(v)}" for a, v in linhas]
    return c, "\n".join(t)


def lista_do_dia(rs):
    fechadas = sorted((r for r in rs if r["status"] in EMOJI), key=lambda r: r["criada"])
    if not fechadas:
        return ["Nenhuma entrada fechada."]
    linhas = [f"{EMOJI[r['status']]} {quando(r['criada']).astimezone():%H:%M} · odd {br(r['odd'])} · R$ {br(r['stake'])} → <b>{reais(lucro(r))}</b>" for r in fechadas[:60]]
    return linhas + [f"… e mais {len(fechadas) - 60}"] * (len(fechadas) > 60) + ["", linha_total(rs)]


def por_casa(rs):
    casas = {}
    for r in rs:
        if r["status"] in ("green", "red"):
            casas.setdefault(r["casas"].split(", ")[0], Counter())[r["status"]] += 1
    linhas = [f"{casa}: " + " · ".join(f"{EMOJI[s]} {x[s]} {s}{'s' * (x[s] > 1)}" for s in ("green", "red") if x[s])
              for casa, x in sorted(casas.items(), key=lambda y: -sum(y[1].values()))]
    return ["", "🏠 <b>POR CASA</b>"] + linhas if linhas else []


def foto_tabela(c):
    if c and CFG["cartao"]:
        import cartao
        return cartao.tabela(c, reais)


def mandar_tabela(db, tg, onde, *tipos):
    """A situacao de agora, a pedido."""
    for tipo in tipos:
        c, texto = tabela(db, tipo, meia_noite())
        enviar(db, tg, onde, texto, foto=foto_tabela(c))


def publicar_tabela(db, tg, tipo, dia):
    """Cada tabela oficial sai uma vez; se um resultado chegar depois, ela e corrigida no lugar."""
    k = f"tabela:{tipo}:{dia:%Y-%m-%d}"
    antes, (c, texto) = json.loads(ler(db, k) or "null"), tabela(db, tipo, dia)
    visto = json.dumps([c, texto], ensure_ascii=False)
    if antes and antes["visto"] == visto:
        return
    if antes:
        editar(db, tg, antes, texto, [], foto_tabela(c), escrita=not c)
    msg = antes["msg"] if antes else enviar(db, tg, "tabela", texto, foto=foto_tabela(c))["message_id"]
    gravar(db, k, json.dumps({"msg": msg, "visto": visto}))


def publicar_do_dia(db, tg):
    """Toda manha, o dia anterior; na segunda, a semana que acabou; no dia 1, o mes que acabou."""
    ontem, hoje = meia_noite(1), meia_noite()
    for tipo in ["dia", "lista"] + ["semana"] * (hoje.weekday() == 0) + ["mes"] * (hoje.day == 1):
        publicar_tabela(db, tg, tipo, ontem)


def corrigir_tabelas(db, tg):
    for (k,) in db.execute("SELECT k FROM estado WHERE k LIKE 'tabela:%'").fetchall():
        _, tipo, dia = k.split(":")
        if (dia := datetime.fromisoformat(dia)) >= meia_noite(10):
            publicar_tabela(db, tg, tipo, dia)



# ---------- comandos e botoes ----------

MENU = [[{"text": "📊 Minhas apostas", "callback_data": "menu:minhas"}, {"text": "📝 Lucro do dia", "callback_data": "menu:hoje"}],
        [{"text": "📅 Lucro da semana", "callback_data": "menu:semana"}, {"text": "🏆 Lucro do mês", "callback_data": "menu:mes"}],
        [{"text": "⏳ Em aberto", "callback_data": "menu:abertas"}, {"text": "💡 Casas que usamos", "callback_data": "menu:casas"}]]


def link_app(db):
    """Abre a conversa com o bot, onde fica o botao do mini app (o Telegram nao deixa abrir direto do grupo)."""
    return f"https://t.me/{ler(db, 'bot')}?start=minhas" if app.url and ler(db, "bot") else None


def botao_app():
    return [[{"text": "📊 Abrir Minhas apostas", "web_app": {"url": app.url}}]]


def mandar_app(db, tg, quem):
    if not app.url:
        return tg("sendMessage", chat_id=quem, text="O app está ligando. Tente de novo em um minuto.")
    velha = ler(db, f"app_{quem}")
    m = tg("sendMessage", chat_id=quem, text="📊 Toque no botão para ver suas apostas.\nEle também fica no menu ao lado de onde você digita.",
           reply_markup={"inline_keyboard": botao_app()})
    gravar(db, f"app_{quem}", m["message_id"])
    if velha:
        try:
            tg("deleteMessage", chat_id=quem, message_id=int(velha))
        except RuntimeError:  # ja apagada ou antiga demais
            pass


def endereco_novo(db, tg):
    """O endereco gratis muda quando o tunel reinicia: atualiza o menu e o ultimo botao de cada pessoa."""
    tg("setChatMenuButton", menu_button={"type": "web_app", "text": "Minhas apostas", "web_app": {"url": app.url}})
    for r in db.execute("SELECT k, v FROM estado WHERE k LIKE 'app\\_%' ESCAPE '\\'").fetchall():
        try:
            tg("editMessageReplyMarkup", chat_id=int(r["k"][4:]), message_id=int(r["v"]), reply_markup={"inline_keyboard": botao_app()})
        except RuntimeError as e:
            log.warning("%s", e)


def lista(titulo, rs, vazio):
    linhas = [titulo, ""]
    for r in rs[:15]:
        hora = quando(r["inicio"]).astimezone().strftime("%d/%m %H:%M")
        escolha = r["escolha"] if "escolha" in r.keys() else " + ".join(x["escolha"] for x in json.loads(r["pernas"]))
        linhas.append(f"{EMOJI.get(r['status'], '⏳')} <b>{html.escape(r['jogo'].replace(' vs. ', ' x '))}</b> · {hora}\n"
                      f"      {html.escape(escolha)} · {html.escape(r['casas'])} · odd {br(r['odd'])} · R$ {br(r['stake'])}")
    if len(rs) > 15:
        linhas.append(f"… e mais {len(rs) - 15}")
    return "\n".join(linhas) if rs else f"{titulo}\n\n{vazio}"


def texto_menu(db, item, quem):
    if item == "minhas":
        rs = app.minhas(db, quem, CFG["stake"])
        t = lista("📊 <b>MINHAS APOSTAS</b>", rs, "Você ainda não salvou nenhuma. Toque em 💾 Salvar aposta num alerta.")
        return t + ("\n\n" + linha_total(rs) if rs else "")
    if item == "abertas":
        return lista("⏳ <b>ENTRADAS EM ABERTO</b>", db.execute(
            f"SELECT * FROM apostas WHERE {app.ENTRADA} AND status='pendente' ORDER BY inicio").fetchall(), "Nenhuma no momento.")
    return texto_casas()


def texto_casas():
    return ("💡 <b>CASAS QUE O BOT ACOMPANHA</b>\n\n" + "\n".join(f"▪️ {c}: {valor.site(c)}" for c in CFG["casas"]) +
            "\n\n⚠️ Nenhuma tem domínio .bet.br (autorização brasileira).")


def mandar_menu(db, tg):
    m = enviar(db, tg, "menu", f"📊 <b>MENU · {html.escape(CFG['nome'])}</b>\n\nToque no que quer ver:", MENU)
    try:
        tg("pinChatMessage", chat_id=ler(db, "chat"), message_id=m["message_id"], disable_notification=True)
    except Exception as e:  # sem permissao de fixar, o menu fica no topico do mesmo jeito
        log.warning("nao fixei o menu: %s", e)


def arrumar_topicos(db, tg):
    """Cria as abas que faltam e atualiza o nome e o icone das outras quando mudam no codigo.
    As pessoas so escrevem na aba geral; as do bot ficam fechadas (o bot escreve nelas porque e administrador)."""
    def uma_vez(k, metodo, **d):
        if not ler(db, k):
            try:
                tg(metodo, chat_id=ler(db, "chat"), **d)
            except RuntimeError as e:  # ja estava assim
                log.warning("%s", e)
            gravar(db, k, 1)
    uma_vez("geral_visivel", "unhideGeneralForumTopic")
    uma_vez("geral_aberta", "reopenGeneralForumTopic")
    icones = {s["emoji"]: s["custom_emoji_id"] for s in tg("getForumTopicIconStickers")}
    for k, (emoji, nome) in TOPICOS.items():
        visual = {"name": nome, **({"icon_custom_emoji_id": icones[emoji]} if emoji in icones else {})}
        if not ler(db, "topico_" + k):
            gravar(db, "topico_" + k, tg("createForumTopic", chat_id=ler(db, "chat"), **visual)["message_thread_id"])
        elif ler(db, "nome_" + k) != emoji + nome:
            tg("editForumTopic", chat_id=ler(db, "chat"), message_thread_id=int(ler(db, "topico_" + k)), **visual)
        gravar(db, "nome_" + k, emoji + nome)
        uma_vez("fechada_" + k, "closeForumTopic", message_thread_id=int(ler(db, "topico_" + k)))


def ativar(db, tg, m):
    gravar(db, "chat", m["chat"]["id"])
    db.execute("DELETE FROM estado WHERE k LIKE 'topico_%' OR k LIKE 'fechada_%' OR k LIKE 'geral_%'")
    aviso = ""
    if m["chat"].get("is_forum"):
        try:
            arrumar_topicos(db, tg)
        except RuntimeError as e:
            db.execute("DELETE FROM estado WHERE k LIKE 'topico_%'")
            aviso = f"\n\n⚠️ Não consegui criar os tópicos ({html.escape(str(e))}). Me dê permissão de gerenciar tópicos e mande /ativar de novo."
    db.commit()
    enviar(db, tg, "valor", "✅ <b>Bot ativado.</b> As entradas chegam aqui em alguns minutos.\n\n"
                            "/menu mostra suas apostas, o placar e as casas." + aviso)
    mandar_menu(db, tg)


def liberar_contato(db, tg, m, membro):
    """O dono manda o contato de alguem na conversa com o bot: libera a banca por 30 dias."""
    c, nome = m["contact"], " ".join(x for x in (m["contact"].get("first_name"), m["contact"].get("last_name")) if x)[:60] or "Cliente"
    if not c.get("user_id"):
        t = "Esse contato não veio com a conta do Telegram. Crie um convite no app: Perfil, Clientes da banca."
    elif str(c["user_id"]) == ler(db, "dono"):
        t = "Esse contato é o seu. Você já tem acesso."
    else:
        app.liberar(db, c["user_id"], nome, 30)
        t = f"✅ {nome} tem acesso à banca. Foram somados 30 dias.\nPara mudar o prazo ou tirar: no app, Perfil, Clientes da banca."
        if not membro(c["user_id"]):
            t += "\n\n⚠️ Essa pessoa ainda não está no grupo VIP. O app só abre para quem está nele."
    tg("sendMessage", chat_id=m["chat"]["id"], text=t)


def atender(db, tg, u, membro=lambda quem: False):
    chat = ler(db, "chat")
    if "callback_query" in u:
        c = u["callback_query"]
        msg = c.get("message") or {}
        acao, _, id_ = c["data"].partition(":")
        onde = str(msg.get("chat", {}).get("id"))
        if onde != chat and not (acao in EMOJI and onde == str(c["from"]["id"]) == ler(db, "dono")):
            return
        quem, resp, abrir = c["from"]["id"], "", {}
        if acao in EMOJI and id_.isdigit():
            irmas = db.execute(f"SELECT id FROM apostas WHERE perguntada=1 AND status='pendente' AND {MESMA}", (int(id_),)).fetchall()
            for i in {int(id_), *(x["id"] for x in irmas)}:
                db.execute("UPDATE apostas SET perguntada=1 WHERE id=?", (i,))  # a resposta do dono nao e revista
                fechar(db, i, acao)
            tg("editMessageText", chat_id=onde, message_id=msg["message_id"], text=f"{msg.get('text', '')}\n\n{EMOJI[acao]} {NOME[acao]}")
        elif acao == "salvar" and id_.isdigit():
            novo = db.execute("INSERT OR IGNORE INTO salvas(usuario,aposta,criada) VALUES(?,?,?)", (quem, int(id_), agora().isoformat())).rowcount
            db.commit()
            resp = "💾 Aposta salva. Ajuste o valor em Minhas apostas" if novo else "Essa já estava salva"
        elif (acao == "minhas" or c["data"] == "menu:minhas") and link_app(db):
            abrir = {"url": link_app(db)}  # o clique num botao so pode abrir a conversa; o app abre de la
        elif acao == "minhas":  # app fora do ar: mostra pelo menos o resumo
            rs = app.minhas(db, quem, CFG["stake"])
            n = numeros(rs)
            resp = (f"📊 Suas apostas salvas: {len(rs)}\n✅ {n[0]} · ❌ {n[1]} · ⏳ {sum(r['status'] == 'pendente' for r in rs)}\n"
                    f"Lucro: {reais(n[3])}\nAcerto: {br(n[5], 1)}% · ROI {br(n[4], 1)}%") if rs else "Você ainda não salvou nenhuma aposta."
        elif c["data"] in ("menu:hoje", "menu:semana", "menu:mes"):
            mandar_tabela(db, tg, "menu", *(("dia", "lista") if id_ == "hoje" else (id_,)))
        elif acao == "menu":
            enviar(db, tg, "menu", texto_menu(db, id_, quem))
        try:
            tg("answerCallbackQuery", callback_query_id=c["id"], text=resp, show_alert=acao == "minhas" and not abrir, **abrir)
        except RuntimeError as e:  # clique antigo demais: o Telegram recusa a resposta
            log.warning("%s", e)
        return
    m = u.get("message") or {}
    partes = (m.get("text") or "").split()
    cmd = partes[0].split("@")[0] if partes else ""
    if cmd == "/ativar" and len(partes) == 2 and partes[1] == ler(db, "codigo"):
        ativar(db, tg, m)
    elif m.get("contact") and m["chat"].get("type") == "private" and str(m["from"]["id"]) == ler(db, "dono"):
        liberar_contato(db, tg, m, membro)
    elif m.get("chat", {}).get("type") == "private" and cmd:
        if membro(m["from"]["id"]):
            mandar_app(db, tg, m["chat"]["id"])
    elif cmd in ("/menu", "/start") and str(m["chat"]["id"]) == chat:
        mandar_menu(db, tg)
    elif cmd == "/placar" and str(m["chat"]["id"]) == chat:
        mandar_tabela(db, tg, "tabela", "dia", "lista")


def ao_vivo(tg):
    """Resultados, separados dos avisos: o cartao acompanha o jogo mesmo quando a leitura das casas demora."""
    db = abrir_banco(PASTA / "bot.db")
    db.execute("PRAGMA busy_timeout=120000")  # a outra thread segura o banco enquanto manda um aviso
    while not ler(db, "chat"):
        time.sleep(5)
    estatistica = 0
    while True:
        comeco, jogos = time.time(), 0
        try:
            tudo = comeco >= estatistica
            if tudo:
                estatistica = comeco + 600
            jogos = conferir(db, tg, tudo)
        except Exception as e:
            db.rollback()
            log.warning("erro nos resultados: %r", e)
        # com muitos jogos juntos vai mais devagar: o Telegram limita a 20 mensagens por minuto em grupo
        time.sleep(max(5, max(15, 5 * jogos) - (time.time() - comeco)))


def trabalhar(tg):
    """Avisos, atualizacoes e placar. Fica separado para os botoes responderem na hora."""
    db = abrir_banco(PASTA / "bot.db")
    fila, vivo, proxima = queue.SimpleQueue(), {}, 0
    while not ler(db, "chat"):
        time.sleep(5)
    for c in CFG["casas"]:
        threading.Thread(target=vigiar, args=(c, fila), daemon=True).start()
    while True:
        try:
            chegou = [fila.get()]
            while not fila.empty():
                chegou.append(fila.get())
            for casa, odds, falhou in chegou:
                vivo[casa] = (time.time(), odds, falhou)
            grupos = juntar(vivo, antigas(db))
            processar(db, tg, grupos)
            atualizar(db, tg, grupos, vivo)
            if time.time() >= proxima:
                proxima = time.time() + 60
                corrigir_tabelas(db, tg)
            hoje = f"{datetime.now():%Y-%m-%d}"
            if datetime.now().hour >= CFG["hora_placar"] and ler(db, "placar") != hoje:
                publicar_do_dia(db, tg)
                gravar(db, "placar", hoje)
        except Exception as e:
            db.rollback()
            log.warning("erro no trabalho: %r", e)
            time.sleep(15)


def principal():
    trava = socket.socket()  # impede duas copias rodando ao mesmo tempo
    try:
        trava.bind(("127.0.0.1", 47653))
    except OSError:
        return log.error("o bot ja esta rodando")
    tg = Telegram((PASTA / "token.txt").read_text(encoding="utf-8").strip())
    db = abrir_banco(PASTA / "bot.db")
    if not ler(db, "codigo"):
        gravar(db, "codigo", secrets.token_hex(3))
    log.info("bot no ar; codigo de ativacao: %s", ler(db, "codigo"))
    while not ler(db, "bot"):
        try:
            gravar(db, "bot", tg("getMe")["username"])
        except Exception as e:  # sem internet ao ligar: espera
            log.warning("sem Telegram: %r", e)
            time.sleep(15)

    def chat_atual():
        with closing(abrir_banco(PASTA / "bot.db")) as outro:  # chamado pelas threads do app
            return ler(outro, "chat")
    membro, endereco = app.Membros(tg, chat_atual), queue.SimpleQueue()
    if ler(db, "direto_nome"):
        DIRETO.update(bot=ler(db, "bot"), nome=ler(db, "direto_nome"), url=ler(db, "direto_url"))
    app.iniciar(lambda: abrir_banco(PASTA / "bot.db"), tg.token, CFG, membro, endereco.put)
    try:
        if ler(db, "topico_valor"):
            arrumar_topicos(db, tg)
    except Exception as e:
        log.warning("nao arrumei as abas: %s", e)
    threading.Thread(target=trabalhar, args=(tg,), daemon=True).start()
    threading.Thread(target=ao_vivo, args=(tg,), daemon=True).start()
    while True:
        try:
            pos = int(ler(db, "pos") or 0)
            for u in tg("getUpdates", offset=pos, timeout=20, allowed_updates=["message", "callback_query"]):
                gravar(db, "pos", u["update_id"] + 1)
                atender(db, tg, u, membro)
            if not endereco.empty():
                endereco.get()
                endereco_novo(db, tg)
        except Exception as e:
            db.rollback()
            log.warning("erro nos botoes: %r", e)
            time.sleep(5)


def teste():
    cont = Counter()
    with ThreadPoolExecutor(len(CFG["casas"])) as ex:
        vivo = {c: (time.time(), *r) for c, r in zip(CFG["casas"], ex.map(ler_casa, CFG["casas"]))}
    for g in juntar(vivo).values():
        p = g[0]
        cont[(p["casa"], p["rec"], p["referencia"])] += 1
        if vale_avisar(p):
            print(f"{texto_alerta(g, historico_de(p))}\n{botoes(g, 0)[0][0]['url']}\n{'-' * 50}")
    print("resumo (melhor casa, recomendacao, referencia):")
    for k, v in sorted(cont.items()):
        print("  ", *k, v)


if __name__ == "__main__":
    if sys.stdout:
        sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                        handlers=[RotatingFileHandler(PASTA / "bot.log", maxBytes=500_000, backupCount=2, encoding="utf-8")]
                        + ([logging.StreamHandler()] if sys.stderr else []))
    teste() if "--teste" in sys.argv else principal()
