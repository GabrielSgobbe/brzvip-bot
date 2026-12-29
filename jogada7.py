"""Coleta da Jogada7, que usa um sistema diferente das outras casas."""
import json
import re
import time
import urllib.request
from datetime import datetime, timezone

import valor

API = "https://jogada7.fun/api"
ESPORTE = {"soccer": 66, "basketball": 67, "tennis": 68, "volleyball": 69, "ice_hockey": 70, "handball": 73}


def _codigo(s):
    c = s.get("canonical")
    if not c:
        return None
    linha = "" if c.get("line") is None else f"{c['line']:g}"
    return f"{c['market']}|{c['outcome']}|{linha}"


def _achar(mercados, codigo):
    """(mercado, selecao) do codigo 'c|btts|yes|', com a margem mais baixa se repetido."""
    achados = [(m, s) for m in mercados for s in m.get("selections", [])
               if _codigo(s) == codigo and (s.get("price") or 0) > 1]
    return min(achados, key=lambda x: sum(1 / s["price"] for s in x[0]["selections"] if s.get("price")), default=(None, None))


def _chance(m):
    """Chance sem margem de cada selecao do mercado."""
    sel = [s for s in m["selections"] if (s.get("price") or 0) > 1]
    if len(sel) < 2 or sum(1 / s["price"] for s in sel) > 1.6:
        return {}
    return {id(s): valor.sem_margem([x["price"] for x in sel], i) for i, s in enumerate(sel)}


def _placar_1x1(mercados):
    for m in mercados:
        if re.search(r"placar|resultado (exato|correto)", m["name"], re.I) and "tempo" not in m["name"].lower():
            for s in m["selections"]:
                if re.fullmatch(r"\s*1\s*[-:x]\s*1\s*", s["name"]):
                    return _chance(m).get(id(s))
    return None


def _texto(codigo, sel, merc, casa, fora):
    m, lado, linha = codigo.split("|")
    n = linha.replace(".", ",")
    total = {"over": f"Mais de {n}", "under": f"Menos de {n}"}.get(lado)
    if m == "btts":
        return "Ambas equipes marcam", "Sim" if lado == "yes" else "Não"
    if m == "total_goals" and total:
        return "Total de gols", total
    if m in ("team_total_home", "team_total_away") and total:
        return f"{casa if m.endswith('home') else fora} - Total de Gols", total
    if m == "1x2":
        return "Vencedor do encontro", {"home": casa, "away": fora}.get(lado, "Empate")
    return merc["name"], f"{sel['name']} {n}".strip()


def super_odds(cfg):
    """(super odds ja avaliadas, jogos que nao deu para ler agora)."""
    saida, falhou = [], set()
    boosts = valor.baixar(f"{API}/boosts")["boosts"]
    ids = {b["id"] for b in boosts}
    for k in [k for k in list(valor._cache) if k[0] == "Jogada7" and k[1] not in ids]:
        del valor._cache[k]
    for b in boosts:
        versao = (b["percent"], b.get("price"), b.get("fixedPrice"))  # a lista ja traz a odd: mudou, le de novo
        perto = b["endsAt"] / 1000 - time.time() < 86400
        try:
            p = valor.do_cache(("Jogada7", b["id"]), versao,
                               lambda: (_ler(b, cfg), 300 if perto else cfg["atualizar_jogo_distante_minutos"] * 60))
        except Exception as e:
            valor.log.warning("Jogada7 %s: %r", b["matchId"], e)
            falhou.add(str(b["matchId"]))
            continue
        if p:
            saida.append(p)
    return saida, falhou


def _ler(b, cfg):
    j = valor.baixar(f"{API}/matches/{b['matchId']}")
    if j["status"] != "scheduled" or j["sport"] not in ESPORTE:
        return None
    casa, fora = j["teams"]["home"]["name"], j["teams"]["away"]["name"]
    mercados = (j.get("odds") or {}).get("main") or []
    codigos = [k.split("|", 1)[1] for k in b["keys"]]
    pares = [_achar(mercados, c) for c in codigos]
    if any(m is None for m, _ in pares):
        return None
    base = b.get("price") or (pares[0][1]["price"] if len(pares) == 1 else None)
    if not base:
        return None
    chance = None
    if len(pares) == 1:
        chance = _chance(pares[0][0]).get(id(pares[0][1]))
    elif sorted(codigos) == ["btts|yes|", "total_goals|over|2.5"]:
        # Os dois marcam e nao sai mais de 2,5 so acontece no 1x1. Logo a conta e exata:
        ambos, um_a_um = _chance(pares[codigos.index("btts|yes|")][0]), _placar_1x1(mercados)
        sel = pares[codigos.index("btts|yes|")][1]
        if ambos.get(id(sel)) and um_a_um:
            chance = ambos[id(sel)] - um_a_um
    textos = [_texto(c, s, m, casa, fora) for c, (m, s) in zip(codigos, pares)]
    fim = datetime.fromtimestamp(b["endsAt"] / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    p = {
        "casa": "Jogada7", "evento_id": b["matchId"], "jogo": f"{casa} vs. {fora}", "liga": j.get("competition") or "",
        "inicio": min(re.sub(r"\.\d+Z$", "Z", j["start"]), fim), "esporte": ESPORTE[j["sport"]],
        "selo": f"Turbinada +{b['percent']}%", "limite": b.get("maxStake"),
        "odd": float(b.get("fixedPrice") or round(base * (1 + b["percent"] / 100), 2)), "odd_base": float(base),
        "pernas": [{"mercado": a, "escolha": e} for a, e in textos],
        "odd_ids": ["j7:" + c for c in codigos],
        "bilhete": {"matchId": b["matchId"], "keys": b["keys"], **({"superOdds": True} if b.get("kind") == "odds" else {})},
    }
    return valor.classificar(p, chance, cfg)


def link_bilhete(p):
    """Link do bilhete pronto, pelo 'compartilhar bilhete' do proprio site (nao precisa de login)."""
    req = urllib.request.Request(f"{API}/compartilhar", json.dumps({"kind": "simples", "groups": [p["bilhete"]]}).encode(),
                                 {"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return f"{valor.site('Jogada7')}/c/{json.load(r)['code']}"
