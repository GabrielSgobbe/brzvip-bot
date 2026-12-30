"""Mini app "Minhas apostas": tela, dados e o endereco https gratuito (tunel da Cloudflare).

O servidor so escuta neste computador; o tunel publica apenas ele. Cada pedido precisa vir assinado
pelo Telegram e de alguem que esta no grupo, e cada pessoa so ve as proprias apostas.
"""
import base64
import functools
import hashlib
import hmac
import io
import json
import logging
import os
import re
import secrets
import signal
import sqlite3
import subprocess
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, TimeoutError as Demorou
from contextlib import closing
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl

import resultados
import valor

PASTA = Path(__file__).resolve().parent
PORTA = 47654
STATUS = ("pendente", "green", "red", "anulada")
log = logging.getLogger("bot")
WIN = os.name == "nt"
OCULTO = {"creationflags": subprocess.CREATE_NO_WINDOW} if WIN else {}
url = None  # endereco publico do momento; None enquanto o tunel nao estiver no ar


# ---------- dados ----------

def preparar(db):
    tem = {r[1] for r in db.execute("PRAGMA table_info(salvas)")}
    for c in ("stake REAL", "odd REAL", "status TEXT", "criada TEXT", "casa TEXT"):
        if c.split()[0] not in tem:
            db.execute(f"ALTER TABLE salvas ADD COLUMN {c}")
    db.execute("""CREATE TABLE IF NOT EXISTS manuais(id INTEGER PRIMARY KEY, usuario INT, criada TEXT, inicio TEXT,
                  jogo TEXT, escolha TEXT, casas TEXT, odd REAL, stake REAL, status TEXT)""")
    # base = saldo informado menos o efeito das apostas que ja estavam marcadas naquela hora
    db.execute("CREATE TABLE IF NOT EXISTS bancas(usuario INT, casa TEXT, base REAL, PRIMARY KEY(usuario, casa))")
    if "lido" not in {r[1] for r in db.execute("PRAGMA table_info(bancas)")}:
        db.execute("ALTER TABLE bancas ADD COLUMN lido TEXT")  # hora em que a extensao leu o saldo; vazio = digitado
    # quem o dono liberou para a banca; convite = resumo do link ainda nao usado; ate vazio = sem prazo
    db.execute("""CREATE TABLE IF NOT EXISTS clientes(id INTEGER PRIMARY KEY, nome TEXT, usuario INT UNIQUE, convite TEXT UNIQUE,
                  dias INT, ate TEXT)""")
    db.execute("CREATE TABLE IF NOT EXISTS extensoes(usuario INTEGER PRIMARY KEY, chave TEXT UNIQUE)")
    # o que a extensao do dono leu nas casas; jogos = lista em JSON
    db.execute("""CREATE TABLE IF NOT EXISTS lidas(usuario INT, chave TEXT, casa TEXT, criada TEXT, situacao TEXT, odd REAL, valor REAL,
                  voltou REAL, jogos TEXT, PRIMARY KEY(usuario, chave))""")
    db.execute("CREATE TABLE IF NOT EXISTS leituras(usuario INTEGER PRIMARY KEY, lido TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS extensoes_apostas(usuario INTEGER PRIMARY KEY, chave TEXT UNIQUE)")  # a das apostas (planilha/), so do dono
    db.execute("CREATE TABLE IF NOT EXISTS maximos(usuario INTEGER PRIMARY KEY, valor REAL)")
    db.commit()


def casa_de(u):
    """(casa, codigo do bilhete pronto) de um botao de apostar, novo ou antigo."""
    if m := re.search(r"[?&]startapp=a\d+-(\w+)$", u) or re.search(r"/apostar/\d+/(\w+)(?:\?c=(\w+))?$", u):
        return m[1], m[2] if m.re.groups > 1 else None
    m = re.match(r"https://jogada7\.fun/c/(\w+)$", u)
    return next((c for c in (*valor.CASAS, "Jogada7") if u.startswith(valor.site(c) + "/")), None), m and m[1]


def links(r):
    """Os mesmos caminhos do APOSTAR AGORA do grupo; some quando a odd encerra ou o jogo comeca.
    Com 'casa', o app monta o bilhete na hora; com 'url', abre direto."""
    if r["encerrada"] or datetime.fromisoformat(r["inicio"].replace("Z", "+00:00")) <= datetime.now(timezone.utc):
        return []
    if r["botoes"]:
        bs = [(b["text"].replace("🎯 ", ""), b["url"], casa_de(b["url"])[0]) for linha in json.loads(r["botoes"]) for b in linha if b.get("url", "").startswith("https://")]
        bs = [b for b in bs if b[2] or "t.me/" not in b[1]]
    else:  # entrada de antes dos botoes novos
        bs = [(c, valor.link(c, r["chave"].split(":")[0]), c) for c in r["casas"].split(", ")]
    return [{"nome": "APOSTAR AGORA" if len(bs) == 1 else nome, **({"casa": casa} if casa in valor.CASAS else {"url": u})} for nome, u, casa in bs]


def aposta(r):
    return {"id": r["id"], "criada": r["criada"], "inicio": r["inicio"], "jogo": r["jogo"].replace(" vs. ", " x "),
            "escolha": " + ".join(f"{x['mercado']}: {x['escolha']}" for x in json.loads(r["pernas"])), "casas": r["casas"],
            "odd": r["odd"], "chance": r["chance"], "encerrada": bool(r["encerrada"]), "stake": r["stake"], "status": r["status"],
            "links": links(r)}


# O que conta como entrada nossa: so o que saiu mesmo no grupo.
# os alertas do primeiro dia sairam no grupo, mas sem guardar o numero da mensagem
ENTRADA = ("((rec IN ('cheia','meia','nao') AND msg IS NOT NULL) OR "
           "(rec IN ('cheia','meia') AND criada<'2026-12-28T17:40'))")


def minhas(db, quem, padrao):
    """Apostas salvas do grupo (com o valor, a odd e o resultado que a pessoa ajustou) e as lancadas a mao."""
    rs = []
    for r in db.execute("""SELECT a.*, s.stake s_stake, s.odd s_odd, s.status s_status, s.criada s_criada, s.casa s_casa
                           FROM salvas s JOIN apostas a ON a.id=s.aposta WHERE s.usuario=?""", (quem,)):
        opcoes = r["casas"].split(", ")
        casa = r["s_casa"] or (opcoes[0] if len(opcoes) == 1 else None)  # None: a pessoa ainda nao disse em qual apostou
        rs.append(dict(aposta(r), tipo="grupo", casa=casa, casas=casa or r["casas"], opcoes=opcoes,
                       stake=r["s_stake"] or r["stake"] or padrao, odd=r["s_odd"] or r["odd"],
                       status=r["s_status"] or r["status"], auto=not r["s_status"], criada=r["s_criada"] or r["criada"]))
    casas = (*TODAS, *extras(db, quem))
    for r in db.execute("SELECT * FROM manuais WHERE usuario=?", (quem,)).fetchall():
        rs.append(dict(r, tipo="manual", auto=False, casa=next((c for c in casas if c.lower() == r["casas"].strip().lower()), None)))
        del rs[-1]["usuario"]
    return sorted(rs, key=lambda r: r["inicio"], reverse=True)


TODAS = (*valor.CASAS, "Jogada7")


def extras(db, quem):
    """Casas que so essa pessoa usa: entram na banca, mas o bot nao le as odds delas."""
    return sorted(r[0] for r in db.execute("SELECT casa FROM bancas WHERE usuario=?", (quem,)) if r[0] not in TODAS)


def efeito(apostas, casa):
    """Quanto as apostas marcadas mexeram no saldo da casa. Em aberto, o valor ja saiu."""
    return sum(a["stake"] * (a["odd"] - 1) if a["status"] == "green" else 0 if a["status"] == "anulada" else -a["stake"]
               for a in apostas if a["casa"] == casa)


def banca(db, quem, apostas):
    """Saldo estimado: o que a pessoa informou mais o que ela marcou. O bot nao entra na conta de ninguem."""
    base = dict(db.execute("SELECT casa, base FROM bancas WHERE usuario=?", (quem,)).fetchall())
    maximo = db.execute("SELECT valor FROM maximos WHERE usuario=?", (quem,)).fetchone()
    lidos = {r[0]: r[1] for r in db.execute("SELECT casa, lido FROM bancas WHERE usuario=? AND lido IS NOT NULL", (quem,))}
    ligada = db.execute("SELECT 1 FROM extensoes WHERE usuario=?", (quem,)).fetchone()
    return {"maximo": maximo and maximo[0], "lidos": lidos, "extensao": bool(ligada), "saldos": {c: round(base[c] + efeito(apostas, c), 2) for c in (*TODAS, *extras(db, quem)) if c in base}}


def mudar_banca(db, quem, d, padrao):
    saldos = d.get("saldos")
    if not isinstance(saldos, dict) or any(c not in (*TODAS, *extras(db, quem)) for c in saldos):
        raise ValueError("Casa inválida")
    try:
        saldos = {c: None if v is None else numero(v, 0, 1e7) for c, v in saldos.items()}
        maximo = None if d.get("maximo") is None else numero(d["maximo"], 0.01, 1e6)
    except ValueError:
        raise ValueError("Confira os valores") from None
    apostas = minhas(db, quem, padrao)
    for c, v in saldos.items():
        if v is None:
            db.execute("DELETE FROM bancas WHERE usuario=? AND casa=?", (quem, c))
        else:
            db.execute("INSERT OR REPLACE INTO bancas(usuario,casa,base) VALUES(?,?,?)", (quem, c, v - efeito(apostas, c)))
    db.execute("INSERT OR REPLACE INTO maximos VALUES(?,?)", (quem, maximo))
    db.commit()


def resumo(chave):
    return hashlib.sha256(chave.encode()).hexdigest()


# ---------- quem pode usar a banca: e um servico separado do grupo, liberado pessoa por pessoa ----------

PRAZOS = (7, 30, 90, None)


def estado(db, k):
    r = db.execute("SELECT v FROM estado WHERE k=?", (k,)).fetchone()
    return r and r[0]


def e_dono(db, quem):
    return bool(quem) and str(estado(db, "dono")) == str(quem)


def tem_acesso(db, quem):
    r = db.execute("SELECT ate FROM clientes WHERE usuario=?", (quem,)).fetchone()
    return e_dono(db, quem) or bool(r and (r[0] is None or r[0] > datetime.now(timezone.utc).isoformat()))


def somar(ate, dias):
    """Novo fim do prazo: conta do que ainda restava. Sem prazo continua sem prazo."""
    agora = datetime.now(timezone.utc).isoformat()
    return dias and (datetime.fromisoformat(max(ate or agora, agora)) + timedelta(days=dias)).isoformat()


def liberar(db, quem, nome, dias):
    """Da acesso a pessoa. Se ela ja tinha, soma o prazo."""
    r = db.execute("SELECT ate FROM clientes WHERE usuario=?", (quem,)).fetchone()
    ate = None if r and r[0] is None else somar(r and r[0], dias)
    db.execute("""INSERT INTO clientes(nome,usuario,dias,ate) VALUES(?,?,?,?)
                  ON CONFLICT(usuario) DO UPDATE SET nome=excluded.nome, dias=excluded.dias, ate=excluded.ate""", (nome, quem, dias, ate))
    db.commit()


def usar_convite(db, quem, codigo):
    if e_dono(db, quem):
        raise ValueError("Esse convite é para o cliente. Mande o link para ele")
    c = resumo(codigo if isinstance(codigo, str) else "")
    r = db.execute("SELECT nome, dias FROM clientes WHERE convite=?", (c,)).fetchone()
    if not r or not db.execute("DELETE FROM clientes WHERE convite=?", (c,)).rowcount:
        raise ValueError("Esse convite já foi usado ou foi cancelado")
    liberar(db, quem, r[0], r[1])


def mudar_cliente(db, quem, d):
    """So o dono do grupo. Devolve o link quando cria um convite."""
    if not e_dono(db, quem):
        raise ValueError("Só o dono do grupo pode liberar acesso")
    acao, dias = d.get("acao"), d.get("dias")
    if acao in ("novo", "renovar") and (isinstance(dias, bool) or dias not in PRAZOS):
        raise ValueError("Prazo inválido")
    if acao == "novo":
        nome, bot, direto = texto(d.get("nome"), "nome"), estado(db, "bot"), estado(db, "direto_nome")
        if not bot or not direto:
            raise ValueError("O bot ainda não tem link direto")
        codigo = secrets.token_urlsafe(18)
        db.execute("INSERT INTO clientes(nome,convite,dias) VALUES(?,?,?)", (nome[:60], resumo(codigo), dias))
        db.commit()
        return f"https://t.me/{bot}/{direto}?startapp=c{codigo}"
    r = db.execute("SELECT usuario, ate FROM clientes WHERE id=?", (d.get("id"),)).fetchone()
    if not r:
        raise ValueError("Essa pessoa não está mais na lista")
    if acao == "renovar" and r[0]:
        db.execute("UPDATE clientes SET dias=?, ate=? WHERE id=?", (dias, somar(r[1], dias), d["id"]))
    elif acao == "tirar":  # a banca fica guardada, caso a pessoa volte; a extensao dela para na hora
        db.execute("DELETE FROM clientes WHERE id=?", (d["id"],))
        db.execute("DELETE FROM extensoes WHERE usuario=?", (r[0],))
    else:
        raise ValueError("Pedido inválido")
    db.commit()


def clientes(db):
    agora = datetime.now(timezone.utc).isoformat()
    return [{"id": r[0], "nome": r[1], "ate": r[3], "dias": r[4], "situacao": "convite" if not r[2] else "ativo" if r[3] is None or r[3] > agora else "vencido"}
            for r in db.execute("SELECT id, nome, usuario, ate, dias FROM clientes ORDER BY nome COLLATE NOCASE")]


# ---------- extensao do navegador: le o saldo na tela da propria pessoa ----------

def ligar_extensao(db, quem, apostas=False):
    """Codigo que a pessoa cola na extensao. So serve para mandar saldo e, na do dono, apostas. Um codigo novo cancela o anterior da mesma extensao."""
    if apostas and not e_dono(db, quem):
        raise ValueError("Só para o dono do grupo")
    if not url:
        raise ValueError("O app está abrindo. Tente de novo em um minuto")
    chave = secrets.token_urlsafe(32)
    db.execute(f"INSERT OR REPLACE INTO {'extensoes_apostas' if apostas else 'extensoes'} VALUES(?,?)", (quem, resumo(chave)))
    db.commit()
    return {"codigo": base64.urlsafe_b64encode(f"{url}|{chave}".encode()).decode().rstrip("=")}


def dono_da_extensao(db, chave):
    c = resumo(chave or "")
    r = db.execute("SELECT usuario FROM extensoes WHERE chave=? UNION SELECT usuario FROM extensoes_apostas WHERE chave=?", (c, c)).fetchone()
    return r and r[0]


def saldo_lido(db, quem, d, padrao):
    nome, minhas_casas = d.get("casa"), extras(db, quem)
    if not isinstance(nome, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,29}", nome):
        raise ValueError("Casa inválida")
    casa = next((c for c in (*TODAS, *minhas_casas) if c.lower() == nome.lower()), nome)
    if casa not in (*TODAS, *minhas_casas) and len(minhas_casas) >= 30:
        raise ValueError("Casas demais na banca")
    v = numero(d.get("saldo"), 0, 1e7)
    db.execute("INSERT OR REPLACE INTO bancas VALUES(?,?,?,?)",
               (quem, casa, v - efeito(minhas(db, quem, padrao), casa), datetime.now(timezone.utc).isoformat()))
    db.commit()


def do_grupo(db):
    """Odds que sairam no grupo nos ultimos 31 dias, para a extensao comparar. So o que o grupo ja viu, nada de ninguem.
    A Jogada7 usa codigos em texto (j7:...) no lugar dos numeros."""
    ini = (datetime.now(timezone.utc) - timedelta(days=31)).isoformat()
    saida = []
    for r in db.execute(f"SELECT chave, criada, jogo, casas, odd, pernas FROM apostas WHERE {ENTRADA} AND criada>=? ORDER BY criada", (ini,)):
        m = re.fullmatch(r"(\d+):([^@]+)(?:@.*)?", r["chave"])
        if m:
            saida.append({"evento": int(m[1]), "odds": [int(x) if x.isdigit() else x for x in m[2].split(",")], "criada": r["criada"], "jogo": r["jogo"].replace(" vs. ", " x "),
                          "casas": r["casas"].split(", "), "odd": r["odd"], "pernas": json.loads(r["pernas"])})
    return saida


def dados(db, quem, cfg):
    ini = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat()
    grupo = db.execute(f"""SELECT *, id IN (SELECT aposta FROM salvas WHERE usuario=?) salva FROM apostas
                          WHERE {ENTRADA} AND inicio>=? ORDER BY inicio LIMIT 1200""", (quem, ini))
    apostas = [{c: v for c, v in a.items() if c != "jogos"} for a in todas(db, quem, cfg["stake"])]
    ligada = db.execute("SELECT 1 FROM extensoes_apostas WHERE usuario=?", (quem,)).fetchone()
    acesso = tem_acesso(db, quem)  # sem acesso a banca, o app e so o do grupo
    return {"nome": cfg["nome"], "casas": [*cfg["casas"], *(extras(db, quem) if acesso else [])], "apostas": apostas,
            "banca": banca(db, quem, minhas(db, quem, cfg["stake"])) if acesso else None, "clientes": clientes(db) if e_dono(db, quem) else None, "apostasLigadas": bool(ligada),
            "grupo": [dict(aposta(r), salva=bool(r["salva"])) for r in grupo]}


# ---------- apostas lidas nas casas: a extensao do dono manda sozinha ----------

SITUACOES = {"pendente": "pendente", "green": "green", "red": "red", "devolvida": "anulada", "cashout": "cashout"}
_jogos_da_casa = {}  # numero do jogo -> (vale ate, (inicio, esporte))


def _jogo_da_casa(db, casa, evento):
    """(inicio, esporte) pelo numero do jogo, quando a extensao nao trouxe: das odds do grupo ou da propria casa."""
    r = db.execute("SELECT inicio, esporte FROM apostas WHERE chave LIKE ? ORDER BY id DESC LIMIT 1", (f"{evento}:%",)).fetchone()
    if r or not evento or casa not in valor.CASAS:
        return tuple(r) if r else (None, None)
    vale, achado = _jogos_da_casa.get(evento, (0, None))
    if time.time() > vale:
        _, api, integ = valor.CASAS[casa]
        try:
            ev = valor.baixar(f"{api}/events/{evento}?integration={integ}", 8)["data"]["event"]
            achado = ev["startDate"], ev["sportId"]
        except Exception:  # jogo antigo some da casa
            achado = None, None
        _jogos_da_casa[evento] = time.time() + 3600, achado
    return achado


def _iso(t):
    try:
        d = datetime.fromisoformat(t.replace("Z", "+00:00"))
        return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (AttributeError, ValueError, OverflowError):
        return None


def apostas_lidas(db, quem, d):
    """Guarda o que a extensao leu nas casas. A mesma aposta, lida de novo, so atualiza."""
    lista = d.get("apostas")
    if not isinstance(lista, list) or len(lista) > 200:
        raise ValueError("Pedido inválido")
    curto = lambda v: str(v or "").strip()[:200]
    linhas = []
    for a in lista:
        try:
            chave, casa, criada, situacao = a["chave"], a["casa"], _iso(a["criada"]), SITUACOES[a["situacao"]]
            if not (isinstance(chave, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,29}", casa) and chave.startswith(casa + "|") and len(chave) < 120 and criada):
                raise ValueError
            jogos = []
            for j in a["jogos"][:30]:
                evento = int(j.get("evento") or 0)
                inicio, esporte = _iso(j.get("inicio")), j.get("esporte")
                if not inicio or type(esporte) is not int or not esporte:
                    achou = _jogo_da_casa(db, casa, evento)
                    inicio, esporte = inicio or achou[0], esporte if type(esporte) is int and esporte else achou[1]
                jogos.append({"evento": evento, "jogo": curto(j.get("jogo")), "inicio": inicio, "esporte": esporte,
                              "pernas": [{"id": curto(p.get("id")), "mercado": curto(p.get("mercado")), "escolha": curto(p.get("escolha"))} for p in j["pernas"][:30]]})
            linhas.append((quem, chave, casa, criada, situacao, numero(a["odd"], 0, 1e7), numero(a["valor"], 0, 1e7), numero(a["voltou"], 0, 1e9), json.dumps(jogos, ensure_ascii=False)))
        except (KeyError, TypeError, ValueError, AttributeError):
            continue  # uma aposta estranha nao segura as outras
    db.executemany("INSERT OR REPLACE INTO lidas(usuario,chave,casa,criada,situacao,odd,valor,voltou,jogos) VALUES(?,?,?,?,?,?,?,?,?)", linhas)
    db.commit()
    return len(linhas)


def _lidas(db, quem):
    saida = []
    for r in db.execute("SELECT * FROM lidas WHERE usuario=?", (quem,)):
        jogos, sit = json.loads(r["jogos"]), r["situacao"]
        ganho = 0 if sit == "pendente" else round(r["voltou"] - r["valor"], 2)
        inicios = [j["inicio"] for j in jogos if j["inicio"]]
        saida.append({"id": r["chave"], "tipo": "casa", "criada": r["criada"], "inicio": min(inicios) if inicios else r["criada"],
                      "jogo": " / ".join(dict.fromkeys(j["jogo"] for j in jogos)), "escolha": " + ".join(f"{p['mercado']}: {p['escolha']}" for j in jogos for p in j["pernas"]),
                      "casas": r["casa"], "casa": r["casa"], "opcoes": [r["casa"]], "odd": r["odd"], "stake": r["valor"], "chance": None, "encerrada": False, "links": [], "auto": True,
                      "status": sit if sit != "cashout" else "green" if ganho >= 0 else "red", "cashout": sit == "cashout", "lucro": ganho, "jogos": jogos})
    return saida


def todas(db, quem, padrao):
    """As marcadas no app e as lidas nas casas, sem repetir: quando a casa ja mostra a aposta, vale a da casa."""
    suas, da_casa = minhas(db, quem, padrao), _lidas(db, quem)
    if not da_casa:
        return suas
    texto_de = lambda ps: frozenset((p["mercado"].lower(), p["escolha"].lower()) for p in ps)
    simples = [(a["casa"], j["evento"], frozenset(str(p["id"]) for p in j["pernas"]), texto_de(j["pernas"])) for a in da_casa if len(a["jogos"]) == 1 for j in a["jogos"]]
    crus = {r["id"]: r for r in db.execute("SELECT a.id, a.chave, a.pernas FROM salvas s JOIN apostas a ON a.id=s.aposta WHERE s.usuario=?", (quem,))}
    sobra, ficam = list(da_casa), []
    dia = lambda t: datetime.fromisoformat(t.replace("Z", "+00:00"))
    for a in suas:
        if a["tipo"] == "grupo":
            evento, _, ids = crus[a["id"]]["chave"].split("@")[0].partition(":")
            ids, ps = frozenset(ids.split(",")), texto_de(json.loads(crus[a["id"]]["pernas"]))
            if any(str(ev) == evento and (i == ids or t == ps) and c in ([a["casa"]] if a["casa"] else a["opcoes"]) for c, ev, i, t in simples):
                continue
        else:  # lancada a mao: mesma casa, valor e odd, em dias proximos. Cada uma da casa cobre uma so
            par = next((x for x in sobra if x["casa"] == a["casa"] and x["stake"] == a["stake"] and abs(x["odd"] - a["odd"]) < .011
                        and abs(dia(x["inicio"]) - dia(a["inicio"])) < timedelta(days=1)), None)
            if par:
                sobra.remove(par)
                continue
        ficam.append(a)
    return sorted(ficam + da_casa, key=lambda a: a["inicio"], reverse=True)


# ---------- ao vivo: as apostas da pessoa, com o jogo rolando ----------

_jogos, _fila = {}, ThreadPoolExecutor(8)  # (jogo, inicio, esporte, pernas) -> (vale ate, situacao): varias pessoas olhando fazem uma consulta so


def _situacao(k):
    vale, sit = _jogos.get(k, (0, None))
    if time.time() > vale:
        jogo, inicio, esporte, pernas = k
        try:
            sit = resultados.situacao(jogo, inicio, esporte, [json.loads(p) for p in pernas])
        except Exception as e:  # fonte fora do ar: fica a ultima que deu certo
            log.warning("ao vivo falhou: %r", e)
        for velha in [x for x, v in list(_jogos.items()) if time.time() - v[0] > 3600]:
            _jogos.pop(velha, None)
        _jogos[k] = (time.time() + (300 if sit and sit["fase"] == "final" else 12), sit)
    return sit


def _perna(p, f, final):
    titulo, detalhe = resultados.titulo_perna(p)
    decidida = f is not None and (final or getattr(f, "certo", False))
    return {"titulo": titulo, "detalhe": detalhe, "estado": str(f) if decidida else None, "falta": None if final else resultados.faltam(f),
            **{c: getattr(f, c, None) for c in ("feito", "linha", "lado", "nota")}}


def ao_vivo(db, quem, cfg):
    """Jogos das apostas da pessoa: os das ultimas 6 horas e os que ainda vao comecar. Aposta em aberto fica ate 3 dias, ate a casa fechar.
    Multipla de varios jogos aparece em cada jogo, com o que e dele."""
    agora, jogos, consultas = datetime.now(timezone.utc), {}, {}
    crus = {r["id"]: r for r in db.execute("SELECT a.id, a.jogo, a.inicio, a.esporte, a.pernas FROM salvas s JOIN apostas a ON a.id=s.aposta WHERE s.usuario=?", (quem,))}
    for a in todas(db, quem, cfg["stake"]):
        if a["tipo"] == "manual":
            continue  # lancada a mao: so tem texto, nao da para achar o jogo
        if a["tipo"] == "grupo":
            r = crus[a["id"]]
            dela = [{"jogo": r["jogo"], "inicio": r["inicio"], "esporte": r["esporte"], "pernas": json.loads(r["pernas"])}]
        else:
            dela = [dict(j, jogo=j["jogo"].replace(" x ", " vs. ")) for j in a["jogos"]]
        # numa multipla em aberto, o jogo que ja acabou continua na tela com os outros
        idades = [agora - datetime.fromisoformat((j["inicio"] or a["criada"]).replace("Z", "+00:00")) for j in dela]
        if not idades or min(idades) > (timedelta(days=3) if a["status"] == "pendente" else timedelta(hours=6)):
            continue
        for n, (j, idade) in enumerate(zip(dela, idades)):
            comecou = j["inicio"] and idade >= timedelta(0)
            k = j["jogo"], j["inicio"], j["esporte"]
            cartao = jogos.setdefault(k, {"jogo": j["jogo"].replace(" vs. ", " x "), "inicio": j["inicio"], "fase": "sem" if comecou or not j["inicio"] else "antes",
                                          "tempo": "", "times": None, "apostas": []})
            pernas = json.dumps(j["pernas"], ensure_ascii=False)
            if comecou and j["esporte"] in resultados.LIGAS and idade < timedelta(days=4):
                consultas.setdefault(k, {})[pernas] = None
            cartao["apostas"].append({**{c: a[c] for c in ("id", "tipo", "odd", "stake", "status", "casas")}, "lucro": a.get("lucro"), "cashout": a.get("cashout", False),
                                      "jogos": len(dela), "n": n + 1, "pernas": pernas})
    pedidos = {k: _fila.submit(_situacao, (*k, tuple(ps))) for k, ps in consultas.items()}
    ate = time.time() + 10
    for k, c in jogos.items():
        sit = None
        if k in pedidos:
            try:
                sit = pedidos[k].result(max(0, ate - time.time()))
            except Demorou:  # fonte lenta: mostra a ultima que deu certo
                sit = _jogos.get((*k, tuple(consultas[k])), (0, None))[1]
        feitas = dict(zip(consultas.get(k, {}), sit["pernas"])) if sit else {}
        if sit:
            c.update(fase=sit["fase"], tempo=" · ".join(filter(None, (sit["tempo"], sit.get("relogio")))), times=[t[:2] for t in sit["times"]])
        for a in c["apostas"]:
            ps = json.loads(a["pernas"])
            a["pernas"] = [_perna(p, f, c["fase"] == "final") for p, f in zip(ps, feitas.get(a["pernas"]) or [None] * len(ps))]
    feitas = {}  # aposta da casa -> como ficou cada perna, em todos os jogos dela
    for c in jogos.values():
        for a in c["apostas"]:
            if a["tipo"] == "casa" and a["status"] == "pendente":
                feitas.setdefault(a["id"], []).extend(p["estado"] for p in a["pernas"])
    for c in jogos.values():
        for a in c["apostas"]:  # o resultado do jogo sai antes de a casa pagar: mostra logo. O lucro continua sendo o da casa
            es = feitas.get(a["id"]) if a["tipo"] == "casa" else None
            a["previa"] = None if not es else "red" if "red" in es else "green" if all(e == "green" for e in es) else "anulada" if es == ["anulada"] else None
    ordem = {"vivo": 0, "sem": 1, "antes": 2, "final": 3}
    return {"jogos": sorted(jogos.values(), key=lambda j: (ordem[j["fase"]], j["inicio"] or "")), "lidas": _ultima_leitura(db, quem)}


def _ultima_leitura(db, quem):
    r = db.execute("SELECT lido FROM leituras WHERE usuario=?", (quem,)).fetchone()
    return r and r[0]


@functools.lru_cache(400)
def _foto(linha, pequena):
    import cartao  # so precisa do Pillow quando mostra a imagem
    from PIL import Image
    p = json.loads(linha)
    hora = datetime.fromisoformat(p["inicio"].replace("Z", "+00:00")).astimezone().strftime("%d/%m · %H:%M")
    br = lambda v: f"{v:,.2f}".translate(str.maketrans(",.", ".,"))
    img = Image.open(io.BytesIO(cartao.mini(p, br) if pequena else cartao.gerar(p, p["stake"], hora, p["nome"], br))).convert("RGB")
    b = io.BytesIO()
    img.save(b, "JPEG", quality=82)
    return b.getvalue()


def foto(db, id_, pequena, cfg):
    """A imagem do bilhete, igual a do grupo."""
    r = db.execute("SELECT * FROM apostas WHERE id=? AND (rec IN ('cheia','meia') OR msg IS NOT NULL)", (id_,)).fetchone()
    return r and _foto(json.dumps({"jogo": r["jogo"], "pernas": json.loads(r["pernas"]), "casa": r["casas"].split(", ")[0], "selo": r["selo"] or "Super Odd",
                                   "liga": r["liga"] or "", "odd": r["odd"], "odd_base": json.loads(r["visto"] or "{}").get("base"), "inicio": r["inicio"],
                                   "stake": r["stake"] or cfg["stake"], "nome": cfg["nome"]}), pequena)


def numero(v, minimo, maximo):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not minimo <= v <= maximo:
        raise ValueError("Confira o valor e a odd")
    return round(float(v), 2)


def texto(v, nome):
    v = v.strip() if isinstance(v, str) else ""
    if not v:
        raise ValueError(f"Preencha: {nome}")
    return v[:120]


def mudar(db, quem, acao, d):
    agora = datetime.now(timezone.utc).isoformat()
    if acao == "apagar":
        if d.get("tipo") == "manual":
            db.execute("DELETE FROM manuais WHERE id=? AND usuario=?", (d.get("id"), quem))
        else:
            db.execute("DELETE FROM salvas WHERE aposta=? AND usuario=?", (d.get("id"), quem))
        return db.commit()
    stake, odd, status = numero(d.get("stake"), 0.01, 1e6), numero(d.get("odd"), 1.01, 1e4), d.get("status")
    if d.get("tipo") == "grupo":  # status vazio = o bot confere sozinho
        if status not in (None, *STATUS):
            raise ValueError("Resultado inválido")
        r = db.execute("SELECT casas FROM apostas WHERE id=?", (d.get("id"),)).fetchone()
        if not r:
            raise ValueError("Essa entrada não existe mais")
        casa = d.get("casa") or (r["casas"] if ", " not in r["casas"] else None)
        if casa not in (None, *TODAS):
            raise ValueError("Casa inválida")
        db.execute("""INSERT INTO salvas(usuario,aposta,stake,odd,status,criada,casa) VALUES(?,?,?,?,?,?,?)
                      ON CONFLICT(usuario,aposta) DO UPDATE SET stake=excluded.stake, odd=excluded.odd, status=excluded.status,
                      casa=CASE WHEN ? THEN excluded.casa ELSE COALESCE(casa, excluded.casa) END""",
                   (quem, d["id"], stake, odd, status, agora, casa, bool(d.get("casa"))))
    else:
        if status not in STATUS:
            raise ValueError("Resultado inválido")
        try:
            inicio = datetime.fromisoformat(d.get("inicio")).astimezone(timezone.utc).isoformat()
        except (TypeError, ValueError, OverflowError, OSError):
            raise ValueError("Confira o dia do jogo") from None
        linha = (inicio, texto(d.get("jogo"), "jogo"), texto(d.get("escolha"), "aposta"), texto(d.get("casas"), "casa"), odd, stake, status)
        if d.get("id") is None:
            db.execute("INSERT INTO manuais(inicio,jogo,escolha,casas,odd,stake,status,usuario,criada) VALUES(?,?,?,?,?,?,?,?,?)",
                       (*linha, quem, agora))
        else:
            db.execute("UPDATE manuais SET inicio=?,jogo=?,escolha=?,casas=?,odd=?,stake=?,status=? WHERE id=? AND usuario=?",
                       (*linha, d["id"], quem))
    db.commit()


# ---------- quem esta pedindo ----------

def usuario_de(init, token, validade=86400):
    """Id de quem abriu o app, so se a assinatura do Telegram conferir."""
    campos = dict(parse_qsl(init or "", keep_blank_values=True))
    recebido = campos.pop("hash", "")
    chave = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    certo = hmac.new(chave, "\n".join(f"{k}={v}" for k, v in sorted(campos.items())).encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(certo.encode(), recebido.encode()):
        return None
    try:
        if time.time() - int(campos["auth_date"]) > validade:
            return None
        return int(json.loads(campos["user"])["id"])
    except (KeyError, ValueError, TypeError):
        return None


class Membros:
    """Pergunta ao Telegram se a pessoa esta no grupo; guarda a resposta por 10 minutos."""
    def __init__(self, tg, chat):
        self.tg, self.chat, self.visto = tg, chat, {}

    def __call__(self, quem):
        ok, ate = self.visto.get(quem, (False, 0))
        if time.time() > ate:
            try:
                m = self.tg("getChatMember", chat_id=self.chat(), user_id=quem)
                ok = m["status"] in ("creator", "administrator", "member") or bool(m.get("is_member"))
            except RuntimeError:
                ok = False
            except OSError:  # Telegram sem resposta: nao decide nada, pergunta de novo no proximo
                return ok
            self.visto[quem] = (ok, time.time() + 600)
        return ok


# ---------- apostar: bilhete montado na casa ----------

_bilhetes, _trava = {}, threading.Lock()


def evento_de(db, id_, casa):
    """(jogo, odds) da entrada, se ela existe nessa casa."""
    r = db.execute("SELECT chave, casas FROM apostas WHERE id=?", (id_,)).fetchone()
    return r["chave"].split("@")[0].split(":", 1) if r and casa in r["casas"].split(", ") and casa in (*valor.CASAS, "Jogada7") else None


def pedido_de_bilhete(db, id_, casa):
    """O que o app precisa para pedir o codigo do bilhete, do aparelho da pessoa. None = nao existe."""
    evento = evento_de(db, id_, casa)
    if not evento or casa not in valor.CASAS:
        return None
    k = casa, *evento
    with _trava:  # varios toques seguidos nao viram varias consultas na casa
        hora, corpo, aviso = _bilhetes.get(k, (0, None, None))
        if time.time() - hora > 15:
            try:
                corpo = valor.bilhete(casa, evento[0], [int(x) for x in evento[1].split(",")])
                aviso = "A casa tirou essa odd do ar."
            except Exception as e:
                log.warning("bilhete %s %s: %r", casa, evento[0], e)
                corpo, aviso = None, "A casa não respondeu agora. Tente de novo ou abra o jogo."
            _bilhetes[k] = (time.time(), corpo, aviso)
    return {"site": valor.site(casa), "jogo": valor.link(casa, evento[0]), "reserva": valor.RESERVA, "corpo": corpo, "aviso": aviso}


# ---------- servidor ----------

def criar_servidor(banco, token, cfg, membro, porta=PORTA):
    class Pedido(BaseHTTPRequestHandler):
        timeout = 15
        server_version, sys_version = "app", ""

        def log_message(self, *a):
            pass

        def responder(self, codigo, corpo, tipo="application/json", **mais):
            if not isinstance(corpo, bytes):
                corpo = json.dumps(corpo, ensure_ascii=False).encode()
            self.send_response(codigo)
            for k, v in {"Content-Type": tipo + ("" if "image" in tipo else "; charset=utf-8"), "Content-Length": len(corpo),
                         "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
                         "Content-Security-Policy": "default-src 'none'; img-src 'self'; connect-src 'self' " + valor.RESERVA + "; style-src 'unsafe-inline'; "
                         "script-src 'unsafe-inline' https://telegram.org; base-uri 'none'; form-action 'none'; "
                         "frame-ancestors https://web.telegram.org https://*.telegram.org", **mais}.items():
                self.send_header(k.replace("_", "-"), str(v))
            self.end_headers()
            self.wfile.write(corpo)

        def quem(self):
            u = usuario_de(self.headers.get("X-Telegram"), token)
            if u is None:
                self.responder(401, {"erro": "Feche e abra de novo pelo botão do bot"})
            elif not membro(u):
                self.responder(403, {"erro": "Só para quem está no grupo"})
            else:
                return u

        def da_extensao(self):
            """Quem mandou o pedido pela extensao, que so tem o codigo dela. None = ja respondeu o erro."""
            with closing(banco()) as db:
                u = dono_da_extensao(db, self.headers.get("X-Extensao"))
            if u is None or not membro(u):
                return self.responder(401, {"erro": "Ligue a extensão de novo pelo app"})
            with closing(banco()) as db:
                if not tem_acesso(db, u):
                    return self.responder(403, {"erro": "Seu acesso à banca terminou"})
            return u

        def do_GET(self):
            caminho = self.path.split("?")[0]
            if caminho == "/":
                self.responder(200, (PASTA / "app.html").read_bytes(), "text/html")
            elif caminho in ("/logo.png", "/logo-app.png"):
                self.responder(200, (PASTA / caminho[1:]).read_bytes(), "image/png")
            elif m := re.fullmatch(r"/cartao/(\d{1,12})(m?)\.jpg", caminho):
                with closing(banco()) as db:
                    img = foto(db, int(m[1]), bool(m[2]), cfg)
                self.responder(200, img, "image/jpeg", **{"Cache-Control": "private, max-age=600"}) if img else self.responder(404, {"erro": "Não existe"})
            elif m := re.fullmatch(r"/apostar/(\d{1,12})/(\w{1,20})", caminho):
                with closing(banco()) as db:  # botao antigo, de quando havia uma pagina no meio: vai para o jogo na casa
                    evento = evento_de(db, int(m[1]), m[2])
                self.responder(302, b"", "text/html", Location=valor.link(m[2], evento[0])) if evento else self.responder(404, {"erro": "Não existe"})
            elif m := re.fullmatch(r"/api/apostar/(\d{1,12})/(\w{1,20})", caminho):
                if self.quem() is not None:
                    with closing(banco()) as db:
                        d = pedido_de_bilhete(db, int(m[1]), m[2])
                    self.responder(200, d) if d else self.responder(404, {"erro": "Essa entrada não existe mais"})
            elif caminho == "/api/dados":
                if (u := self.quem()) is not None:
                    with closing(banco()) as db:
                        self.responder(200, dados(db, u, cfg))
            elif caminho == "/api/aovivo":
                if (u := self.quem()) is not None:
                    with closing(banco()) as db:
                        self.responder(200, ao_vivo(db, u, cfg))
            elif caminho == "/api/grupo":
                if (u := self.da_extensao()) is not None:  # uso pessoal: so o codigo do dono, nunca o de um cliente
                    with closing(banco()) as db:
                        self.responder(200, {"grupo": do_grupo(db)}) if e_dono(db, u) else self.responder(403, {"erro": "Só para o dono do grupo"})
            else:
                self.responder(404, {"erro": "Não existe"})

        def do_POST(self):
            acao = {"/api/gravar": "gravar", "/api/apagar": "apagar", "/api/banca": "banca", "/api/extensao": "extensao",
                    "/api/desligar": "desligar", "/api/saldo": "saldo", "/api/convite": "convite", "/api/cliente": "cliente", "/api/apostas": "apostas"}.get(self.path)
            tam = self.headers.get("Content-Length", "")
            if not acao or not tam.isdigit() or int(tam) > (1_000_000 if acao == "apostas" else 5000):
                self.close_connection = True
                return self.responder(400, {"erro": "Pedido inválido"})
            corpo = self.rfile.read(int(tam))
            if acao in ("saldo", "apostas"):
                if (u := self.da_extensao()) is None:
                    return
            elif (u := self.quem()) is None:
                return
            try:
                d = json.loads(corpo)
                if not isinstance(d, dict) or not (d.get("id") is None or type(d["id"]) is int):
                    raise ValueError("Pedido inválido")
                with closing(banco()) as db:
                    if acao == "convite":
                        usar_convite(db, u, d.get("codigo"))
                        return self.responder(200, dados(db, u, cfg))
                    if acao == "cliente":
                        link = mudar_cliente(db, u, d)
                        return self.responder(200, dict(dados(db, u, cfg), link=link))
                    if acao in ("banca", "extensao", "desligar") and not tem_acesso(db, u):
                        raise ValueError("A banca é liberada à parte. Fale com o dono do grupo")
                    if acao == "apostas":  # uso pessoal: so o codigo do dono, nunca o de um cliente
                        if not e_dono(db, u):
                            return self.responder(403, {"erro": "Só para o dono do grupo"})
                        n = apostas_lidas(db, u, d)
                        db.execute("INSERT OR REPLACE INTO leituras VALUES(?,?)", (u, datetime.now(timezone.utc).isoformat()))
                        db.commit()
                        return self.responder(200, {"ok": True, "guardadas": n})
                    if acao == "saldo":
                        saldo_lido(db, u, d, cfg["stake"])
                        return self.responder(200, {"ok": True})
                    if acao == "extensao":
                        return self.responder(200, ligar_extensao(db, u, d.get("apostas") is True))
                    if acao == "desligar":
                        db.execute("DELETE FROM extensoes WHERE usuario=?", (u,))
                        db.commit()
                        return self.responder(200, dados(db, u, cfg))
                    mudar_banca(db, u, d, cfg["stake"]) if acao == "banca" else mudar(db, u, acao, d)
                    self.responder(200, dados(db, u, cfg))
            except json.JSONDecodeError:
                self.responder(400, {"erro": "Pedido inválido"})
            except ValueError as e:
                self.responder(400, {"erro": str(e)})
            except (sqlite3.Error, OverflowError) as e:
                log.warning("app: %r", e)
                self.responder(500, {"erro": "Não consegui gravar, tente de novo"})

    s = ThreadingHTTPServer(("127.0.0.1", porta), Pedido)
    s.daemon_threads = True
    return s


# ---------- endereco publico ----------

def no_ar(endereco):
    """Confere o nome no servidor oficial antes: perguntar cedo demais ao sistema deixa o "nao existe" guardado."""
    try:
        if url != endereco:
            nome = endereco[8:]
            r = subprocess.run(["nslookup", "-timeout=3", nome, "kevin.ns.cloudflare.com"], capture_output=True, text=True,
                               errors="replace", timeout=20, **OCULTO)
            if nome not in r.stdout or "NXDOMAIN" in r.stdout:
                return False
        with urllib.request.urlopen(endereco + "/logo.png", timeout=15) as r:
            return r.status == 200
    except (OSError, subprocess.SubprocessError):
        return False


def tunel_vivo(n):
    """O processo n ainda e o cloudflared? (o numero pode ter sido reaproveitado por outro programa)"""
    if WIN:
        return "cloudflared" in subprocess.run(["tasklist", "/FI", f"PID eq {n}", "/FI", "IMAGENAME eq cloudflared.exe"],
                                               capture_output=True, text=True, errors="replace", **OCULTO).stdout
    try:
        os.waitpid(n, os.WNOHANG)  # se morreu, tira da lista de processos
    except OSError:
        pass  # aberto por uma execucao anterior do bot
    try:
        return "cloudflared" in Path(f"/proc/{n}/comm").read_text()
    except OSError:
        return False


def tunel(avisar):
    """Mantem o tunel de pe; quando o endereco muda, chama avisar(url). O tunel sobrevive ao reinicio do bot,
    porque cada endereco novo leva alguns minutos para funcionar."""
    global url
    exe, pid, saida = (PASTA / "cloudflared" / n for n in ("cloudflared.exe" if WIN else "cloudflared", "pid.txt", "saida.txt"))
    falhas = 0

    while True:
        try:
            n = int(pid.read_text()) if pid.exists() else 0
            rodando = n > 0 and tunel_vivo(n)
            if not rodando or falhas > (4 if url else 40):  # o nome pode levar minutos para existir
                if rodando:
                    os.kill(n, signal.SIGTERM)
                url, falhas = None, 0
                with open(saida, "w") as f:
                    p = subprocess.Popen([exe, "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{PORTA}"],
                                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=f, start_new_session=not WIN, **OCULTO)
                pid.write_text(str(p.pid))
                log.info("abrindo tunel do app")
                time.sleep(10)
            achado = re.search(r"https://(?!api\.)[\w-]+\.trycloudflare\.com", saida.read_text(errors="replace") if saida.exists() else "")
            if achado and no_ar(achado[0]):
                falhas = 0
                if url != achado[0]:
                    url = achado[0]
                    log.info("mini app no ar")
                    avisar(url)
            else:
                falhas += 1
        except Exception as e:
            log.warning("tunel: %r", e)
        time.sleep(60 if url else 15)


def iniciar(banco, token, cfg, membro, avisar):
    s = criar_servidor(banco, token, cfg, membro)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    threading.Thread(target=tunel, args=(avisar,), daemon=True).start()
