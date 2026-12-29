"""Coleta das super odds e calculo de valor (chance real, odd justa, recomendacao)."""
import gzip
import json
import logging
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

# casa: (site, api, codigo de integracao). Sem o codigo certo a API responde uma
# lista generica, que nao e a promocao daquela casa.
CASAS = {
    "BR365": ("https://br365.cyou", "https://br365.cyou/sports-native-api/api/v2", "24games2"),
    "99play": ("https://99play.io", "https://99play.io/sports-native-api/api/v2", "24games1"),
    "VelvetSpin": ("https://velvetspin.fun", "https://velvetspin.fun/sports-native-api-apuesterapido4/api/v2", "apuesterapido4"),
    "Betou": ("https://beetou.fun", "https://beetou.fun/sports-native-api/api/v2", "apuesterapido5"),
    "Betaro": ("https://betarobet.com", "https://sports.partnerzz.app/betaro/api/v2", "apuesterapido4"),
}


log = logging.getLogger("bot")


def baixar(url, timeout=30):
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0", "Accept": "application/json", "Accept-Encoding": "gzip"})
    for espera in (3, 8, None):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                corpo = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    corpo = gzip.decompress(corpo)
            return json.loads(corpo)
        except urllib.error.HTTPError as e:
            if e.code not in (429, 503) or espera is None:
                raise
            time.sleep(espera)  # site ocupado: espera e tenta de novo


def site(casa):
    return "https://jogada7.fun" if casa == "Jogada7" else CASAS[casa][0]


def link(casa, evento_id):
    return site(casa) + (f"/matches/{evento_id}" if casa == "Jogada7" else f"/sports#/event/{evento_id}")


COM_BILHETE = set(CASAS)  # casas em que /sports?reservationCode=... abre o bilhete montado
RESERVA = "https://sb2betslip-altenar2.biahosted.com"


def bilhete(casa, evento_id, odd_ids):
    """Pedido de reserva da super odd, como o cupom do site monta. None se ela acabou.
    Quem envia e o navegador de quem tocou em apostar; nao aposta nada, so devolve um codigo."""
    _, api, integ = CASAS[casa]
    dados = baixar(f"{api}/events/{evento_id}?integration={integ}")["data"]
    ev = dados["event"]
    s = next((s for s in dados.get("superOdds") or [] if sorted(l["oddId"] for l in s.get("legs") or []) == sorted(odd_ids)), None)
    if not s or s.get("exhausted") or ev.get("live"):
        return None
    # Procura pela odd, nao pelo marketId da super odd: os mercados de jogador vem agrupados com outro numero,
    # e com o numero errado a casa abre o bilhete travado.
    onde = {o["id"]: (m, o) for lista in (dados.get("betBuilderMarkets"), ev.get("markets")) for m in lista or [] for o in m.get("odds", [])}
    if any(l["oddId"] not in onde for l in s["legs"]):
        return None  # a casa tirou o mercado do ar

    def perna(l):
        m, o = onde[l["oddId"]]
        return {"odd": {"id": o["id"], "name": o.get("label") or l["selection"], "typeId": o.get("typeId", 0), "price": o.get("price", 0),
                        "oddStatus": 0, "isMB": False, "shouldUpdate": False},
                "market": {"id": m["id"], "name": l["market"], "typeId": m.get("typeId", 0), "isMB": False, "sportMarketId": 0,
                           "oddIds": [x["id"] for x in m["odds"]]}}
    pernas = [perna(l) for l in s["legs"]]
    sel = dict(pernas[0], status=0, isBanker=False, isEnabled=True,
               event={"id": ev["id"], "name": ev["name"], "sportId": ev["sportId"], "catId": ev.get("categoryId"), "champId": ev.get("championshipId"),
                      "startDate": ev["startDate"], "status": 0, "marketIds": [x["market"]["id"] for x in pernas],
                      "competitorIds": [c["id"] for c in ev.get("competitors") or []], "extraInfo": ""},
               competitors=[{"id": c["id"], "name": c["name"]} for c in ev.get("competitors") or []],
               championship={"id": ev.get("championshipId"), "name": ev.get("championship")},
               category={"id": ev.get("categoryId"), "name": ev.get("category")}, sport={"id": ev["sportId"], "typeId": ev.get("sportType"), "name": ""})
    sel["odd"] = dict(sel["odd"], price=s["price"], preBoostedPrice=s["basePrice"], boostInfo=s.get("boost"))
    if s.get("betBuilder"):
        sel["odd"].update(id=s["id"], name=" + ".join(l["selection"] for l in s["legs"]), isDBB=True, offers=[])
        for x in pernas:
            x["odd"]["isDBB"] = True
        sel.update(isBBMarketGroup=False, bbSelections=pernas)
    cupom = {"stakes": [], "selections": [sel], "betType": 0, "stakeAdjustment": {"type": 0, "value": 0}, "fullCoverData": {"type": 1, "label": None}}
    return {"culture": "pt-BR", "timezoneOffset": 180, "integration": integ, "deviceType": 1, "numFormat": "pt-BR", "countryCode": "BR",
            "betslip": json.dumps(cupom, ensure_ascii=False)}


_cache = {}  # (casa, item) -> (versao, vale ate, conteudo ja avaliado)
SEMPRE = 0   # jogo de hoje ou com Golden Boost: le de novo em toda rodada


def do_cache(k, versao, buscar):
    """Conteudo do item. buscar() devolve (conteudo, segundos que ele pode ser reaproveitado)."""
    velho = _cache.get(k)
    if velho and velho[0] == versao and time.time() < velho[1]:
        return velho[2]
    conteudo, validade = buscar()
    time.sleep(0.4)  # para nao pesar no site
    _cache[k] = (versao, time.time() + validade, conteudo)
    return conteudo


def super_odds(casa, cfg):
    """(super odds da casa ja avaliadas, jogos que nao deu para ler agora)."""
    _, api, integ = CASAS[casa]
    indice = baixar(f"{api}/promotions/boosts?integration={integ}")["data"]
    for k in [k for k in list(_cache) if k[0] == casa and k[1] not in indice]:
        del _cache[k]
    saida, falhou = [], set()
    for eid, qtd in indice.items():
        try:
            saida += do_cache((casa, eid), qtd, lambda: ler_evento(
                casa, baixar(f"{api}/events/{eid}?integration={integ}")["data"], cfg))
        except Exception as e:  # melhor pular do que avisar com odd velha
            log.warning("%s %s: %r", casa, eid, e)
            falhou.add(str(eid))
    return saida, falhou


def ler_evento(casa, dados, cfg):
    ev, saida, sos = dados["event"], [], dados.get("superOdds") or []
    for s in sos:
        if s.get("exhausted") or ev.get("live") or not s.get("legs") or not s.get("basePrice"):
            continue
        p = {
            "casa": casa, "evento_id": ev["id"], "jogo": ev["name"], "liga": ev.get("championship") or "",
            "inicio": ev["startDate"], "esporte": ev["sportId"],
            "selo": "Golden Boost" if (s.get("boost") or {}).get("property") == 3 else "Odd Turbinada",
            "odd": float(s["price"]), "odd_base": float(s["basePrice"]),
            "pernas": [{"mercado": l["market"].strip(), "escolha": l["selection"].strip()} for l in s["legs"]],
            "odd_ids": [l["oddId"] for l in s["legs"]],
            "usadas": s.get("count"), "maximo": (s.get("boost") or {}).get("betsLimit"),
        }
        times = re.split(r"\s+vs\.?\s+", p["jogo"])
        for x in p["pernas"]:  # algumas casas escrevem 1/X/2 no lugar do time
            if re.search(r"^vencedor|1x2$", x["mercado"], re.I) and len(times) == 2:
                x["escolha"] = {"1": times[0], "2": times[1], "X": "Empate"}.get(x["escolha"], x["escolha"])
        if p["odd"] > p["odd_base"]:
            saida.append(avaliar(p, ev.get("markets") or [], cfg))
    falta = datetime.fromisoformat(ev["startDate"].replace("Z", "+00:00")) - datetime.now(timezone.utc)
    perto = falta < timedelta(hours=24) or any((s.get("boost") or {}).get("property") == 3 for s in sos)
    return saida, SEMPRE if perto else cfg["atualizar_jogo_distante_minutos"] * 60


def chave(p):
    """O codigo da odd e igual em todas as casas; o nome da casa no fim separa os cartoes: jogo:odds@casa."""
    return f"{p['evento_id']}:{','.join(map(str, sorted(p['odd_ids'])))}@{p['casa']}"


# ---------- chance real ----------

def sem_margem(odds, i):
    """Chance da opcao i sem a margem da casa. Usa o menor de dois metodos (cautela)."""
    inv = [1 / o for o in odds]
    soma = sum(inv)
    if soma <= 1:
        return None
    lo, hi = 1.0, 20.0
    for _ in range(60):  # metodo da potencia: acha k tal que soma(inv^k) = 1
        k = (lo + hi) / 2
        if sum(x ** k for x in inv) > 1:
            lo = k
        else:
            hi = k
    return min(inv[i] / soma, inv[i] ** lo)


def _lado_oposto(rotulo):
    trocas = {"mais": "menos", "menos": "mais", "sim": "não", "não": "sim"}
    novo, n = re.subn(r"\b(mais|menos|sim|não)\b", lambda m: trocas[m.group(1)], rotulo.lower())
    return novo if n == 1 else None


def _opcoes(m):
    return [o for o in m.get("odds", []) if (o.get("price") or 0) > 1]


# Mercados em que as opcoes sao excludentes e cobrem todos os resultados.
_FECHADOS = re.compile(r"^(vencedor|resultado correto|intervalo/final|1x2 e ambas|tempo com mais|"
                       r"[12]º tempo - (1x2( e (ambas|total).*)?|resultado exato)$|"
                       r".*primeiro escanteio|1º escanteio|.*último escanteio|.*primeiro gol)", re.I)

# Jogador da NBA: a "escada" (so tem 'mais') -> mercado principal (tem 'mais' e 'menos').
_ESCADA = {18630: 774, 18626: 770, 18627: 771, 18625: 768, 18628: 772, 18629: 773,
           18641: 25050, 18642: 30070, 18643: 30071, 18644: 30072, 18645: 30073, 18646: 30078}


def _pela_linha_principal(mercs, escada, alvo):
    """Mede a margem na linha principal do mesmo jogador e aplica na linha turbinada."""
    corte = re.compile(r"\bmais \d", re.I).search(alvo["label"])
    principal = next((m for m in mercs if m.get("typeId") == _ESCADA[escada["typeId"]]), None)
    if not corte or not principal:
        return None
    prefixo = alvo["label"][:corte.start()].lower()
    for mais in _opcoes(principal):
        rot = mais["label"].lower()
        if not rot.startswith(prefixo + "mais"):
            continue
        menos = [o for o in _opcoes(principal) if o["label"].lower() == _lado_oposto(rot)]
        if len(menos) != 1:
            return None
        justa = sem_margem([mais["price"], menos[0]["price"]], 0)
        if not justa:
            return None
        igual = next((o for o in _opcoes(escada) if o["label"].lower() == rot), mais)
        margem = max(1.0, (1 / igual["price"]) / justa)  # margem da propria escada
        return (1 / alvo["price"]) / margem if margem < 1.25 else None
    return None


def chance_mercado(mercs, odd_id):
    """Tira a margem da casa usando os outros lados do mesmo mercado."""
    for m in mercs:
        opcoes = _opcoes(m)
        alvo = next((o for o in opcoes if o["id"] == odd_id), None)
        if not alvo:
            continue
        oposto = _lado_oposto(alvo["label"])
        if oposto:
            par = [o for o in opcoes if o["label"].lower() == oposto]
            if len(par) == 1:
                return sem_margem([alvo["price"], par[0]["price"]], 0)
        if m.get("typeId") in _ESCADA:
            return _pela_linha_principal(mercs, m, alvo)
        if _FECHADOS.match(m["name"]) and len(opcoes) >= 2 and sum(1 / o["price"] for o in opcoes) < 1.6:
            return sem_margem([o["price"] for o in opcoes], opcoes.index(alvo))
        return None
    return None


def avaliar(p, mercs, cfg):
    """Preenche chance, odd justa, valor e recomendacao."""
    return classificar(p, chance_mercado(mercs, p["odd_ids"][0]) if len(p["odd_ids"]) == 1 else None, cfg)


def combinar(p, taxa, cfg):
    """Mistura a chance das odds com a frequencia recente do jogador, como o grupo de referencia faz.
    Peso medido em 28/12/2026 contra 11 alertas deles: com 0,25 a diferenca media cai de 3,6 para 1,8 ponto."""
    casa = p.setdefault("chance_casa", p["chance"])  # a mesma odd volta do cache: parte sempre da chance original
    p["taxa"] = taxa
    return classificar(p, casa + cfg["peso_historico"] * (taxa - casa), cfg, p["referencia"])


def classificar(p, chance, cfg, referencia=None):
    p["referencia"] = referencia or ("mercado" if chance else "estimada")
    if not chance:
        # Sem o outro lado nao da pra medir a margem: supomos uma, por perna.
        chance = (1 / p["odd_base"]) / (1 + cfg["margem_suposta_por_perna"]) ** len(p["pernas"])
    p["chance"], p["justa"], p["valor"] = chance, 1 / chance, p["odd"] * chance - 1
    if p["odd"] >= 2 * p["odd_base"]:
        # Ex.: favorito de 1,20 por 10,00. Isca com limite baixissimo de aposta: fica fora da estatistica.
        p["rec"] = "promo"
    elif chance < cfg["chance_minima"] or p["valor"] < cfg["valor_meia"]:
        p["rec"] = "nao"
    elif p["valor"] >= cfg["valor_cheia"] and p["referencia"] == "mercado":
        p["rec"] = "cheia"
    else:
        p["rec"] = "meia"
    return p
