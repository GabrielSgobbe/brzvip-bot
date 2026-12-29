"""Resultado das entradas e ultimos jogos do jogador, pela ESPN (gratis, sem chave).

Quando ha qualquer duvida devolve None, e o bot pergunta o resultado no Telegram.
"""
import re
import threading
import time
import unicodedata
from datetime import datetime, timedelta

from valor import baixar

SITE = "https://site.web.api.espn.com/apis/site/v2/sports"  # o site.api recusa servidores
LIGAS = {66: "soccer/all", 67: "basketball/nba"}
VAZIAS = {"fc", "cf", "sc", "ac", "cd", "ud", "afc", "de", "da", "do", "the", "jr", "ii", "iii"}
APELIDOS = {"utd": "united", "qpr": "queens park rangers", "wolves": "wolverhampton", "west brom": "west bromwich", "westham": "west ham",
            "stade brestois": "brest", "olympique lyonnais": "lyon", "inter milan": "internazionale"}  # como a casa escreve -> como a ESPN escreve


_paginas = {}  # endereco -> (hora, conteudo): varias entradas do mesmo jogo fazem uma consulta so


def _pagina(url):
    hora, dados = _paginas.get(url, (0, None))
    if time.time() - hora > 60:
        dados = baixar(url)
        for k in [k for k, v in _paginas.items() if time.time() - v[0] > 60]:
            del _paginas[k]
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


# ---------- leitura das pernas ----------

def linha(escolha):
    m = re.search(r"\b(mais|menos)\b(?: de)? (\d+(?:[.,]\d+)?)", escolha.lower())
    return (m.group(1), float(m.group(2).replace(",", "."))) if m else None


class Res(str):
    """'green' | 'red' | 'anulada', com o que o cartao do jogo mostra: numero feito, linha, foto do jogador e observacao."""
    feito = linha = foto = nota = None
    certo = False  # com o jogo rolando: ja nao pode mudar (o numero passou da linha, ou o tempo da aposta acabou)
    gol = False    # depende de gol, que o VAR pode anular


def _res(status, certo, gol=False):
    res = Res(status)
    res.certo, res.gol = certo, gol
    return res


def bateu(valor, lin, gol=False):
    lado, n = lin
    res = Res("anulada" if valor == n else "green" if (valor > n) == (lado == "mais") else "red")
    res.feito, res.linha, res.certo, res.gol = valor, n, valor > n, gol  # os numeros so sobem
    return res


def _nao_jogou(foto):
    res = Res("anulada")
    res.nota, res.foto = "não jogou", foto
    return res


NBA = [  # (mercado, colunas somadas)
    (r"^pts-reb.*ast", ("PTS", "REB", "AST")), (r"^pts-ast", ("PTS", "AST")), (r"^pts-reb", ("PTS", "REB")),
    (r"^reb\.?-ast", ("REB", "AST")), (r"^pontos \(", ("PTS",)), (r"^rebotes \(", ("REB",)),
    (r"^assist[êe]ncias \(", ("AST",)), (r"^3pt conseguidos", ("3PT",)),
    (r"^roubos \(", ("STL",)), (r"^bloqueios \(", ("BLK",)), (r"^bloq\.-roubos", ("BLK", "STL")), (r"^turnovers \(", ("TO",)),
]


def colunas_nba(mercado):
    return next((c for r, c in NBA if re.match(r, mercado.lower())), None)


def _num(v):
    return int(str(v).split("-")[0])


def jogador_nba(escolha):
    m = re.match(r"(.+?) \([A-Z]{2,4}\) (?:mais|menos) ", escolha)
    return m.group(1) if m else None


def _perna_nba(perna, resumo):
    if perna["mercado"].startswith("Vencedor (incluindo"):
        v = [c for c in resumo["header"]["competitions"][0]["competitors"]
             if mesmo_nome(perna["escolha"], c["team"]["displayName"])]
        return ("green" if v[0].get("winner") else "red") if len(v) == 1 else None
    m = re.match(r"^(.+) Pontos Totais \(incluindo", perna["mercado"])
    if m and linha(perna["escolha"]):
        pts = [int(c["score"]) for c in resumo["header"]["competitions"][0]["competitors"]
               if mesmo_nome(m.group(1), c["team"]["displayName"])]
        return bateu(pts[0], linha(perna["escolha"])) if len(pts) == 1 else None
    cols, lin, nome = colunas_nba(perna["mercado"]), linha(perna["escolha"]), jogador_nba(perna["escolha"])
    if not (cols and lin and nome):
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
    res = bateu(sum(_num(st[c]) for c in cols), lin)
    res.foto = foto
    return res


def _perna_futebol(perna, resumo, vivo=False):
    merc, esc = perna["mercado"], perna["escolha"]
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
        return saida if len(saida) == 2 else None

    def do_time(tab, nome):
        x = [v for k, v in tab if mesmo_nome(nome, k)]
        return x[0] if len(x) == 1 else None

    if baixo == "vencedor do encontro":
        if esc.lower() == "empate":
            return "green" if times[0][1] == times[1][1] else "red"
        v = do_time(times, esc)
        return None if v is None else ("green" if v * 2 > gols else "red")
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

    # mercados de jogador
    for regra, campos in ((r"^Marcador - (.+?) \(", ("totalGoals",)),
                          (r"^Jogador marcar ou dar assistência (.+)$", ("totalGoals", "goalAssists")),
                          (r"^Chutes a Gol - (.+?) \(", ("shotsOnTarget",)),
                          (r"^Jogador - (.+?) \(.*Total de Chutes$", ("totalShots",))):
        m = re.match(regra, merc)
        if not m:
            continue
        if campos == ("totalGoals",):
            lin = ("mais", 0.5) if esc.lower().startswith("qualq") else None
        achados = [a for r in resumo.get("rosters", []) for a in r.get("roster", [])
                   if mesmo_nome(m.group(1), a["athlete"]["displayName"])]
        if not lin or len(achados) != 1:
            return None
        a = achados[0]
        foto = (a["athlete"].get("headshot") or {}).get("href")
        if not a.get("starter") and not a.get("subbedIn"):
            return _nao_jogou(foto)
        st = {s["name"]: s.get("value") for s in a.get("stats", [])}
        if any(st.get(c) is None for c in campos):
            return None
        res = bateu(int(sum(st[c] for c in campos)), lin, "totalGoals" in campos)
        res.foto = foto
        return res
    return None


def _perna_viva(p, resumo, esporte):
    try:
        return _perna_nba(p, resumo) if esporte == 67 else _perna_futebol(p, resumo, True)
    except (KeyError, IndexError, TypeError, ValueError):  # no comeco do jogo faltam numeros
        return None


def apurar(aposta):
    """'green' | 'red' | 'anulada' | None (perguntar) | 'aguardar' (jogo nao acabou).
    Com o jogo rolando so responde o que ja nao muda, e o resultado vem com certo=True."""
    achado = achar_jogo(aposta["jogo"], aposta["inicio"], aposta["esporte"])
    if not achado:
        return None
    liga, ev = achado
    acabou = ev["status"]["type"]["completed"]
    if not acabou and ev["status"]["type"]["state"] != "in":
        return "aguardar"
    resumo = _pagina(f"{SITE}/{liga}/summary?event={ev['id']}")
    if not acabou:
        rs = [r for r in (_perna_viva(p, resumo, aposta["esporte"]) for p in aposta["pernas"])]
        certos = [r for r in rs if getattr(r, "certo", False)]
        vermelhos = [r for r in certos if r == "red"]
        if vermelhos:
            return _res("red", True, all(r.gol for r in vermelhos))
        if rs and len(certos) == len(rs) and all(r == "green" for r in rs):
            return _res("green", True, any(r.gol for r in rs))
        return "aguardar"
    if not resumo["header"]["competitions"][0]["status"]["type"].get("completed"):
        return "aguardar"  # a pagina do jogo ainda e a de antes do fim: os numeros podem mudar
    fn = _perna_nba if aposta["esporte"] == 67 else _perna_futebol
    rs = [fn(p, resumo) for p in aposta["pernas"]]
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
    achado = achar_jogo(jogo, inicio, esporte)
    if not achado:
        return None
    liga, ev = achado
    tipo = ev["status"]["type"]
    fase = "final" if tipo["completed"] else "vivo" if tipo["state"] == "in" else None
    if not fase:
        return None
    a, b = re.split(r"\s+vs\.?\s+", jogo)
    cs = ev["competitions"][0]["competitors"]
    if not mesmo_nome(a, cs[0]["team"]["displayName"]):
        cs = cs[::-1]
    resumo = _pagina(f"{SITE}/{liga}/summary?event={ev['id']}")

    def perna(p):
        if fase == "vivo":
            return _perna_viva(p, resumo, esporte)
        return _perna_nba(p, resumo) if esporte == 67 else _perna_futebol(p, resumo)
    return {"fase": fase, "tempo": _tempo(ev["status"], esporte) if fase == "vivo" else "",
            "times": [[n, c.get("score"), c["team"].get("logo")] for n, c in zip((a, b), cs)],
            "pernas": [[perna(p) for p in ps] for ps in apostas]}


def titulo_perna(p):
    """(nome em destaque, detalhe): 'Austin Reaves', '+24,5 pontos'."""
    merc, esc = re.sub(r"\s*\((?:incluindo|incl)[^)]*\)", "", p["mercado"], flags=re.I).strip(), p["escolha"]
    if nome := jogador_nba(esc):
        lado, n = linha(esc)
        return nome, f"{'+' if lado == 'mais' else '-'}{n:g} ".replace(".", ",") + merc.lower()
    if m := re.match(r"^(Marcador|Chutes a Gol|Jogador) - (.+?) \(", merc):
        return m[2], f"{'total de chutes' if m[1] == 'Jogador' else m[1].lower()} · {esc}"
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
                    jogos[datas[e["eventId"]]["gameDate"]] = sum(_num(st[c]) for c in cols)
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
