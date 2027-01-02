"""Resultado das entradas e ultimos jogos do jogador, pela ESPN (gratis, sem chave).
No futebol o LiveScore e a segunda fonte: entra quando a ESPN nao tem o jogo, esta fora do ar, atrasada ou sem a estatistica.

Quando ha qualquer duvida devolve None, e o bot pergunta o resultado no Telegram.
"""
import difflib
import logging
import re
import threading
import time
import unicodedata
from datetime import datetime, timedelta, timezone

from valor import baixar

SITE = "https://site.web.api.espn.com/apis/site/v2/sports"  # o site.api recusa servidores
NUCLEO = "https://sports.core.api.espn.com/v2/sports/soccer/leagues/all"  # numeros que a pagina do jogo nao traz (desarmes)
LIVESCORE = "https://prod-public-api.livescore.com/v1/api/app"
log = logging.getLogger(__name__)
GUARDA = 12  # segundos que uma pagina vale: menos que o intervalo entre as conferencias do bot
LIGAS = {66: "soccer/all", 67: "basketball/nba"}
VAZIAS = {"fc", "cf", "sc", "ac", "cd", "ud", "afc", "de", "da", "do", "the", "jr", "ii", "iii"}
APELIDOS = {"utd": "united", "qpr": "queens park rangers", "wolves": "wolverhampton", "west brom": "west bromwich", "westham": "west ham",
            "stade brestois": "brest", "olympique lyonnais": "lyon", "inter milan": "internazionale",
            "la lakers": "los angeles lakers", "ny knicks": "new york knicks", "hearts": "heart of midlothian", "al sakandary": "alexandria",
            "alexandre sarr": "alex sarr", "nicolas claxton": "nic claxton"}  # como a casa escreve -> como a ESPN escreve


_paginas = {}  # endereco -> (hora, conteudo): varias entradas do mesmo jogo fazem uma consulta so


_pedindo = {}  # endereco -> trava: o app e o bot, juntos, fazem um pedido so


def _pagina(url):
    with _pedindo.setdefault(url, threading.Lock()):
        hora, dados = _paginas.get(url, (0, None))
        if time.time() - hora > GUARDA:
            dados = baixar(url)
            for k in [k for k, v in list(_paginas.items()) if time.time() - v[0] > GUARDA]:
                _paginas.pop(k, None)
                if k != url:
                    _pedindo.pop(k, None)
            _paginas[url] = (time.time(), dados)
    return dados


def palavras(nome):
    s = unicodedata.normalize("NFD", nome.lower().replace(".", ""))  # 'C.D. Nacional' = 'CD Nacional'
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    for casa, espn in APELIDOS.items():
        s = re.sub(rf"\b{casa}\b", espn, s)
    return {t for t in re.split(r"[^a-z0-9]+", s) if t and t not in VAZIAS}


def mesmo_nome(a, b):
    a, b = palavras(a), palavras(b)
    return bool(a and b) and (a <= b or b <= a)


def quase_o_mesmo(a, b):
    """Nome e sobrenome com uma letra trocada pela casa: 'Sandro Tolali' = 'Sandro Tonali'."""
    a, b = sorted(palavras(a)), sorted(palavras(b))
    return len(a) == len(b) >= 2 and len(set(a) & set(b)) == len(a) - 1 and difflib.SequenceMatcher(None, " ".join(a), " ".join(b)).ratio() >= .9


def _hora(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def achar_jogo(jogo, inicio, esporte):
    """Devolve (liga, evento) quando exatamente um jogo da ESPN bate com times e horario."""
    liga = LIGAS.get(esporte)
    times = re.split(r"\s+vs\.?\s+", jogo)
    if not liga or len(times) != 2:
        return None
    ini = _hora(inicio)
    achados = {}
    for dia in {(ini - timedelta(hours=d)).strftime("%Y%m%d") for d in (0, 5, 8)}:
        for ev in _pagina(f"{SITE}/{liga}/scoreboard?dates={dia}&limit=500").get("events", []):
            if abs((_hora(ev["date"]) - ini).total_seconds()) > 3 * 3600:
                continue
            nomes = [c["team"]["displayName"] for c in ev["competitions"][0]["competitors"]]
            a, b = times
            if (mesmo_nome(a, nomes[0]) and mesmo_nome(b, nomes[1])) or \
               (mesmo_nome(a, nomes[1]) and mesmo_nome(b, nomes[0])):
                achados[ev["id"]] = ev
    return (liga, next(iter(achados.values()))) if len(achados) == 1 else None


# ---------- LiveScore: a segunda fonte ----------

OUTRO_TIME = {"women", "w", "u17", "u18", "u19", "u20", "u21", "u23", "b", "reserves"}  # feminino, base e reservas tem o mesmo nome


def _estado_ls(eps):
    """O 'Eps' do LiveScore (FT, HT, 58', 45+2') no formato de situacao da ESPN. None: nao comecou, adiado ou suspenso."""
    nome, periodo = {"FT": ("STATUS_FULL_TIME", 2), "HT": ("STATUS_HALFTIME", 1), "AET": ("STATUS_FINAL_AET", 4), "AP": ("STATUS_FINAL_PEN", 5)}.get(eps, (None, 0))
    if m := re.match(r"^(\d+)(?:\+\d*)?'?$", eps or ""):
        n = int(m[1])
        nome, periodo = ("STATUS_FIRST_HALF", 1) if n <= 45 else ("STATUS_SECOND_HALF", 2) if n <= 90 else ("STATUS_OVERTIME", 3)
    if not nome:
        return None
    acabou = nome in ("STATUS_FULL_TIME", "STATUS_FINAL_AET", "STATUS_FINAL_PEN")
    return {"period": periodo, "type": {"name": nome, "completed": acabou, "state": "post" if acabou else "in"}}


def _livescore(jogo, inicio):
    """(situacao, times, id) quando exatamente um jogo em andamento ou encerrado bate com times e horario."""
    times = re.split(r"\s+vs\.?\s+", jogo)
    if len(times) != 2:
        return None
    ini, achados = _hora(inicio), []
    for grupo in _pagina(f"{LIVESCORE}/date/soccer/{ini:%Y%m%d}/0").get("Stages", []):
        for ev in grupo.get("Events", []):
            hora = datetime.strptime(str(ev["Esd"]), "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
            nomes = [ev[t][0]["Nm"] for t in ("T1", "T2")]
            if abs((hora - ini).total_seconds()) <= 3600 and all(mesmo_nome(a, b) and not (palavras(a) ^ palavras(b)) & OUTRO_TIME for a, b in zip(times, nomes)):
                achados.append(ev)
    if len(achados) != 1:
        return None
    ev = achados[0]
    status = _estado_ls(ev.get("Eps"))
    if not status or ev.get("Tr1") is None or ev.get("Tr2") is None:
        return None
    cs = []
    for n, lado in ((1, "home"), (2, "away")):
        time_, gols, meio = ev[f"T{n}"][0], int(ev[f"Tr{n}"]), ev.get(f"Trh{n}")
        tempos = [gols] if status["period"] == 1 else [int(meio), gols - int(meio)] if meio is not None else []
        cs.append({"team": {"displayName": time_["Nm"], "logo": f"https://lsm-static-prod.livescore.com/medium/{time_['Img']}" if time_.get("Img") else None},
                   "score": str(gols), "homeAway": lado, "linescores": [{"displayValue": str(g)} for g in tempos]})
    return status, cs, ev["Eid"]


def _resumo_ls(status, cs, eid):
    """As estatisticas do LiveScore no formato da pagina de jogo da ESPN. Nao tem numero de jogador nem narracao."""
    times = []
    for t in _pagina(f"{LIVESCORE}/statistics/soccer/{eid}").get("Stat", []):
        campos = {"wonCorners": ("Cos",), "yellowCards": ("Ycs",), "redCards": ("Rcs", "YRcs"), "foulsCommitted": ("Fls",),
                  "shotsOnTarget": ("Shon",), "totalShots": ("Shon", "Shof", "Shbl")}
        times.append({"team": {"displayName": cs[t["Tnb"] - 1]["team"]["displayName"]},
                      "statistics": [{"name": k, "displayValue": str(sum(t[c] for c in v))} for k, v in campos.items() if all(c in t for c in v)]})
    return {"header": {"competitions": [{"status": status, "competitors": cs}]}, "boxscore": {"teams": times}}


def _abrir(jogo, inicio, esporte):
    """(situacao, times, fontes): cada fonte e uma funcao que baixa a pagina do jogo, da preferida para a reserva. None: jogo nao achado."""
    erro = achado = ls = None
    try:
        achado = achar_jogo(jogo, inicio, esporte)
    except Exception as e:
        erro = e
    if esporte == 66:
        try:
            ls = _livescore(jogo, inicio)
        except Exception as e:  # a reserva fora do ar nao atrapalha a principal
            log.warning("LiveScore falhou: %r", e)
    reserva = [lambda: _resumo_ls(*ls)] if ls else []
    if not achado:
        if ls:
            return ls[0], ls[1], reserva
        if erro:
            raise erro
        return None
    liga, ev = achado
    status, cs = ev["status"], ev["competitions"][0]["competitors"] if "competitions" in ev else []
    if ls:
        placar = lambda x: {c["homeAway"]: int(c.get("score") or 0) for c in x}
        tipo = status["type"]
        atrasada = tipo["state"] == "pre" or (tipo["state"] == "in" and ls[0]["type"]["completed"] and placar(cs) == placar(ls[1]))
        if atrasada:
            return ls[0], ls[1], reserva
    return status, cs, [lambda: _pagina(f"{SITE}/{liga}/summary?event={ev['id']}")] + reserva


def _pela_reserva(p, fontes, res, esporte, vivo):
    """O resultado da perna. Quando a fonte principal nao sabe, pergunta para a reserva."""
    for f in fontes:
        if res is not None:
            break
        try:
            res = _perna_viva(p, f(), esporte) if vivo else _perna_futebol(p, f())
        except Exception as e:
            log.warning("fonte reserva falhou: %r", e)
    return res


# ---------- leitura das pernas ----------

def linha(escolha):
    m = re.search(r"\b(mais|menos)\b(?: de)? (\d+(?:[.,]\d+)?)", escolha.lower())
    return (m.group(1), float(m.group(2).replace(",", "."))) if m else None


class Res(str):
    """'green' | 'red' | 'anulada', com o que o cartao do jogo mostra: numero feito, linha, foto do jogador e observacao."""
    feito = linha = foto = nota = lado = None
    certo = False  # com o jogo rolando: ja nao pode mudar (o numero passou da linha, ou o tempo da aposta acabou)
    gol = False    # depende de gol, que o VAR pode anular


def _res(status, certo, gol=False):
    res = Res(status)
    res.certo, res.gol = certo, gol
    return res


def bateu(valor, lin, gol=False):
    lado, n = lin
    res = Res("anulada" if valor == n else "green" if (valor > n) == (lado == "mais") else "red")
    res.feito, res.linha, res.lado, res.certo, res.gol = valor, n, lado, valor > n, gol  # os numeros so sobem
    return res


def faltam(f):
    """Quanto falta para a aposta de 'mais' bater. None quando nao se aplica ou ja bateu."""
    if getattr(f, "lado", None) != "mais" or f.feito is None or f.feito > f.linha:
        return None
    return int(f.linha) + 1 - f.feito


def _nao_jogou(foto):
    res = Res("anulada")
    res.nota, res.foto = "não jogou", foto
    return res


NBA = [  # (mercado, colunas somadas)
    (r"^pts-reb.*ast", ("PTS", "REB", "AST")), (r"^pts-ast", ("PTS", "AST")), (r"^pts-reb", ("PTS", "REB")),
    (r"^reb\.?-ast", ("REB", "AST")), (r"^pontos \(", ("PTS",)), (r"^rebotes \(", ("REB",)),
    (r"^assist[êe]ncias \(", ("AST",)), (r"^3pt conseguidos", ("3PT",)),
    (r"^tentativas de arremessos de 2 pontos \(", ("2PA",)), (r"^tentativas de arremessos de 3 pontos \(", ("3PA",)),
    (r"^roubos \(", ("STL",)), (r"^bloqueios \(", ("BLK",)), (r"^bloq\.-roubos", ("BLK", "STL")), (r"^turnovers \(", ("TO",)),
]


def colunas_nba(mercado):
    merc = mercado.lower().replace(" mais de/menos de", "")
    return next((c for r, c in NBA if re.match(r, merc if "(" in merc else merc + " (")), None)


def _num(v):
    return int(str(v).split("-")[0])


def _coluna(st, c):
    """O numero da coluna. As tentativas saem do 'feitos-tentados': 2PA e tudo o que foi tentado menos os de 3."""
    if c in ("2PA", "3PA"):
        fg, tres = (int(str(st[x]).split("-")[1]) for x in ("FG", "3PT"))
        return tres if c == "3PA" else fg - tres
    return _num(st[c])


def jogador_nba(escolha):
    m = re.match(r"(.+?) \([A-Z]{2,4}\) (?:mais|menos) ", escolha)
    return m.group(1) if m else None


def _no_quarto(resumo, a, st, cols, quarto):
    """O que o jogador fez so naquele quarto, contado lance a lance. None quando os lances nao fecham com os numeros do jogo dele."""
    ident, lances = a["athlete"]["id"], resumo.get("plays", [])
    quem = lambda p, i: len(p.get("participants", [])) > i and p["participants"][i]["athlete"]["id"] == ident
    conta = {"PTS": lambda p: p["scoreValue"] if p["scoringPlay"] and quem(p, 0) else 0,
             "REB": lambda p: int("rebound" in p["text"] and quem(p, 0)),
             "AST": lambda p: int(p["scoringPlay"] and "assists)" in p["text"] and quem(p, 1))}
    if any(c not in conta or sum(map(conta[c], lances)) != _num(st[c]) for c in cols):
        return None
    dele = [p for p in lances if p["period"]["number"] == quarto]
    if not a.get("starter") and not any(quem(p, i) for p in dele for i in (0, 1)):
        return None  # pode nem ter entrado nesse quarto: cada casa trata de um jeito
    return sum(conta[c](p) for c in cols for p in dele)


def _perna_nba(perna, resumo):
    situ = resumo.get("header", {}).get("competitions", [{}])[0].get("status", {})
    passou = lambda q: bool(situ["type"].get("completed") or (situ.get("period") or 0) > q
                            or (situ.get("period") == q and situ["type"]["name"] in ("STATUS_END_PERIOD", "STATUS_HALFTIME")))
    if perna["mercado"].lower() == "1º tempo - 1x2":
        meio = [(c["team"]["displayName"], sum(int(x["displayValue"]) for x in c["linescores"][:2])) for c in resumo["header"]["competitions"][0]["competitors"]]
        if perna["escolha"].lower() in ("empate", "x"):
            return _res("green" if meio[0][1] == meio[1][1] else "red", passou(2))
        v = [(n, meio[1 - i][1]) for i, (t, n) in enumerate(meio) if mesmo_nome(perna["escolha"], t)]
        return _res("green" if v[0][0] > v[0][1] else "red", passou(2)) if len(v) == 1 else None
    if perna["mercado"].startswith(("Vencedor (incluindo", "Vencedor do jogo")):  # o segundo e da Jogada7
        v = [c for c in resumo["header"]["competitions"][0]["competitors"]
             if mesmo_nome(perna["escolha"], c["team"]["displayName"])]
        return ("green" if v[0].get("winner") else "red") if len(v) == 1 else None
    if re.match(r"^Total\s+\(incluindo", perna["mercado"]) and linha(perna["escolha"]):
        return bateu(sum(int(c["score"]) for c in resumo["header"]["competitions"][0]["competitors"]), linha(perna["escolha"]))
    m = re.match(r"^(.+) Pontos Totais \(incluindo", perna["mercado"])
    if m and linha(perna["escolha"]):
        lado = {"1": "home", "2": "away"}.get(m[1])
        pts = [int(c["score"]) for c in resumo["header"]["competitions"][0]["competitors"]
               if (c.get("homeAway") == lado if lado else mesmo_nome(m.group(1), c["team"]["displayName"]))]
        return bateu(pts[0], linha(perna["escolha"])) if len(pts) == 1 else None
    quarto = re.match(r"^([1-4])º quarto - (.+)$", perna["mercado"], re.I)
    cols, lin, nome = colunas_nba(quarto[2] if quarto else perna["mercado"]), linha(perna["escolha"]), jogador_nba(perna["escolha"])
    duplo = re.match(r"^para fazer um duplo duplo\b", perna["mercado"], re.I) and re.fullmatch(r"(.+?) \([A-Z]{2,4}\)", perna["escolha"])
    if duplo:
        nome = duplo[1]
    elif not (cols and lin and nome):
        return None
    achados = []
    for t in resumo.get("boxscore", {}).get("players", []):
        est = t["statistics"][0]
        achados += [(est["names"], a) for a in est["athletes"] if mesmo_nome(nome, a["athlete"]["displayName"])]
    if not achados and len(resumo.get("boxscore", {}).get("players", [])) == 2:  # lesionado nem entra na lista do jogo
        fora = [i["athlete"] for t in resumo.get("injuries", []) for i in t.get("injuries", []) if mesmo_nome(nome, i["athlete"]["displayName"])]
        if len(fora) == 1:
            return _nao_jogou((fora[0].get("headshot") or {}).get("href"))
    if len(achados) != 1:
        return None
    nomes, a = achados[0]
    foto = (a["athlete"].get("headshot") or {}).get("href")
    if a.get("didNotPlay") or not a.get("stats"):
        return _nao_jogou(foto)
    st = dict(zip(nomes, a["stats"]))
    if duplo:
        dez = sum(_num(st[c]) >= 10 for c in ("PTS", "REB", "AST", "STL", "BLK"))
        res = _res("green" if dez >= 2 else "red", dez >= 2)
        res.foto = foto
        return res
    feito = _no_quarto(resumo, a, st, cols, int(quarto[1])) if quarto else sum(_coluna(st, c) for c in cols)
    if feito is None:
        return None
    res = bateu(feito, lin)
    res.certo = res.certo or bool(quarto and passou(int(quarto[1])))
    res.foto = foto
    return res


def _perna_futebol(perna, resumo, vivo=False):
    merc, esc = re.sub(r"\s*\((?:incluindo|incl\.?) [^)]*\)", "", perna["mercado"], flags=re.I).strip(), perna["escolha"]  # com prorrogacao o bot pergunta
    baixo, lin = merc.lower(), linha(esc)
    comp = resumo["header"]["competitions"][0]
    if not vivo and comp["status"]["type"]["name"] != "STATUS_FULL_TIME":
        return None  # prorrogacao, penaltis, adiado: melhor perguntar
    meio = not vivo or comp["status"]["type"]["name"] in ("STATUS_HALFTIME", "STATUS_SECOND_HALF", "STATUS_FULL_TIME")  # o 1º tempo acabou
    times = [(c["team"]["displayName"], int(c["score"])) for c in comp["competitors"]]
    gols = sum(g for _, g in times)

    def estat(nome):
        saida = {}
        for t in resumo.get("boxscore", {}).get("teams", []):
            v = next((s["displayValue"] for s in t.get("statistics", []) if s["name"] == nome), None)
            if v is None:
                return None
            saida[t["team"]["displayName"]] = int(float(v))
        if len(saida) != 2 or (nome in ("totalShots", "shotsOnTarget", "foulsCommitted") and not sum(saida.values())):
            return None  # tudo zerado: a liga nao tem essa estatistica
        return saida

    def do_time(tab, nome):
        if nome in ("1", "2"):  # algumas casas escrevem 1 e 2 no lugar do mandante e do visitante
            nome = next((c["team"]["displayName"] for c in comp["competitors"] if c.get("homeAway") == ("home" if nome == "1" else "away")), "")
        x = [v for k, v in tab if mesmo_nome(nome, k)]
        return x[0] if len(x) == 1 else None

    m = re.match(r"^([12])º tempo - (total de gols|handicap|ambas equipes marcam|resultado exato)$", baixo)
    if m:  # a mesma conta do jogo inteiro, so com os gols daquele tempo
        n, tempos = int(m[1]) - 1, [[int(x["displayValue"]) for x in c.get("linescores", [])] for c in comp["competitors"]]
        if any(len(t) not in ((1, 2) if vivo else (2,)) or len(t) <= n or sum(t) != g for t, (_, g) in zip(tempos, times)):
            return None
        so = dict(comp, competitors=[dict(c, score=str(t[n])) for c, t in zip(comp["competitors"], tempos)])
        res = _perna_futebol({"mercado": m[2].replace("resultado exato", "resultado correto"), "escolha": esc}, {"header": {"competitions": [so]}}, vivo)
        if res is not None:
            res = res if isinstance(res, Res) else Res(res)
            res.certo, res.gol = res.certo or (n == 0 and meio), True
        return res
    if baixo == "primeiro gol":
        fizeram = [k for k, (_, g) in enumerate(times) if g]
        if len(fizeram) == 2:  # os dois marcaram: so da para saber quando um deles passou o 1º tempo sem gol
            antes = [k for k, c in enumerate(comp["competitors"]) if c.get("linescores") and int(c["linescores"][0]["displayValue"])]
            if len(antes) != 1:
                return None
            fizeram = antes
        if not fizeram:
            return _res("green" if esc.lower().startswith("nenhum") else "red", False)
        if esc.lower().startswith("nenhum"):
            return _res("red", True, True)
        meu = do_time([(n, k + 1) for k, (n, _) in enumerate(times)], esc)
        return None if meu is None else _res("green" if meu - 1 == fizeram[0] else "red", True, True)
    if baixo == "vencedor do encontro":
        if esc.lower() == "empate":
            return "green" if times[0][1] == times[1][1] else "red"
        v = do_time(times, esc)
        return None if v is None else ("green" if v * 2 > gols else "red")
    if baixo == "empate devolve aposta" or baixo == "handicap":
        m = re.match(r"^(.+?) \(([+-]?\d+(?:[.,]\d+)?)\)$", esc)
        nome, h = (esc, 0) if baixo != "handicap" else (m[1], float(m[2].replace(",", "."))) if m else ("", 0)
        v = do_time(times, nome)
        if v is None or h * 2 % 1:  # linha de 0,25: pode ganhar ou perder so metade
            return None
        saldo = 2 * v - gols + h
        return "anulada" if saldo == 0 else "green" if saldo > 0 else "red"
    if baixo == "total de gols" and lin:
        return bateu(gols, lin, True)
    if baixo == "ambas equipes marcam" and esc.lower() in ("sim", "não"):
        os_dois = all(g for _, g in times)
        return _res("green" if os_dois == (esc.lower() == "sim") else "red", os_dois, True)
    ambos = re.match(r"^ambos os tempos mais de (\d+[.,]\d+)$", baixo)
    if (ambos and esc.lower() in ("sim", "não")) or baixo == "1º tempo - 1x2":
        tempos = [[int(x["displayValue"]) for x in c.get("linescores", [])] for c in comp["competitors"]]
        if any(len(t) not in ((1, 2) if vivo else (2,)) or sum(t) != g for t, (_, g) in zip(tempos, times)):
            return None  # falta um tempo, ou a soma nao fecha com o placar
        if ambos:
            passaram = [a + b > float(ambos[1].replace(",", ".")) for a, b in zip(*tempos)]
            passou = len(passaram) == 2 and all(passaram)
            return _res("green" if passou == (esc.lower() == "sim") else "red", passou or (meio and not passaram[0]), True)
        a, b = tempos[0][0], tempos[1][0]
        if esc.lower() in ("empate", "x"):
            return _res("green" if a == b else "red", meio, True)
        meu, outro = do_time([(times[0][0], a), (times[1][0], b)], esc), do_time([(times[0][0], b), (times[1][0], a)], esc)
        return None if meu is None else _res("green" if meu > outro else "red", meio, True)
    if baixo == "resultado correto" and re.fullmatch(r"\d+:\d+", esc):
        casa = next(c for c in comp["competitors"] if c["homeAway"] == "home")
        fora = next(c for c in comp["competitors"] if c["homeAway"] == "away")
        quer = [int(x) for x in esc.split(":")]
        return _res("green" if quer == [int(casa["score"]), int(fora["score"])] else "red",
                    int(casa["score"]) > quer[0] or int(fora["score"]) > quer[1], True)
    if baixo.startswith("1º tempo - ") and "escanteio" in baixo:
        # a pagina do jogo narra cada escanteio, com o tempo e o time
        lances = [k for k in resumo.get("commentary", []) if ((k.get("play") or {}).get("type") or {}).get("type") == "corner-awarded"]
        if vivo and not resumo.get("commentary"):
            return None  # sem narracao nao da para saber em que tempo foi
        total = estat("wonCorners")
        if not vivo and (not total or sum(total.values()) != len(lances)):
            return None  # a narracao nao fecha com o total
        lances = sorted((k for k in lances if k["play"]["period"]["number"] == 1), key=lambda k: k["sequence"])
        if baixo == "1º tempo - total de escanteios" and lin:
            res = bateu(len(lances), lin)
            res.certo = res.certo or meio
            return res
        if re.fullmatch(r"1º tempo - primeiro escanteios?", baixo):
            if not lances:
                return _res("green" if esc.lower().startswith("nenhum") else "red", meio)
            dele = [mesmo_nome(n, re.sub(r"^Corner, (.+?)\. .*$", r"\1", lances[0]["text"])) for n in (times[0][0], times[1][0])]
            meu = [mesmo_nome(esc, n) for n in (times[0][0], times[1][0])]
            if sum(dele) != 1 or (sum(meu) != 1 and not esc.lower().startswith("nenhum")):
                return None
            return _res("green" if dele == meu else "red", True)
        return None
    if baixo in ("total de escanteios", "total cartões") and lin:
        if "escanteios" in baixo:
            t = estat("wonCorners")
            return bateu(sum(t.values()), lin) if t else None
        am, ver = estat("yellowCards"), estat("redCards")
        if not am or not ver or sum(ver.values()):
            return None  # com vermelho cada casa conta de um jeito
        return bateu(sum(am.values()), lin)
    m = re.match(r"^(?!\dº)(.+) - total de (gols|escanteios)$", baixo)
    if m and lin:
        tab = times if m.group(2) == "gols" else list((estat("wonCorners") or {}).items())
        v = do_time(tab, m.group(1))
        return None if v is None else bateu(v, lin, m.group(2) == "gols")

    if baixo == "total de faltas" and lin:
        t = estat("foulsCommitted")
        return bateu(sum(t.values()), lin) if t else None
    m = re.match(r"^(?!\dº)(.+?) total de faltas$", baixo)
    if m and lin:
        v = do_time(list((estat("foulsCommitted") or {}).items()), m[1])
        return None if v is None else bateu(v, lin)
    chutes = lambda a_gol: estat("shotsOnTarget" if a_gol else "totalShots")
    m = re.match(r"^(?:totais|total de) chutes( a gol)?$", baixo)
    if m and lin:
        t = chutes(m[1])
        return bateu(sum(t.values()), lin) if t else None
    m = re.match(r"^1x2 (?:totais |total de )?chutes( a gol)?$", baixo)
    if m:
        t = chutes(m[1])
        if not t:
            return None
        if esc.lower() in ("empate", "x"):
            return "green" if len(set(t.values())) == 1 else "red"
        v = do_time(list(t.items()), esc)
        return None if v is None else "green" if v * 2 > sum(t.values()) else "red"
    m = re.match(r"^total \(mais/menos\) chutes( a gol)? (.+)$", baixo)
    if m and lin:
        v = do_time(list((chutes(m[1]) or {}).items()), m[2])
        return None if v is None else bateu(v, lin)

    # mercados de jogador
    for regra, campos in ((r"^Marcador - (.+?) \(", ("totalGoals",)),
                          (r"^Jogador marcar ou dar assistência (.+)$", ("totalGoals", "goalAssists")),
                          (r"^Chutes a Gol - (.+?) \(", ("shotsOnTarget",)),
                          (r"^Jogador - (.+?) \(.*Total de Chutes$", ("totalShots",)),
                          (r"^Total de Defesas do Goleiro \((.+?)\)", ("saves",)),
                          (r"^Desarmes do jogador \((.+?)(?: \([^)]*\))?\)", ("totalTackles",))):
        m = re.match(regra, merc)
        if not m:
            continue
        if campos == ("totalGoals",):
            lin = ("mais", 0.5) if esc.lower().startswith("qualq") else None
        elenco = [(a, r) for r in resumo.get("rosters", []) for a in r.get("roster", [])]
        achados = [x for x in elenco if mesmo_nome(m.group(1), x[0]["athlete"]["displayName"])] or \
                  [x for x in elenco if quase_o_mesmo(m.group(1), x[0]["athlete"]["displayName"])]
        if not lin or len(achados) != 1:
            return None
        a, dele = achados[0]
        foto = (a["athlete"].get("headshot") or {}).get("href")
        if not a.get("starter") and not a.get("subbedIn"):
            return _nao_jogou(foto)
        st = {s["name"]: s.get("value") for s in a.get("stats", [])}
        if campos == ("totalTackles",):
            if not sum((estat("totalTackles") or {}).values()):
                return None  # a liga nao tem essa estatistica
            jogo = resumo["header"]["id"]
            try:
                ficha = _pagina(f"{NUCLEO}/events/{jogo}/competitions/{jogo}/competitors/{dele['team']['id']}/roster/{a['athlete']['id']}/statistics/0")
            except OSError as e:  # so esta aposta espera; o resto do cartao segue
                log.warning("desarmes falhou: %r", e)
                return None
            st = {s["name"]: s.get("value") for c in ficha["splits"]["categories"] for s in c["stats"]}
        if any(st.get(c) is None for c in campos):
            return None
        res = bateu(int(sum(st[c] for c in campos)), lin, "totalGoals" in campos)
        res.foto = foto
        return res
    return None


def _perna_viva(p, resumo, esporte):
    try:
        return _perna_nba(p, resumo) if esporte == 67 else _perna_futebol(p, resumo, True)
    except (KeyError, IndexError, TypeError, ValueError, OSError):  # no comeco do jogo faltam numeros
        return None


def apurar(aposta):
    """'green' | 'red' | 'anulada' | None (perguntar) | 'aguardar' (jogo nao acabou).
    Com o jogo rolando so responde o que ja nao muda, e o resultado vem com certo=True."""
    aberto = _abrir(aposta["jogo"], aposta["inicio"], aposta["esporte"])
    if not aberto:
        return None
    status, _, fontes = aberto
    acabou = status["type"]["completed"]
    if not acabou and status["type"]["state"] != "in":
        return "aguardar"
    resumo, esporte = fontes[0](), aposta["esporte"]
    if not acabou:
        rs = [_pela_reserva(p, fontes[1:], _perna_viva(p, resumo, esporte), esporte, True) for p in aposta["pernas"]]
        certos = [r for r in rs if getattr(r, "certo", False)]
        vermelhos = [r for r in certos if r == "red"]
        if vermelhos:
            return _res("red", True, all(r.gol for r in vermelhos))
        if rs and len(certos) == len(rs) and all(r == "green" for r in rs):
            return _res("green", True, any(r.gol for r in rs))
        return "aguardar"
    if not resumo["header"]["competitions"][0]["status"]["type"].get("completed"):
        return "aguardar"  # a pagina do jogo ainda e a de antes do fim: os numeros podem mudar
    fn = _perna_nba if esporte == 67 else _perna_futebol
    rs = [_pela_reserva(p, fontes[1:], fn(p, resumo), esporte, False) for p in aposta["pernas"]]
    if "red" in rs:
        return "red"
    if all(r == "green" for r in rs):
        return "green"
    return "anulada" if rs == ["anulada"] else None


def _tempo(status, esporte):
    n, nome = status.get("period") or 0, status["type"]["name"]
    if nome == "STATUS_HALFTIME":
        return "Intervalo"
    if esporte == 67:
        return f"{n}º quarto" if 1 <= n <= 4 else "Prorrogação" if n else ""
    return {1: "1º tempo", 2: "2º tempo"}.get(n, "Prorrogação" if n else "")


def situacao(jogo, inicio, esporte, apostas):
    """Como esta o jogo agora: fase ('vivo' | 'final'), tempo, times (nome, gols, escudo) e, por aposta, o que cada perna fez.
    None quando o jogo nao foi achado, nao comecou ou foi adiado."""
    aberto = _abrir(jogo, inicio, esporte)
    if not aberto:
        return None
    status, cs, fontes = aberto
    tipo = status["type"]
    fase = "final" if tipo["completed"] else "vivo" if tipo["state"] == "in" else None
    if not fase:
        return None
    a, b = re.split(r"\s+vs\.?\s+", jogo)
    if not mesmo_nome(a, cs[0]["team"]["displayName"]):
        cs = cs[::-1]
    resumo = fontes[0]()

    def perna(p):
        res = _perna_viva(p, resumo, esporte) if fase == "vivo" else _perna_nba(p, resumo) if esporte == 67 else _perna_futebol(p, resumo)
        return _pela_reserva(p, fontes[1:], res, esporte, fase == "vivo")
    return {"fase": fase, "tempo": _tempo(status, esporte) if fase == "vivo" else "",
            "relogio": status.get("displayClock") if fase == "vivo" and esporte == 67 and status["type"]["name"] == "STATUS_IN_PROGRESS" else None,
            "times": [[n, c.get("score"), c["team"].get("logo")] for n, c in zip((a, b), cs)],
            "pernas": [[perna(p) for p in ps] for ps in apostas]}


def titulo_perna(p):
    """(nome em destaque, detalhe): 'Austin Reaves', '+24,5 pontos'."""
    merc, esc = re.sub(r"\s*\((?:incluindo|incl)[^)]*\)", "", p["mercado"], flags=re.I).strip(), p["escolha"]
    merc = re.sub(r" mais de/menos de$", "", merc, flags=re.I)
    if nome := jogador_nba(esc):
        lado, n = linha(esc)
        return nome, f"{'+' if lado == 'mais' else '-'}{n:g} ".replace(".", ",") + merc.lower()
    if m := re.match(r"^(Marcador|Chutes a Gol|Jogador) - (.+?) \(", merc):
        return m[2], f"{'total de chutes' if m[1] == 'Jogador' else m[1].lower()} · {esc}"
    if m := re.match(r"^(?:Total de (Defesas) do Goleiro|(Desarmes) do jogador) \((.+?)(?: \([^)]*\))?\)", merc):
        return m[3], f"{(m[1] or m[2]).lower()} · {esc}"
    if m := re.match(r"^Jogador marcar ou dar assistência (.+)$", merc):
        return m[1], f"marcar ou dar assistência · {esc}"
    return (merc, esc) if esc.lower() in ("sim", "não") else (esc, merc)


# ---------- ultimos jogos (NBA) ----------

_ids = {}
_fichas = {}  # id do jogador -> (vale ate, ficha da ESPN)
_trava = threading.Lock()  # as casas sao lidas ao mesmo tempo: uma so consulta por jogador


def _ficha(nome):
    with _trava:
        if not _ids:
            novos = {}
            for t in baixar(f"{SITE}/basketball/nba/teams?limit=40")["sports"][0]["leagues"][0]["teams"]:
                for a in baixar(f"{SITE}/basketball/nba/teams/{t['team']['id']}/roster").get("athletes", []):
                    novos[a["displayName"]] = a["id"]
            _ids.update(novos)
        ids = [i for n, i in _ids.items() if mesmo_nome(nome, n)]
        if len(ids) != 1:
            return None
        velha = _fichas.get(ids[0])
        if not velha or time.time() > velha[0]:
            try:
                nova = baixar(f"https://site.web.api.espn.com/apis/common/v3/sports/basketball/nba/athletes/{ids[0]}/gamelog", 10)
                _fichas[ids[0]] = (time.time() + 3 * 3600, nova)
            except Exception:
                if not velha:
                    raise
                _fichas[ids[0]] = (time.time() + 600, velha[1])  # ESPN fora: segue com a ultima que deu certo
        return _fichas[ids[0]][1]


def _valores(p):
    """(numeros do jogador nos ultimos 20 jogos, do mais novo ao mais velho; linha da aposta) ou None. Só NBA."""
    if p["esporte"] != 67 or "NBA" not in p["liga"] or len(p["pernas"]) != 1:
        return None
    esc, merc = p["pernas"][0]["escolha"], p["pernas"][0]["mercado"]
    cols, lin, nome = colunas_nba(merc), linha(esc), jogador_nba(esc)
    if not (cols and lin and nome):
        return None
    g = _ficha(nome)
    if not g:
        return None
    rot, datas, jogos = g["labels"], g["events"], {}
    for temporada in g.get("seasonTypes", []):
        if "preseason" in temporada.get("displayName", "").lower():
            continue
        for cat in temporada.get("categories", []):
            for e in cat.get("events", []):
                if e.get("stats") and e["eventId"] in datas:
                    st = dict(zip(rot, e["stats"]))
                    jogos[datas[e["eventId"]]["gameDate"]] = sum(_coluna(st, c) for c in cols)
    return [jogos[d] for d in sorted(jogos, reverse=True)[:20]], lin


def taxa_recente(p):
    """Frequencia com que o jogador bateu a linha: media entre os ultimos 10 e os ultimos 20 jogos."""
    v = _valores(p)
    if not v or len(v[0]) < 10:
        return None
    oks = [bateu(x, v[1]) == "green" for x in v[0]]
    return (sum(oks[:10]) / 10 + sum(oks) / len(oks)) / 2


def ultimos_jogos(p):
    """Texto tipo 'passou de 24,5 em 9 de 10 (média 31,1)'."""
    v = _valores(p)
    if not v or len(v[0]) < 5:
        return None
    vals, lin = v[0][:10], v[1]
    ok = sum(bateu(v, lin) == "green" for v in vals)
    verbo = "passou de" if lin[0] == "mais" else "ficou abaixo de"
    media = f"{sum(vals) / len(vals):.1f}".replace(".", ",")
    return f"{verbo} {str(lin[1]).replace('.', ',')} em {ok} de {len(vals)} (média {media})"
