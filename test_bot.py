"""py -m unittest   (nao usa internet)"""
import base64
import contextlib
import hashlib
import hmac
import json
import re
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
from urllib.parse import urlencode

import app
import bot
import resultados as r
import valor

CFG = bot.CFG


def jogo_nba():
    def j(nome, stats, dnp=False):
        return {"athlete": {"displayName": nome}, "stats": stats, "didNotPlay": dnp}
    return {"boxscore": {"players": [{"statistics": [{"names": ["PTS", "REB", "AST", "3PT"], "athletes": [
        j("Donovan Mitchell", ["20", "4", "5", "3-9"]), j("Darius Garland", [], True)]}]}]}}


class Contas(unittest.TestCase):
    def test_sem_margem(self):
        self.assertAlmostEqual(valor.sem_margem([1.9, 1.9], 0), 0.5)
        self.assertLess(valor.sem_margem([1.2728, 3.2], 0), 1 / 1.2728)
        self.assertIsNone(valor.sem_margem([2.1, 2.1], 0))

    def test_linha_principal(self):
        def o(i, t, p):
            return {"id": i, "label": f"Zion — Zion (NOP) {t}", "price": p}
        ms = [{"id": 1, "typeId": 18628, "name": "Rebotes", "odds": [o(1, "mais 3,5", 1.2778), o(2, "mais 5,5", 2.1)]},
              {"id": 2, "typeId": 772, "name": "Rebotes M/M", "odds": [o(3, "mais 5,5", 2.0), o(4, "menos 5,5", 1.6061)]}]
        self.assertTrue(0.68 < valor.chance_mercado(ms, 1) < 0.74)

    def test_recomendacao(self):
        def av(odd, base, ids=(1,)):
            ms = [{"name": "Total", "odds": [{"id": 1, "label": "Mais de 1,5", "price": base},
                                             {"id": 2, "label": "Menos de 1,5", "price": 3.2}]}]
            return valor.avaliar({"odd": odd, "odd_base": base, "odd_ids": list(ids), "pernas": [{}] * len(ids)}, ms, CFG)["rec"]
        self.assertEqual(av(1.5, 1.2728), "cheia")
        self.assertEqual(av(1.45, 1.2728), "meia")
        self.assertEqual(av(1.3, 1.2728), "nao")
        self.assertEqual(av(10, 1.2), "promo")
        self.assertEqual(av(5.0, 4.5, (1, 2, 3)), "nao")

    def test_chance_com_historico(self):
        p = valor.classificar({"odd": 1.55, "odd_base": 1.4, "pernas": [{}]}, .64, CFG)
        self.assertEqual(p["rec"], "nao")
        for _ in range(2):  # a mesma odd volta do cache: nao pode somar duas vezes
            valor.combinar(p, .9, CFG)
            self.assertAlmostEqual(p["chance"], .705)
        self.assertEqual((p["rec"], p["referencia"], p["chance_casa"]), ("cheia", "mercado", .64))
        self.assertAlmostEqual(p["justa"], 1 / .705)
        e = valor.classificar({"odd": 1.6, "odd_base": 1.4, "pernas": [{}]}, None, CFG)
        self.assertEqual(valor.combinar(e, .9, CFG)["referencia"], "estimada")  # sem o outro lado, nunca vira entrada cheia
        self.assertNotEqual(e["rec"], "cheia")

    def test_taxa_recente(self):
        self.addCleanup(setattr, r, "_ficha", r._ficha)
        def ficha(n):
            return {"labels": ["REB"], "events": {str(i): {"gameDate": f"2026-12-{i:02}"} for i in range(1, n + 1)}, "seasonTypes": [
                {"displayName": "2026-27 Regular Season", "categories": [{"events": [{"eventId": str(i), "stats": ["5" if i > n - 9 else "1"]} for i in range(1, n + 1)]}]}]}
        p = {"esporte": 67, "liga": "NBA", "pernas": [{"mercado": "Rebotes (incluindo Prorrogação)", "escolha": "Saddiq Bey (NOP) mais 2,5"}]}
        r._ficha = lambda nome: ficha(20)
        self.assertAlmostEqual(r.taxa_recente(p), (.9 + .45) / 2)
        self.assertIn("em 9 de 10", r.ultimos_jogos(p))
        r._ficha = lambda nome: ficha(9)
        self.assertIsNone(r.taxa_recente(p))  # poucos jogos: nao mexe na chance
        self.assertIsNone(r.taxa_recente(dict(p, esporte=66)))


class Leitura(unittest.TestCase):
    def test_troca_com_a_mesma_quantidade(self):
        """O caso que atrasou: a casa trocou a odd e a quantidade do jogo continuou igual."""
        self.addCleanup(setattr, valor, "baixar", valor.baixar)
        self.addCleanup(setattr, valor.time, "sleep", valor.time.sleep)
        self.addCleanup(valor._cache.clear)
        valor.time.sleep = lambda s: None
        pedidos, odd = [], [1]
        def jogo(horas):
            return {"id": 5, "name": "A vs. B", "sportId": 66, "startDate": (bot.agora() + timedelta(hours=horas)).strftime("%Y-%m-%dT%H:%M:%SZ")}
        def baixar(url):
            pedidos.append(url)
            if "boosts" in url:
                return {"data": {"5": 1}}
            if odd[0] is None:
                raise OSError("503")
            return {"data": {"event": jogo(horas), "superOdds": [
                {"price": 1.6, "basePrice": 1.4, "count": 3, "boost": {"betsLimit": 2000}, "legs": [{"market": "M", "selection": "E", "oddId": odd[0]}]},
                {"price": 1.6, "basePrice": 1.4, "exhausted": True, "legs": [{"market": "M", "selection": "Z", "oddId": 99}]}]}}
        valor.baixar = baixar
        horas = 3
        self.assertEqual([p["odd_ids"] for p in valor.super_odds("BR365", CFG)[0]], [[1]])  # a esgotada nao entra
        odd[0] = 2
        self.assertEqual([p["odd_ids"] for p in valor.super_odds("BR365", CFG)[0]], [[2]])
        odd[0] = None
        self.assertEqual(valor.super_odds("BR365", CFG), ([], {"5"}))
        valor._cache.clear()
        horas, odd[0] = 72, 3  # jogo distante: nao le de novo a cada minuto
        valor.super_odds("BR365", CFG)
        n = len(pedidos)
        valor.super_odds("BR365", CFG)
        self.assertEqual(len(pedidos), n + 1)


class Resultados(unittest.TestCase):
    def test_nba(self):
        def p(m, e):
            return r._perna_nba({"mercado": m, "escolha": e}, jogo_nba())
        self.assertEqual(p("Pts-Ast (incluindo Prorrogação)", "Donovan Mitchell (CLE) mais 24,5"), "green")
        self.assertEqual(p("Pontos (incluindo Prorrogação)", "Donovan Mitchell (CLE) mais 24,5"), "red")
        self.assertEqual(p("3pt conseguidos (incluindo Prorrogação)", "Donovan Mitchell (CLE) mais 2,5"), "green")
        self.assertEqual(p("Pontos (incluindo Prorrogação)", "Darius Garland (CLE) mais 9,5"), "anulada")
        self.assertIsNone(p("Pontos (incluindo Prorrogação)", "Fulano Silva (CLE) mais 9,5"))
        jogo = jogo_nba()
        jogo["boxscore"]["players"] *= 2
        jogo["injuries"] = [{"injuries": [{"athlete": {"displayName": "LeBron James"}}]}]
        lesao = r._perna_nba({"mercado": "Pontos (incluindo Prorrogação)", "escolha": "LeBron James (PHI) mais 14,5"}, jogo)
        self.assertEqual((lesao, lesao.nota), ("anulada", "não jogou"))

    def test_nba_por_quarto_tempo_e_tocos(self):
        def lance(q, texto, *quem, pontos=0):
            return {"period": {"number": q}, "text": texto, "scoringPlay": bool(pontos), "scoreValue": pontos, "participants": [{"athlete": {"id": i}} for i in quem]}
        def jogo(periodo, nome="STATUS_IN_PROGRESS", ast="2"):
            cs = [{"team": {"displayName": n}, "score": "0", "linescores": [{"displayValue": x} for x in g]} for n, g in (("Oklahoma City Thunder", ("30", "28", "10")), ("Milwaukee Bucks", ("31", "20", "40")))]
            return {"header": {"competitions": [{"status": {"period": periodo, "type": {"name": nome, "completed": False}}, "competitors": cs}]},
                    "plays": [lance(1, "X makes layup (Caleb Wilson assists)", "9", "1", pontos=2), lance(1, "Caleb Wilson defensive rebound", "1"),
                              lance(2, "X makes layup (Caleb Wilson assists)", "9", "1", pontos=2)],
                    "boxscore": {"players": [{"statistics": [{"names": ["PTS", "REB", "AST", "BLK"], "athletes": [
                        {"athlete": {"displayName": "Caleb Wilson", "id": "1"}, "starter": True, "stats": ["0", "1", ast, "0"]}]}]}]}}
        def p(m, e, j):
            x = r._perna_nba({"mercado": m, "escolha": e}, j)
            return x and (str(x), x.certo, x.feito)
        ast, menos = "1º Quarto - Assistências Mais de/Menos de", "Caleb Wilson (CHI) menos 1,5"
        self.assertEqual(p(ast, menos, jogo(1)), ("green", False, 1))  # o quarto ainda nao acabou
        self.assertEqual([p(ast, menos, j)[1] for j in (jogo(1, "STATUS_END_PERIOD"), jogo(2))], [True, True])
        self.assertEqual(p(ast, "Caleb Wilson (CHI) mais 0,5", jogo(1)), ("green", True, 1))
        self.assertIsNone(p(ast, menos, jogo(2, ast="3")))  # os lances nao fecham com o total
        self.assertEqual(p("1º Quarto - Rebotes Mais de/Menos de", "Caleb Wilson (CHI) mais 1,5", jogo(2)), ("red", True, 1))
        self.assertEqual(p("Bloqueios Mais de/Menos de (incluindo Prorrogação)", "Caleb Wilson (CHI) menos 0,5", jogo(4)), ("green", False, 0))
        self.assertEqual([p("1º tempo - 1x2", "Oklahoma City Thunder", j) for j in (jogo(2), jogo(2, "STATUS_HALFTIME"), jogo(3))],
                         [("green", False, None), ("green", True, None), ("green", True, None)])
        self.assertEqual(r.titulo_perna({"mercado": ast, "escolha": menos}), ("Caleb Wilson", "-1,5 1º quarto - assistências"))

    def test_nba_duplo_duplo_total_e_tentativas(self):
        cs = [{"team": {"displayName": n}, "score": s, "homeAway": h} for n, s, h in (("Los Angeles Lakers", "110", "home"), ("New York Knicks", "101", "away"))]
        jogo = {"header": {"competitions": [{"status": {"type": {"name": "STATUS_FINAL", "completed": True}}, "competitors": cs}]},
                "boxscore": {"players": [{"statistics": [{"names": ["PTS", "FG", "3PT", "REB", "AST", "STL", "BLK"], "athletes": [
                    {"athlete": {"displayName": "Karl-Anthony Towns"}, "stats": ["22", "9-17", "2-6", "11", "3", "0", "1"]},
                    {"athlete": {"displayName": "Landry Shamet"}, "stats": ["22", "9-17", "2-6", "9", "3", "0", "1"]}]}]}]}}
        p = lambda m, e: r._perna_nba({"mercado": m + " (incluindo Prorrogação)", "escolha": e}, jogo)
        duplo, tenta = "Para fazer um Duplo Duplo", "Tentativas de Arremessos de {} Pontos Mais de/Menos de"
        for m, e, certo in ((duplo, "Karl-Anthony Towns (NYK)", "green"), (duplo, "Landry Shamet (NYK)", "red"), ("Total ", "Menos de 240,5", "green"),
                            ("1 Pontos Totais", "Mais de 105,5", "green"), ("2 Pontos Totais", "Mais de 105,5", "red"),
                            (tenta.format(3), "Landry Shamet (NYK) mais 5,5", "green"), (tenta.format(2), "Landry Shamet (NYK) mais 11,5", "red")):
            self.assertEqual(p(m, e), certo, (m, e))
        self.assertIsNone(p(duplo, "Fulano Silva (NYK)"))
        cs[0]["winner"], cs[1]["winner"] = True, False
        vence = lambda e: r._perna_nba({"mercado": "Vencedor do jogo", "escolha": e}, jogo)  # como a Jogada7 escreve
        self.assertEqual((vence("LA Lakers"), vence("New York Knicks")), ("green", "red"))
        self.assertTrue(r.mesmo_nome("Alexandre Sarr", "Alex Sarr") and r.mesmo_nome("Nicolas Claxton", "Nic Claxton"))

    def test_um_tempo_e_primeiro_gol(self):
        def p(m, e, casa=(1, 0), fora=(0, 2), nome="STATUS_FULL_TIME", vivo=False):
            cs = [{"team": {"displayName": n}, "homeAway": h, "score": str(sum(g)), "linescores": [{"displayValue": str(x)} for x in g]}
                  for n, h, g in (("Aston Villa", "home", casa), ("Liverpool", "away", fora))]
            return r._perna_futebol({"mercado": m, "escolha": e}, {"header": {"competitions": [{"status": {"type": {"name": nome}}, "competitors": cs}]}}, vivo)
        for m, e, certo in (("1º tempo - handicap", "2 (+0,5)", "red"), ("1º tempo - handicap", "1 (+0,5)", "green"), ("1º tempo - total de gols", "Mais de 1,5", "red"),
                            ("2º tempo - total de gols", "Mais de 1,5", "green"), ("1º tempo - resultado exato", "1:0", "green"),
                            ("1º tempo - ambas equipes marcam", "Sim", "red"), ("Primeiro gol", "1", "green"), ("Primeiro gol", "Liverpool", "red")):
            self.assertEqual(p(m, e), certo, (m, e))
        vivo = lambda nome, *a: p("1º tempo - handicap", "1 (+0,5)", *a, nome=nome, vivo=True).certo
        self.assertEqual([vivo("STATUS_FIRST_HALF", (0,), (0,)), vivo("STATUS_HALFTIME", (0,), (0,))], [False, True])
        self.assertIsNone(p("2º tempo - total de gols", "Mais de 1,5", (1,), (0,), "STATUS_HALFTIME", True))
        self.assertIsNone(p("Primeiro gol", "1", (1, 0), (1, 0)))  # os dois no 1º tempo: nao da para saber
        self.assertEqual([p("Primeiro gol", "Nenhum", (0, 0), (0, 0)), p("Primeiro gol", "1", (0, 0), (0, 0))], ["green", "red"])

    def test_quanto_falta(self):
        self.assertEqual([r.faltam(r.bateu(v, r.linha(e))) for v, e in ((19, "mais 24,5"), (24, "mais 24,5"), (25, "mais 24,5"), (5, "mais 5"), (0, "menos 0,5"))], [6, 1, None, 1, None])
        self.assertIsNone(r.faltam(None))

    def test_gols_por_tempo(self):
        def p(m, e, casa=(1, 0), fora=(0, 2), nome="STATUS_FULL_TIME"):
            cs = [{"team": {"displayName": n}, "score": str(sum(g)), "linescores": [{"displayValue": str(x)} for x in g]} for n, g in (("FC Porto", casa), ("C.D. Nacional", fora))]
            return r._perna_futebol({"mercado": m, "escolha": e}, {"header": {"competitions": [{"status": {"type": {"name": nome}}, "competitors": cs}]}})
        ambos, meio = "Ambos os tempos mais de 0,5", "1º tempo - 1x2"
        self.assertEqual([p(ambos, "Sim"), p(ambos, "Não"), p(ambos, "Sim", (0, 0))], ["green", "red", "red"])
        self.assertEqual([p(meio, "Porto"), p(meio, "Nacional Madeira"), p(meio, "Empate"), p(meio, "Empate", (0, 0))], ["green", "red", "red", "green"])
        self.assertIsNone(p(ambos, "Sim", (1,)))
        self.assertIsNone(p(ambos, "Sim", nome="STATUS_FINAL_PEN"))

    def test_decidido_com_o_jogo_rolando(self):
        def jogo(gols, tempo=1, nome="STATUS_FIRST_HALF", cantos=(), cartoes=0):
            cs = [{"team": {"displayName": n}, "score": str(sum(g)), "homeAway": h, "linescores": [{"displayValue": str(x)} for x in g]}
                  for n, g, h in (("FC Porto", gols[0], "home"), ("C.D. Nacional", gols[1], "away"))]
            est = [{"team": {"displayName": n}, "statistics": [{"name": "yellowCards", "displayValue": str(c)}, {"name": "redCards", "displayValue": "0"},
                    {"name": "wonCorners", "displayValue": str(len(cantos) if c else 0)}]} for n, c in (("FC Porto", cartoes), ("C.D. Nacional", 0))]
            return {"header": {"competitions": [{"status": {"period": tempo, "type": {"name": nome}}, "competitors": cs}]}, "boxscore": {"teams": est},
                    "commentary": [{"sequence": i, "text": f"Corner, {t}. Conceded by X.", "play": {"type": {"type": "corner-awarded"}, "period": {"number": n}}} for i, (t, n) in enumerate(cantos)]}
        def p(m, e, j):
            x = r._perna_futebol({"mercado": m, "escolha": e}, j, True)
            return (str(x), x.certo) if x is not None else None
        c4 = [("CD Nacional", 1)] + [("FC Porto", 1)] * 3
        um = jogo(((1,), (1,)), cantos=c4)
        self.assertEqual(p("1º tempo - total de escanteios", "Mais de 3,5", um), ("green", True))
        self.assertEqual(p("1º tempo - total de escanteios", "Mais de 4,5", um), ("red", False))  # ainda pode sair
        self.assertEqual(p("1º tempo - primeiro escanteios", "Porto", um), ("red", True))
        self.assertEqual(p("1º tempo - 1x2", "Porto", um)[1], False)
        self.assertEqual(p("Ambos os tempos mais de 0,5", "Sim", um)[1], False)
        self.assertEqual(p("Ambas equipes marcam", "Sim", um), ("green", True))
        self.assertEqual(p("Total de gols", "Menos de 1,5", um), ("red", True))
        self.assertEqual(p("Total de gols", "Menos de 2,5", um)[1], False)
        self.assertFalse(getattr(r._perna_futebol({"mercado": "Vencedor do encontro", "escolha": "Porto"}, um, True), "certo", False))
        meio = jogo(((1,), (1,)), nome="STATUS_HALFTIME", cantos=c4)
        self.assertEqual(p("1º tempo - 1x2", "Porto", meio), ("red", True))
        self.assertEqual(p("1º tempo - total de escanteios", "Mais de 4,5", meio), ("red", True))
        dois = jogo(((1, 1), (1, 0)), 2, "STATUS_SECOND_HALF", c4 + [("FC Porto", 2)])
        self.assertEqual(p("Ambos os tempos mais de 0,5", "Sim", dois), ("green", True))
        self.assertEqual(p("1º tempo - total de escanteios", "Menos de 4,5", dois), ("green", True))
        zero = jogo(((0,), (0,)), nome="STATUS_HALFTIME")
        self.assertEqual(p("Ambos os tempos mais de 0,5", "Sim", zero), ("red", True))
        ev = {"id": "1", "status": {"type": {"completed": False, "state": "in"}}}
        ap = lambda *ps: {"jogo": "A vs. B", "inicio": "", "esporte": 66, "pernas": [{"mercado": m, "escolha": e} for m, e in ps]}
        gol, canto, aberto = ("Ambas equipes marcam", "Sim"), ("1º tempo - total de escanteios", "Mais de 3,5"), ("Total de gols", "Mais de 2,5")
        with mock.patch.object(r, "achar_jogo", lambda *a: ("x", ev)), mock.patch.object(r, "_pagina", lambda u: um), mock.patch.object(r, "_livescore", lambda *a: None):
            self.assertEqual([r.apurar(ap(canto)), r.apurar(ap(canto)).gol, r.apurar(ap(gol, canto)).gol], ["green", False, True])
            self.assertEqual(r.apurar(ap(gol, aberto)), "aguardar")
            self.assertEqual(r.apurar(ap(aberto, ("Total de gols", "Menos de 1,5"))), "red")

    def test_chutes_defesas_desarmes_e_handicap(self):
        def time_(nome, lado, gols, ident, **est):
            return ({"team": {"displayName": nome, "id": ident}, "score": str(gols), "homeAway": lado},
                    {"team": {"displayName": nome}, "statistics": [{"name": k, "displayValue": str(v)} for k, v in est.items()]})
        def atleta(nome, i, **st):
            return {"athlete": {"displayName": nome, "id": i}, "starter": True, "stats": [{"name": k, "value": float(v)} for k, v in st.items()]}
        a, b = time_("Hull City", "home", 0, "306", totalShots=2, shotsOnTarget=1, foulsCommitted=13, totalTackles=12), time_("Leeds United", "away", 5, "357", totalShots=15, shotsOnTarget=8, foulsCommitted=4, totalTackles=9)
        jogo = {"header": {"id": "9", "competitions": [{"status": {"type": {"name": "STATUS_FULL_TIME"}}, "competitors": [a[0], b[0]]}]}, "boxscore": {"teams": [a[1], b[1]]},
                "rosters": [{"team": {"id": "357"}, "roster": [atleta("James Trafford", "1", saves=2), atleta("Ao Tanaka", "2", totalShots=2), atleta("Sandro Tonali", "3", totalShots=1)]}]}
        p = lambda m, e: r._perna_futebol({"mercado": m, "escolha": e}, jogo)
        for m, e, certo in (("Total (mais/menos) Chutes Hull", "Mais de 9,5", "red"), ("Total (mais/menos) Chutes 1", "Mais de 8,5", "red"),
                            ("Total (mais/menos) Chutes Leeds (incluindo Prorrogação)", "Mais de 14,5", "green"), ("Totais chutes", "Mais de 16,5", "green"),
                            ("1X2 Totais chutes", "Leeds", "green"), ("1X2 Totais chutes", "Empate", "red"), ("Total de Faltas", "Menos de 17,5", "green"),
                            ("Total de Defesas do Goleiro (James Trafford) (incl. Prorrogação)", "Mais de 1,5", "green"),
                            ("Jogador - Sandro Tolali (LEE) Total de Chutes", "Mais de 0,5", "green"),  # a casa errou uma letra
                            ("Handicap", "Hull (+5)", "anulada"), ("Handicap", "Leeds (-4,5)", "green"), ("Handicap", "Hull (+4,5)", "red"),
                            ("Hull Total de faltas", "Mais de 10,5", "green"), ("2 Total de faltas", "Mais de 10,5", "red"),
                            ("Totais chutes a Gol", "Menos de 12,5", "green"), ("1X2 Chutes a Gol", "Leeds", "green"),
                            ("Total (mais/menos) Chutes a gol Hull", "Mais de 1,5", "red"),
                            ("Empate devolve aposta", "Hull", "red"), ("2 - Total de Gols", "Mais de 4,5", "green")):
            self.assertEqual(p(m, e), certo, (m, e))
        self.assertIsNone(p("Handicap", "Hull (+4,75)"))
        ficha = {"splits": {"categories": [{"stats": [{"name": "totalTackles", "value": 2.0}]}]}}
        desarme = ("Desarmes do jogador (Ao Tanaka (LEE))", "Mais de 1,5")
        with mock.patch.object(r, "_pagina", lambda u: ficha):
            self.assertEqual((p(*desarme), p(*desarme).feito), ("green", 2))
        with mock.patch.object(r, "_pagina", side_effect=urllib.error.URLError("fora")):
            self.assertIsNone(p(*desarme))
        self.assertEqual(r.titulo_perna({"mercado": desarme[0], "escolha": desarme[1]}), ("Ao Tanaka", "desarmes · Mais de 1,5"))
        a[1]["statistics"][0]["displayValue"] = b[1]["statistics"][0]["displayValue"] = "0"
        self.assertIsNone(p("Totais chutes", "Menos de 16,5"))  # tudo zerado: a liga nao tem a estatistica

    def test_livescore_como_reserva(self):
        def jogo(eps, a="Hull City", gols=("0", "5"), hora=20261229193000):
            return {"Eid": "7", "Eps": eps, "Esd": hora, "Tr1": gols[0], "Tr2": gols[1], "Trh1": "0", "Trh2": "3", "T1": [{"Nm": a}], "T2": [{"Nm": "Leeds United"}]}
        est = {"Stat": [{"Tnb": n, "Shon": s, "Shof": 0, "Shbl": 0, "Fls": 9, "Cos": 3, "Ycs": 1, "Rcs": 0, "YRcs": 0} for n, s in ((1, 2), (2, 15))]}
        pernas = lambda *ps: [{"mercado": m, "escolha": e} for m, e in ps]
        def abrir(evs, espn, *ps):
            pag = lambda u: est if "/statistics/" in u else {"Stages": [{"Events": evs}]} if "livescore" in u else resumo
            ap = {"jogo": "Hull vs. Leeds", "inicio": "2026-12-29T19:30:00Z", "esporte": 66, "pernas": pernas(*ps)}
            with mock.patch.object(r, "achar_jogo", espn), mock.patch.object(r, "_pagina", pag):
                return r.apurar(ap), r.situacao(ap["jogo"], ap["inicio"], 66, [ap["pernas"]])
        def fora(*a):
            raise OSError("fora do ar")
        cs = [{"team": {"displayName": n}, "score": g, "homeAway": h} for n, g, h in (("Hull City", "0", "home"), ("Leeds United", "5", "away"))]
        def espn(nome, estado, acabou):
            st = {"period": 2, "type": {"name": nome, "state": estado, "completed": acabou}}
            comp = {"status": st, "competitors": cs}
            resumo.update({"header": {"id": "1", "competitions": [comp]}})
            return lambda *a: ("soccer/all", {"id": "1", "status": st, "competitions": [comp]})
        resumo, chutes, gols = {}, ("Totais chutes", "Mais de 16,5"), ("Total de gols", "Mais de 4,5")
        for fonte in (fora, lambda *a: None, espn("STATUS_SECOND_HALF", "in", False)):  # fora do ar, sem o jogo, atrasada
            res, sit = abrir([jogo("FT")], fonte, chutes, gols)
            self.assertEqual((res, sit["fase"], [t[1] for t in sit["times"]]), ("green", "final", ["0", "5"]))
        self.assertEqual(abrir([jogo("FT")], espn("STATUS_FULL_TIME", "post", True), chutes)[0], "green")  # a ESPN sem a estatistica
        self.assertEqual(abrir([jogo("FT", gols=("0", "4"))], espn("STATUS_SECOND_HALF", "in", False), ("Total de Faltas", "Menos de 30,5"))[0], "aguardar")  # placares diferentes
        self.assertEqual(abrir([], espn("STATUS_FULL_TIME", "post", True), gols)[0], "green")  # o LiveScore sem o jogo
        with self.assertRaises(OSError):
            abrir([], fora, gols)
        sem = lambda *a: None
        res, sit = abrir([jogo("58'")], sem, gols)
        self.assertEqual((res, res.certo, sit["tempo"]), ("green", True, "2º tempo"))
        self.assertEqual(abrir([jogo("58'")], sem, ("1º tempo - total de escanteios", "Menos de 4,5"))[0], "aguardar")  # sem narracao
        self.assertIsNone(abrir([jogo("AET")], sem, gols)[0])  # prorrogacao: pergunta
        for ev in (jogo("NS"), jogo("Postp."), jogo("FT", "Hull City U21"), jogo("FT", hora=20261229123000)):
            self.assertEqual(abrir([ev], sem, gols), (None, None))
        self.assertEqual([r._estado_ls(e)["period"] for e in ("45+2'", "46'", "90+3'", "HT")], [1, 2, 2, 1])

    def test_nomes(self):
        self.assertTrue(r.quase_o_mesmo("Sandro Tolali", "Sandro Tonali"))
        self.assertFalse(r.quase_o_mesmo("Jacob Murphy", "Josh Murphy"))
        self.assertTrue(r.mesmo_nome("Hull", "Hull City"))
        self.assertTrue(r.mesmo_nome("Famalicao", "FC Famalicão"))
        for casa, espn in (("Nacional Madeira", "C.D. Nacional"), ("Sheffield Utd", "Sheffield United"), ("QPR", "Queens Park Rangers"),
                           ("Wolves", "Wolverhampton Wanderers"), ("West Brom", "West Bromwich Albion"), ("WestHam", "West Ham United"),
                           ("Stade Brestois", "Brest"), ("Olympique Lyonnais", "Lyon"), ("Inter Milan", "Internazionale"),
                           ("LA Lakers", "Los Angeles Lakers"), ("NY Knicks", "New York Knicks"), ("Hearts", "Heart of Midlothian"),
                           ("AL Ittihad AL Sakandary", "Al-Ittihad Alexandria")):
            self.assertTrue(r.mesmo_nome(casa, espn), casa)
        self.assertFalse(r.mesmo_nome("Inter Milan", "AC Milan"))
        self.assertFalse(r.mesmo_nome("Manchester United", "Manchester City"))


class FalsoTelegram:
    def __init__(self):
        self.msgs = []

    def __call__(self, metodo, **d):
        self.msgs.append((metodo, d))
        return {"message_id": len(self.msgs)}


class TelegramComAbas(FalsoTelegram):
    def __call__(self, metodo, **d):
        super().__call__(metodo, **d)
        return [{"emoji": "💎", "custom_emoji_id": "d"}] if metodo == "getForumTopicIconStickers" else {"message_thread_id": 40 + len(self.msgs), "message_id": 1}


class Fluxo(unittest.TestCase):
    def setUp(self):
        self.addCleanup(setattr, bot.time, "sleep", bot.time.sleep)
        bot.time.sleep = lambda s: None
        self.addCleanup(bot.CFG.update, dict(bot.CFG))
        bot.CFG["cartao"] = False
        self.addCleanup(lambda: self.db.close())
        self.db, self.tg = bot.abrir_banco(":memory:"), FalsoTelegram()
        bot.gravar(self.db, "codigo", "abc123")

    def test_ativar_so_com_codigo(self):
        m = {"message": {"text": "/ativar errado", "chat": {"id": 7}}}
        bot.atender(self.db, self.tg, m)
        self.assertIsNone(bot.ler(self.db, "chat"))
        m["message"]["text"] = "/ativar abc123"
        bot.atender(self.db, self.tg, m)
        self.assertEqual(bot.ler(self.db, "chat"), "7")

    def test_rodada_e_placar(self):
        ini = (bot.agora() + timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
        p = {"casa": "BR365", "evento_id": 1, "jogo": "A vs. B", "liga": "X", "inicio": ini, "esporte": 66,
             "selo": "Golden Boost", "odd": 1.5, "odd_base": 1.27, "odd_ids": [9], "chance": .72, "justa": 1.39,
             "valor": .08, "referencia": "mercado", "rec": "cheia", "pernas": [{"mercado": "M", "escolha": "E"}]}
        bot.gravar(self.db, "chat", "7")
        bot.processar(self.db, self.tg, {"1:9": [p]})
        bot.processar(self.db, self.tg, {"1:9": [p]})
        self.assertEqual(len(self.tg.msgs), 1)  # nao repete alerta
        self.assertIn("br365.cyou/sports#/event/1", json.dumps(self.tg.msgs[0][1]["reply_markup"]))
        self.assertIn("A x B", self.tg.msgs[0][1]["text"])

        def clique(dado):
            bot.atender(self.db, self.tg, {"callback_query": {"id": "1", "data": dado, "from": {"id": 3},
                                                              "message": {"message_id": 5, "chat": {"id": 7}}}})
            return self.tg.msgs[-1][1].get("text")
        self.assertIn("salva", clique("salvar:1"))
        self.assertIn("ENTRADAS EM ABERTO", (clique("menu:abertas"), self.tg.msgs[-2][1]["text"])[1])
        clique("green:1")
        self.assertIn("A x B", (clique("menu:minhas"), self.tg.msgs[-2][1]["text"])[1])
        self.assertIn("+R$ 25,00", clique("minhas:"))
        self.assertLessEqual(len(clique("minhas:")), 200)
        self.assertIn("BR365: ✅ 1 green", self.tabela())
        self.assertIn("odd 1,50 · R$ 50,00 → <b>+R$ 25,00</b>", self.tabela())
        self.assertIn("LUCRO DA SEMANA", (clique("menu:semana"), self.tg.msgs[-2][1]["text"])[1])

    def tabela(self, tipo="lista"):
        """A legenda de hoje, com os jogos todos hoje (perto da meia-noite os +3h cairiam amanha)."""
        self.db.execute("UPDATE apostas SET inicio=?", (bot.agora().strftime("%Y-%m-%dT%H:%M:%SZ"),))
        return bot.tabela(self.db, tipo, bot.meia_noite())[1]

    def test_tabela_de_lucro(self):
        bot.gravar(self.db, "chat", 7)
        def ap(dia, hora, status, rec="cheia", selo="Golden Boost", stake=50, odd=1.5, msg=1):
            ini = datetime(2026, *dia, hora, 30).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            self.db.execute("INSERT INTO apostas(chave,criada,fechada,inicio,jogo,esporte,selo,pernas,casas,odd,chance,rec,stake,status,msg) "
                            "VALUES(?,?,'2027-01-09T00:00',?,'A vs. B',66,?,'[]','BR365',?,.6,?,?,?,?)", (str(self.db.total_changes), ini, ini, selo, odd, rec, stake, status, msg))
        ap((12, 29), 23, "green")                                            # acaba depois da meia-noite: conta no dia 29
        ap((12, 29), 15, "green", "nao")                                     # nao recomendada tambem entra
        ap((12, 29), 15, "red", "meia", "Turbinada +20%", 25)                # turbinada junto, no valor maximo
        ap((12, 29), 15, "red", "cheia", "Turbinada +20%", 20)               # limite da odd
        ap((12, 29), 15, "green", msg=None)                                  # nunca saiu no grupo
        ap((12, 31), 15, "green", "meia", stake=50, odd=1.6)
        ap((12, 31), 16, "pendente")
        c, _ = bot.tabela(self.db, "dia", datetime(2026, 12, 31))
        self.assertEqual(c["linhas"], [["DIA 31", 30], ["DIA 30", None], ["DIA 29", -20]])
        self.assertEqual((c["titulo"], c["valor"], c["valor2"], c["greens"], c["reds"]), ("LUCRO DO DIA 31/12", 30, 10, 3, 2))
        with mock.patch.object(bot, "meia_noite", lambda dias=0: datetime(2027, 1, 1) - timedelta(days=dias)):
            bot.publicar_do_dia(self.db, self.tg)
            t = [d["text"] for _, d in self.tg.msgs]
            self.assertEqual(["LUCRO DO DIA" in t[0], "PLACAR DO DIA" in t[1], "31/12 · quinta" in t[1], "Dezembro de 2026" in t[2]], [True] * 4)
            self.assertIn("1 ainda sem resultado", t[1])
            bot.publicar_do_dia(self.db, self.tg)
            bot.corrigir_tabelas(self.db, self.tg)
            self.assertEqual(len(self.tg.msgs), 3)                           # nao repete
            self.db.execute("UPDATE apostas SET status='green' WHERE status='pendente'")
            bot.corrigir_tabelas(self.db, self.tg)                           # resultado atrasado: corrige no lugar
            self.assertEqual([m for m, _ in self.tg.msgs[3:]], ["editMessageText"] * 3)
            self.assertIn("DIA 31: +R$ 55,00", str(self.tg.msgs[3:]))
        bot.CFG["cartao"] = True
        bot.editar(self.db, self.tg, {"msg": 2}, "x", [], escrita=True)      # a lista e texto mesmo com imagem ligada
        self.assertEqual(self.tg.msgs[-1][0], "editMessageText")
        ap((1, 2), 15, "red")
        self.db.execute("UPDATE apostas SET inicio=replace(inicio,'2026-01','2027-01')")
        c, _ = bot.tabela(self.db, "semana", datetime(2027, 1, 3))           # a semana atravessa o ano; o mes recomeca do zero
        self.assertEqual((len(c["linhas"]), c["linhas"][0][0], c["valor"], c["titulo2"], c["valor2"]), (6, "DOM 03/01", -15, "LUCRO DE JANEIRO", -50))
        import cartao
        for x in (c, dict(c, linhas=[[f"DIA {i}", i - 9.5] for i in range(31, 0, -1)], destaque=True), dict(c, linhas=c["linhas"][:1])):
            self.assertTrue(cartao.tabela(x, bot.reais).startswith(b"\x89PNG"))

    def test_botao_do_app(self):
        self.addCleanup(setattr, app, "url", None)
        app.url = "https://x.trycloudflare.com"
        bot.gravar(self.db, "chat", "7")
        bot.gravar(self.db, "bot", "meu_bot")
        for dado in ("minhas:", "menu:minhas"):
            bot.atender(self.db, self.tg, {"callback_query": {"id": "1", "data": dado, "from": {"id": 3}, "message": {"message_id": 5, "chat": {"id": 7}}}})
            self.assertEqual(self.tg.msgs[-1][1]["url"], "https://t.me/meu_bot?start=minhas")
        start = {"message": {"text": "/start minhas", "from": {"id": 3}, "chat": {"id": 3, "type": "private"}}}
        antes = len(self.tg.msgs)
        bot.atender(self.db, self.tg, start)  # quem nao e do grupo nao recebe nada
        self.assertEqual(len(self.tg.msgs), antes)
        bot.atender(self.db, self.tg, start, lambda q: q == 3)
        self.assertEqual(self.tg.msgs[-1][1]["reply_markup"]["inline_keyboard"][0][0]["web_app"]["url"], app.url)
        bot.endereco_novo(self.db, self.tg)
        self.assertEqual([m for m, _ in self.tg.msgs[-2:]], ["setChatMenuButton", "editMessageReplyMarkup"])

    def test_outras_turbinadas_separadas(self):
        ini = (bot.agora() + timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
        p = {"casa": "BR365", "evento_id": 1, "jogo": "A vs. B", "liga": "X", "inicio": ini, "esporte": 66, "selo": "S", "odd": 2.3,
             "odd_base": 2, "chance": .49, "justa": 2.04, "valor": .12, "referencia": "mercado", "rec": "cheia", "pernas": [{"mercado": "M", "escolha": "E"}]}
        for k, v in (("chat", 7), ("topico_valor", 5)):
            bot.gravar(self.db, k, v)
        self.tg = TelegramComAbas()
        for _ in range(2):  # a segunda vez nao muda nada
            bot.arrumar_topicos(self.db, self.tg)
        m = [m for m, _ in self.tg.msgs]
        self.assertEqual((m.count("createForumTopic"), m.count("editForumTopic"), m.count("closeForumTopic")), (4, 1, 5))
        self.assertEqual((m.count("unhideGeneralForumTopic"), m.count("reopenGeneralForumTopic")), (1, 1))  # so na geral as pessoas escrevem
        self.assertEqual([d["message_thread_id"] for x, d in self.tg.msgs if x == "closeForumTopic"][0], 5)
        self.assertEqual(next(d for x, d in self.tg.msgs if x == "editForumTopic"), {"chat_id": "7", "message_thread_id": 5, "name": "Odds de valor", "icon_custom_emoji_id": "d"})
        bot.gravar(self.db, "topico_arriscada", 88)
        bot.processar(self.db, self.tg, {"c": [p]})  # turbinada com chance baixa: nao sai
        self.assertNotIn("sendMessage", [m for m, _ in self.tg.msgs])
        bot.processar(self.db, self.tg, {"a": [dict(p, chance=.61)], "b": [dict(p, selo="Golden Boost")]})
        self.assertEqual([d["message_thread_id"] for m, d in self.tg.msgs if m == "sendMessage"], [88, 5])
        bot.fechar(self.db, 2, "red")
        self.assertIn("TOTAL ACUMULADO: -R$ 50,00", self.tabela())  # as turbinadas entram na conta

    def test_pergunta_no_privado(self):
        ini = (bot.agora() - timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.db.execute("INSERT INTO apostas(id,chave,criada,inicio,jogo,esporte,pernas,casas,odd,chance,rec,stake,msg) "
                        "VALUES(1,'9:1',?,?,'A vs. B',66,'[]','BR365',1.5,.7,'cheia',50,60)", (ini, ini))
        bot.gravar(self.db, "chat", 7)
        bot.gravar(self.db, "dono", 3)
        with mock.patch.object(r, "apurar", lambda a: None):
            bot.conferir(self.db, self.tg)
        self.assertEqual([d["chat_id"] for _, d in self.tg.msgs], [3])
        def clique(quem, onde, dado="red:1"):
            bot.atender(self.db, self.tg, {"callback_query": {"id": "1", "data": dado, "from": {"id": quem}, "message": {"message_id": 5, "chat": {"id": onde}}}})
            return self.db.execute("SELECT status FROM apostas").fetchone()[0]
        self.assertEqual(clique(4, 4), "pendente")  # outra pessoa, na conversa dela
        self.assertEqual(clique(3, 3), "red")
        self.assertEqual(self.tg.msgs[-2][1]["chat_id"], "3")

    def test_aviso_de_green_e_red(self):
        ini = (bot.agora() - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
        for i, (selo, msg) in enumerate((("Golden Boost", 50), ("Golden Boost", 51), ("Turbinada +20%", 52), ("Golden Boost", None), ("Golden Boost", 53)), 1):
            self.db.execute("INSERT INTO apostas(id,chave,criada,inicio,jogo,esporte,pernas,casas,odd,selo,rec,stake,msg,texto,botoes) "
                            "VALUES(?,?,?,?,'A vs. B',66,'[{\"mercado\":\"M\",\"escolha\":\"E\"}]','BR365',1.5,?,'cheia',50,?,'🔥 X 🔥\n\n💰 VALOR: 50\n\n⚡ Y','[]')",
                            (i, f"9:{i}", ini, ini, selo, msg))
        self.db.commit()
        for k, v in (("chat", 7), ("topico_valor", 5), ("topico_arriscada", 18), ("topico_resultados", 60)):
            bot.gravar(self.db, k, v)
        res = {1: "aguardar", 2: "aguardar", 3: "aguardar", 4: "green", 5: "aguardar"}  # a 4 nunca saiu no grupo: nao e anunciada
        sit = {"fase": None}
        def situacao(jogo, inicio, esporte, apostas):
            return sit["fase"] and dict(sit, tempo="2º tempo" if sit["fase"] == "vivo" else "", pernas=[[None] for _ in apostas],
                                        times=[["A", sit["gols"], None], ["B", "2", None]])
        def rodada():
            n = len(self.tg.msgs)
            bot.conferir(self.db, self.tg)
            return self.tg.msgs[n:]
        with mock.patch.object(r, "apurar", lambda a: res[a["id"]]), mock.patch.object(r, "situacao", situacao):
            self.assertEqual(rodada(), [])  # nao comecou
            sit.update(fase="vivo", gols="0")
            m = rodada()
            envios = [d for x, d in m if x == "sendMessage"]
            self.assertEqual([d["disable_notification"] for d in envios], [True])  # um por jogo, sem tocar
            self.assertEqual([d["message_thread_id"] for d in envios], [60])  # na Resultados
            self.assertTrue(envios[0]["text"].startswith("🔴 <b>EM ANDAMENTO</b> · 2º tempo\n📊 <b>A 0 x 2 B</b>\n⏳ 3 em jogo"))
            self.assertEqual({d["message_id"] for x, d in m if x == "editMessageText"}, {50, 51, 52, 53})
            self.assertEqual(rodada(), [])  # nada mudou
            sit["gols"] = "1"
            self.assertEqual([x for x, _ in rodada()], ["editMessageText"])
            sit["fase"] = "final"
            self.assertEqual(rodada(), [])  # acabou, mas ainda sem resultado conferido
            res.update({1: "green", 3: "red", 5: "anulada"})
            m = rodada()
            envios = [d for x, d in m if x == "sendMessage"]
            self.assertEqual([d["disable_notification"] for d in envios], [False])
            self.assertEqual([x for x, _ in m].count("deleteMessage"), 1)  # o final fica no lugar do 'em andamento'
            self.assertTrue(envios[0]["text"].startswith("📊 <b>A 1 x 2 B</b>\n✅ 1 green · 🔄 1 devolvida · ⏳ 1 conferindo\n💰 Nesse jogo: <b>+R$ 25,00</b>"))
            alertas = {d["message_id"]: d["text"] for x, d in m if x == "editMessageText"}
            self.assertEqual(set(alertas), {50, 52, 53})
            self.assertEqual(alertas[50], "✅ <b>GREEN · o bot acertou</b>\n\n🔥 X 🔥\n\n💰 VALOR: 50\n\n⚡ Y")
            self.assertEqual(rodada(), [])  # nao repete
            res[2] = "green"
            m = rodada()
            self.assertEqual({x for x, _ in m}, {"editMessageText"})  # atualiza o cartao do jogo
            self.assertIn("✅ 2 green · 🔄 1 devolvida", str(m))
            nao = {"rec": "nao", "status": "green", "texto": "🟥 <b>O bot não recomenda essa entrada</b>"}
            self.assertIn("bateu, mas o bot não recomendava", bot.com_resultado(nao))  # nao conta como acerto do bot
            self.db.execute("UPDATE apostas SET fechada=? WHERE id=3", ((bot.agora() - timedelta(hours=4)).isoformat(),))
            res[3] = "green"  # estatistica corrigida depois do jogo
            self.assertIn("GREEN", str(rodada()))
            self.assertEqual(self.db.execute("SELECT status FROM apostas WHERE id=3").fetchone()[0], "green")
            self.assertEqual(self.db.execute("SELECT avisada FROM apostas WHERE id=4").fetchone()[0], None)

    def test_resultados_so_com_odds_de_valor(self):
        ini = (bot.agora() - timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
        def ap(id_, jogo, selo, casa, status="green", avisada="green"):
            self.db.execute("INSERT INTO apostas(id,chave,criada,inicio,jogo,esporte,pernas,casas,odd,selo,rec,stake,msg,texto,botoes,status,avisada,revista) "
                            "VALUES(?,?,?,?,?,66,'[{\"mercado\":\"M\",\"escolha\":\"E\"}]',?,1.5,?,'cheia',50,?,'X','[]',?,?,1)", (id_, f"9:{id_}", ini, ini, jogo, casa, selo, 50 + id_, status, avisada))
        ap(1, "A vs. B", "Turbinada +20%", "Jogada7")                        # cartao antigo so de turbinada: apagado
        ap(2, "C vs. D", "Turbinada +20%", "Jogada7")                        # cartao antigo misturado: refeito sem ela
        ap(3, "C vs. D", "Golden Boost", "BR365")
        ap(4, "E vs. F", "Odd Turbinada", "Betou", "red", None)              # turbinada nova: so o alerta muda
        bot.gravar(self.db, "chat", 7)
        bot.gravar(self.db, "topico_resultados", 60)
        for jogo, msg in (("A vs. B", 31), ("C vs. D", 32)):
            bot.gravar(self.db, f"cartao:{jogo}:{ini}", json.dumps({"msg": msg, "vivo": False, "visto": "x"}))
        with mock.patch.object(r, "situacao", lambda j, i, e, aps: {"fase": "final", "tempo": "", "times": [["C", "1", None], ["D", "0", None]], "pernas": [[None] for _ in aps]}):
            bot.conferir(self.db, self.tg)
            self.assertEqual([(m, d["message_id"]) for m, d in self.tg.msgs], [("deleteMessage", 31), ("editMessageText", 32), ("editMessageText", 54)])
            self.assertIn("✅ 1 green\n", self.tg.msgs[1][1]["text"])
            self.assertNotIn("Jogada7", self.tg.msgs[1][1]["text"])
            self.assertIn("RED", self.tg.msgs[2][1]["text"])
            bot.conferir(self.db, self.tg)
        self.assertEqual(len(self.tg.msgs), 3)  # so uma vez

    def test_cartao_decidido_cedo_vai_ate_o_placar_final(self):
        bot.gravar(self.db, "chat", 7)
        bot.gravar(self.db, "topico_resultados", 60)
        for i, horas in ((1, 2), (2, 30)):  # um jogo de agora e um cartao que tinha ficado parado ontem
            ini = (bot.agora() - timedelta(hours=horas)).strftime("%Y-%m-%dT%H:%M:%SZ")
            self.db.execute("INSERT INTO apostas(id,chave,criada,inicio,jogo,esporte,pernas,casas,odd,selo,rec,stake,msg,texto,botoes,status,avisada,revista) "
                            "VALUES(?,?,?,?,?,67,'[{\"mercado\":\"M\",\"escolha\":\"E\"}]','BR365',1.5,'Golden Boost','cheia',50,?,'X','[]','green','green',1)", (i, f"9:{i}", ini, ini, f"A{i} vs. B", 50 + i))
            bot.gravar(self.db, f"cartao:A{i} vs. B:{ini}", json.dumps({"msg": 30 + i, "vivo": True, "visto": "x", "so_valor": True}))
        fase = {"A1 vs. B": "vivo", "A2 vs. B": "final"}
        sit = lambda j, i, e, aps: {"fase": fase[j], "tempo": "", "times": [["A", "98", None], ["B", "96", None]], "pernas": [[None] for _ in aps]}
        with mock.patch.object(r, "situacao", sit), mock.patch.object(r, "apurar", lambda a: "green"):
            bot.conferir(self.db, self.tg)
            self.assertEqual([(m, d["message_id"]) for m, d in self.tg.msgs], [("editMessageText", 31), ("editMessageText", 32)])  # placar anda; o de ontem fecha em silencio
            fase["A1 vs. B"] = "final"
            bot.conferir(self.db, self.tg)
            self.assertEqual([m for m, _ in self.tg.msgs[2:]], ["sendMessage", "deleteMessage"])
            bot.conferir(self.db, self.tg)
        self.assertEqual(len(self.tg.msgs), 4)  # fechou: nao mexe mais

    def test_cartao_antigo_muda_de_aba(self):
        ini = (bot.agora() - timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.db.execute("INSERT INTO apostas(id,chave,criada,inicio,jogo,esporte,pernas,casas,odd,selo,rec,stake,msg,texto,botoes,status,avisada,revista) "
                        "VALUES(1,'9:1',?,?,'A vs. B',66,'[]','BR365',1.5,'Golden Boost','cheia',50,50,'X','[]','green','green',1)", (ini, ini))
        velho = f"cartao:valor:A vs. B:{ini}"
        for k, v in (("chat", 7), ("topico_resultados", 60), (velho, json.dumps({"msg": 33, "vivo": False, "visto": "x"}))):
            bot.gravar(self.db, k, v)
        with mock.patch.object(r, "situacao", lambda *a: None):
            bot.conferir(self.db, self.tg)
            self.assertEqual([m for m, _ in self.tg.msgs], ["sendMessage", "deleteMessage"])
            envio, apagada = (d for _, d in self.tg.msgs)
            self.assertEqual((envio["message_thread_id"], envio["disable_notification"], apagada["message_id"]), (60, True, 33))
            self.assertIsNone(bot.ler(self.db, velho))
            bot.conferir(self.db, self.tg)
        self.assertEqual(len(self.tg.msgs), 2)  # so uma vez

    def test_depois_de_perguntar_continua_tentando(self):
        ini = (bot.agora() - timedelta(hours=6)).strftime("%Y-%m-%dT%H:%M:%SZ")
        for i, jogo in ((1, "A vs. B"), (2, "C vs. D")):
            self.db.execute("INSERT INTO apostas(id,chave,criada,inicio,jogo,esporte,pernas,casas,odd,selo,rec,stake,msg,texto,botoes) "
                            "VALUES(?,?,?,?,?,66,'[]','BR365',1.5,'Golden Boost','cheia',50,?,'X','[]')", (i, f"9:{i}", ini, ini, jogo, 50 + i))
        bot.gravar(self.db, "chat", 7)
        bot.gravar(self.db, "dono", 9)
        res = {1: None, 2: None}
        como = lambda: [tuple(x) for x in self.db.execute("SELECT status, perguntada FROM apostas ORDER BY id")]
        with mock.patch.object(r, "apurar", lambda a: res[a["id"]]), mock.patch.object(r, "situacao", lambda *a: None):
            bot.conferir(self.db, self.tg)
            bot.conferir(self.db, self.tg)
            self.assertEqual((como(), len(self.tg.msgs)), ([("pendente", 1)] * 2, 2))  # pergunta uma vez so
            res[1] = "red"  # a fonte mostrou mais tarde
            bot.conferir(self.db, self.tg)
            self.assertEqual(como(), [("red", 0), ("pendente", 1)])
            bot.atender(self.db, self.tg, {"callback_query": {"id": "1", "data": "anulada:2", "from": {"id": 9}, "message": {"message_id": 3, "chat": {"id": 9}}}})
            res[2] = "green"
            self.db.execute("UPDATE apostas SET fechada=?", (ini,))
            bot.conferir(self.db, self.tg)
            self.assertEqual(como()[1], ("anulada", 1))  # o que o dono respondeu fica

    def test_green_antes_do_fim(self):
        ini = (bot.agora() - timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
        for i, (criada, msg) in enumerate((("2026-12-28T17:33:48", None), (ini, 51)), 1):  # a 1 e do primeiro dia: saiu sem guardar o numero
            self.db.execute("INSERT INTO apostas(id,chave,criada,inicio,jogo,esporte,pernas,casas,odd,selo,rec,stake,msg,texto,botoes) "
                            "VALUES(?,?,?,?,'A vs. B',66,'[{\"mercado\":\"M\",\"escolha\":\"E\"}]','BR365',1.5,'Golden Boost','cheia',50,?,'X','[]')", (i, f"9:{i}", criada, ini, msg))
        bot.gravar(self.db, "chat", 7)
        self.addCleanup(bot._quase.clear)
        res = {1: r._res("green", True), 2: r._res("green", True, True)}
        def rodada():
            n = len(self.tg.msgs)
            bot.conferir(self.db, self.tg)
            return [x[0] for x in self.db.execute("SELECT status FROM apostas ORDER BY id")], self.tg.msgs[n:]
        sit = {"fase": "vivo", "tempo": "1º tempo", "times": [["A", "1", None], ["B", "1", None]], "pernas": [[None], [None]]}
        with mock.patch.object(r, "apurar", lambda a: res[a["id"]]), mock.patch.object(r, "situacao", lambda *a: sit):
            st, m = rodada()
            self.assertEqual(st, ["green", "pendente"])  # gol espera a segunda leitura
            self.assertIn("✅ 1 green · ⏳ 1 em jogo", m[0][1]["text"])
            self.assertEqual(rodada(), (["green", "pendente"], []))  # nem 2 minutos: o VAR ainda pode anular
            with mock.patch.object(bot, "VAR", 0):
                st, m = rodada()
            self.assertEqual((st, {x for x, _ in m}), (["green", "green"], {"editMessageText"}))  # no mesmo cartao
            self.assertEqual(rodada()[1], [])
            res.update({1: "green", 2: "red"})  # fim do jogo: o gol tinha sido anulado
            sit.update(fase="final", tempo="")
            st, m = rodada()
            self.assertEqual(st, ["green", "red"])
            self.assertIn("✅ 1 green · ❌ 1 red", str(m))
            self.assertEqual([tuple(x) for x in self.db.execute("SELECT antecipada, revista FROM apostas")], [(0, None)] * 2)  # ainda ha a conferencia de 3 horas

    def test_cartao_do_jogo(self):
        ini = bot.agora().strftime("%Y-%m-%dT%H:%M:%SZ")
        def ap(status, *pernas):
            return {"jogo": "A vs. B", "inicio": ini, "odd": 1.5, "casas": "BR365", "rec": "cheia", "stake": 50, "status": status,
                    "pernas": json.dumps([{"mercado": m, "escolha": e} for m, e in pernas])}
        ps = [("Pontos (incluindo Prorrogação)", "Austin Reaves (LAL) mais 24,5"), ("Total de gols", "Mais de 2,5"), ("Ambas equipes marcam", "Sim")]
        rs = [ap("green", ps[0]), ap("red", ps[1], ps[2]), ap("anulada", ps[0])]
        sit = {"fase": "final", "tempo": "", "times": [["A", "1", None], ["B", "0", None]],
               "pernas": [[r.bateu(40, ("mais", 24.5))], [r.bateu(1, ("mais", 2.5)), "red"], [r._nao_jogou(None)]]}
        c = bot.dados_do_cartao(rs, sit)
        self.assertEqual((c["linhas"][0]["titulo"], c["linhas"][0]["sub"]), ("Austin Reaves", "+24,5 pontos · 1,50 · BR365"))
        self.assertEqual((c["linhas"][0]["pernas"][0]["feito"], c["linhas"][2]["pernas"][0]["nota"]), (40, "não jogou"))
        self.assertEqual(c["linhas"][1]["pernas"][1]["texto"], "Ambas equipes marcam · Sim")
        import cartao
        for x in (c, bot.dados_do_cartao(rs, None), dict(c, fase="vivo", tempo="2º tempo")):
            self.assertTrue(cartao.jogo(x).startswith(b"\x89PNG"))

    def test_mensagem_acompanha_a_casa(self):
        ini = (bot.agora() + timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
        def p(casa="99play", **m):
            return dict({"casa": casa, "evento_id": 1, "jogo": "A vs. B", "liga": "X", "inicio": ini, "esporte": 66, "selo": "S", "odd": 1.6,
                         "odd_base": 1.4, "odd_ids": [9], "chance": .66, "justa": 1.52, "valor": .056, "referencia": "mercado", "rec": "cheia",
                         "usadas": 10, "maximo": 2000, "pernas": [{"mercado": "M", "escolha": "E"}]}, **m)
        bot.gravar(self.db, "chat", 7)
        vivo = {}
        def rodada(odds, falhou=(), casa="99play"):
            n = len(self.tg.msgs)
            vivo[casa] = (time.time(), odds, set(falhou))
            g = bot.juntar(vivo)
            bot.processar(self.db, self.tg, g)
            bot.atualizar(self.db, self.tg, g, vivo)
            return self.tg.msgs[n:]
        self.assertEqual(rodada([p(rec="nao", valor=0)]), [])             # nao vale: nada
        m = rodada([p()])                                                 # passou a valer: avisa
        self.assertEqual([x[0] for x in m], ["sendMessage"])
        self.assertIn("10 de 2.000 já usadas", m[0][1]["text"])
        self.assertEqual(rodada([p(chance=.665, usadas=40)]), [])          # mudanca minima nao edita
        m = rodada([p(odd=1.7)])
        self.assertEqual(m[0][0], "editMessageText")
        self.assertIn("a casa paga 1,70", m[0][1]["text"])
        self.assertIn("🔄 Atualizada às", m[0][1]["text"])
        m = rodada([p("BR365", odd=1.7)], casa="BR365")                    # outra casa lancou a mesma: cartao proprio, sem mexer no primeiro
        self.assertEqual([x[0] for x in m], ["sendMessage"])
        self.assertIn("Super Odd</b> · BR365 ·", m[0][1]["text"])
        m = rodada([], casa="BR365")                                       # saiu de uma casa: so o cartao dela encerra
        self.assertEqual([d["message_id"] for _, d in m], [3])
        self.db.execute("DELETE FROM apostas WHERE casas='BR365'")
        self.assertEqual(rodada([], falhou=["1"]), [])                     # casa sem resposta nao encerra
        m = rodada([])
        self.assertIn("⛔ <b>ENCERRADA às", m[0][1]["text"])
        self.assertNotIn("APOSTAR", str(m[0][1]["reply_markup"]))
        self.assertEqual(rodada([]), [])
        self.db.execute("UPDATE apostas SET encerrada=?", ((bot.agora() - timedelta(minutes=9)).isoformat(),))
        m = rodada([p(odd=1.7)])
        self.assertEqual([x[0] for x in m], ["editMessageText"])           # voltou: so corrige o alerta, sem mensagem nova
        self.assertNotIn("ENCERRADA", m[0][1]["text"])
        r = self.db.execute("SELECT odd, count(*) n FROM apostas").fetchone()
        self.assertEqual((r["odd"], r["n"]), (1.6, 1))                     # o placar guarda a odd do aviso

    def test_um_cartao_por_casa(self):
        ini = (bot.agora() + timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
        def p(casa, odd=1.5):
            return {"casa": casa, "evento_id": 1, "jogo": "A vs. B", "liga": "X", "inicio": ini, "esporte": 66, "selo": "Golden Boost", "odd": odd, "odd_base": 1.3,
                    "odd_ids": [9, 8], "chance": .7, "justa": 1.4, "valor": .05, "referencia": "mercado", "rec": "cheia", "pernas": [{"mercado": "M", "escolha": "E"}]}
        bot.gravar(self.db, "chat", 7)
        vivo = {c: (time.time(), [p(c)], set()) for c in ("BR365", "Betou", "99play")}
        def rodada():
            n = len(self.tg.msgs)
            g = bot.juntar(vivo, bot.antigas(self.db))
            bot.processar(self.db, self.tg, g)
            bot.atualizar(self.db, self.tg, g, vivo)
            return self.tg.msgs[n:]
        m = rodada()
        self.assertEqual([x for x, _ in m], ["sendMessage"] * 3)
        for casa, (_, d) in zip(vivo, m):
            self.assertIn(f"Super Odd</b> · {casa} ·", d["text"])
            self.assertEqual(str(d["reply_markup"]).count("🎯"), 1)
        self.assertEqual(rodada(), [])
        self.assertEqual(app.evento_de(self.db, 2, "Betou"), ["1", "8,9"])
        self.assertIsNone(app.evento_de(self.db, 2, "BR365"))
        # a hora do lancamento e a de cada casa e nao muda quando o alerta e atualizado
        self.db.execute("UPDATE apostas SET criada=? WHERE id=2", (datetime(2026, 12, 29, 10, 45).astimezone(timezone.utc).isoformat(),))
        vivo["Betou"] = (time.time(), [p("Betou", 1.6)], set())
        m = rodada()
        self.assertEqual([d["message_id"] for _, d in m], [2])
        self.assertIn("🕐 Lançada em 29/12 às 10:45", m[0][1]["text"])
        self.db.execute("UPDATE apostas SET odd=1.6 WHERE id=2")
        # no resultado: uma linha com as casas de mesma odd, e uma pergunta so, que vale para todas
        self.db.execute("UPDATE apostas SET inicio=?", ((bot.agora() - timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M:%SZ"),))
        self.assertEqual([x["sub"].split(" · ", 1)[1] for x in bot.dados_do_cartao(self.db.execute("SELECT * FROM apostas ORDER BY id").fetchall(), None)["linhas"]],
                         ["1,50 · BR365, 99play", "1,60 · Betou"])
        bot.gravar(self.db, "dono", 3)
        n = len(self.tg.msgs)
        with mock.patch.object(r, "apurar", lambda a: None):
            bot.conferir(self.db, self.tg)
        self.assertEqual(len(self.tg.msgs) - n, 1)
        bot.atender(self.db, self.tg, {"callback_query": {"id": "1", "data": "green:1", "from": {"id": 3}, "message": {"message_id": 5, "chat": {"id": 3}}}})
        self.assertEqual({x[0] for x in self.db.execute("SELECT status FROM apostas")}, {"green"})

    def test_alerta_antigo_com_varias_casas(self):
        """O cartao que ja saiu com varias casas segue como esta: ninguem recebe a mesma odd de novo. Casa nova ganha o seu."""
        ini = (bot.agora() + timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.db.execute("INSERT INTO apostas(chave,criada,inicio,jogo,casas,rec,msg) VALUES('1:9','x',?,'A vs. B','BR365, Betou','cheia',50)", (ini,))
        vivo = {c: (time.time(), [{"casa": c, "evento_id": 1, "odd_ids": [9], "odd": 1.5, "inicio": ini}], set()) for c in ("BR365", "Betou", "99play")}
        g = bot.juntar(vivo, bot.antigas(self.db))
        self.assertEqual({k: [x["casa"] for x in v] for k, v in g.items()}, {"1:9": ["BR365", "Betou"], "1:9@99play": ["99play"]})

    def test_resposta_vazia_nao_encerra(self):
        self.addCleanup(setattr, valor, "super_odds", valor.super_odds)
        self.addCleanup(bot._tinha.clear)
        lidas = [([], set()), ([1], set()), ([], set())]
        valor.super_odds = lambda casa, cfg: lidas.pop(0)
        self.assertEqual([bot.ler_casa("BR365")[0] for _ in range(2)], [[], [1]])
        self.assertRaises(ValueError, bot.ler_casa, "BR365")

    def test_so_super_odds_que_valem(self):
        base = {"selo": "Golden Boost", "chance": .7}
        self.assertEqual([bot.vale_avisar(dict(base, rec=x)) for x in ("cheia", "meia", "promo", "nao")], [True, True, False, True])
        self.assertEqual([bot.vale_avisar(dict(base, selo="Odd Turbinada", rec=x)) for x in ("cheia", "meia", "promo", "nao")], [True, True, False, False])

    def test_toda_golden_boost_sai_uma_vez(self):
        ini = (bot.agora() + timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
        p = {"casa": "BR365", "evento_id": 1, "jogo": "A vs. B", "liga": "X", "inicio": ini, "esporte": 66, "selo": "Golden Boost", "odd": 1.5, "odd_base": 1.4,
             "odd_ids": [9], "chance": .57, "justa": 1.75, "valor": -.14, "referencia": "mercado", "rec": "nao", "pernas": [{"mercado": "M", "escolha": "E"}]}
        bot.gravar(self.db, "chat", 7)
        self.db.execute("INSERT INTO apostas(chave,criada,inicio,jogo,esporte,selo,pernas,casas,odd,chance,rec,stake) "
                        "VALUES('1:9','x',?,'A vs. B',66,'Golden Boost','[]','BR365',1.5,.6,'nao',50)", (ini,))  # vista antes, mas nunca avisada
        self.db.execute("INSERT INTO apostas(chave,criada,inicio,jogo,esporte,selo,pernas,casas,odd,chance,rec,stake) "
                        "VALUES('1:7','x',?,'C vs. D',66,'Golden Boost','[]','BR365',1.5,.7,'cheia',50)", (ini,))  # avisada na 1a versao, sem guardar msg
        for rec in ("nao", "nao", "cheia"):
            bot.processar(self.db, self.tg, {"1:9": [dict(p, rec=rec)], "1:8": [dict(p, selo="Odd Turbinada")], "1:7": [dict(p, rec=rec)]})
        self.assertEqual([m for m, _ in self.tg.msgs], ["sendMessage"])
        self.assertIn("VALOR:</b> 50,00", self.tg.msgs[0][1]["text"])
        self.assertIn("não recomenda", self.tg.msgs[0][1]["text"])
        bot.fechar(self.db, 1, "green")
        self.assertIn("✅ 1 green ·", self.tabela())         # avisada: conta no placar
        self.db.execute("UPDATE apostas SET msg=NULL")
        self.assertIn("Nenhuma entrada fechada", self.tabela())

    def test_bilhete_pronto(self):
        p = {"casa": "Jogada7", "evento_id": 5, "odd": 2.0, "bilhete": {"matchId": 5, "keys": ["c|btts|yes|"]}}
        self.addCleanup(setattr, bot.jogada7, "link_bilhete", bot.jogada7.link_bilhete)
        bot.jogada7.link_bilhete = lambda x: "https://jogada7.fun/c/ABC"
        self.assertEqual(bot.botoes([p], 1)[0][0]["url"], "https://jogada7.fun/c/ABC")

        def falha(x):
            raise OSError("fora do ar")
        bot.jogada7.link_bilhete = falha  # sem o bilhete, o alerta ainda sai com o link do jogo
        with self.assertLogs("bot", "WARNING"):
            self.assertEqual(bot.link_de(p), "https://jogada7.fun/matches/5")

    def test_link_do_bilhete_acompanha_o_endereco(self):
        self.addCleanup(setattr, app, "url", None)
        ini = (bot.agora() + timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
        p = {"casa": "BR365", "evento_id": 1, "jogo": "A vs. B", "liga": "X", "inicio": ini, "esporte": 66, "selo": "S", "odd": 1.6, "odd_base": 1.4,
             "odd_ids": [9], "chance": .66, "justa": 1.52, "valor": .056, "referencia": "mercado", "rec": "cheia", "pernas": [{"mercado": "M", "escolha": "E"}]}
        bot.gravar(self.db, "chat", 7)
        g, vivo = {"1:9": [p]}, {"BR365": (time.time(), [p], set())}
        self.addCleanup(bot.DIRETO.clear)
        app.url = "https://a.trycloudflare.com"
        bot.DIRETO.update(bot="b", nome="apostas", url=app.url)
        bot.processar(self.db, self.tg, g)
        self.assertIn("https://t.me/b/apostas?startapp=a1-BR365", str(self.tg.msgs[-1]))
        bot.atualizar(self.db, self.tg, g, vivo)
        app.url = None  # acabou de ligar: ainda nao mexe
        bot.atualizar(self.db, self.tg, g, vivo)
        self.assertEqual(len(self.tg.msgs), 1)
        app.url = "https://b.trycloudflare.com"  # endereco novo, ainda nao cadastrado no BotFather: vai para a casa
        bot.atualizar(self.db, self.tg, g, vivo)
        bot.atualizar(self.db, self.tg, g, vivo)
        self.assertEqual([m for m, _ in self.tg.msgs], ["sendMessage", "editMessageReplyMarkup"])
        self.assertIn(valor.link("BR365", 1), str(self.tg.msgs[-1]))
        self.assertNotIn("trycloudflare", str(self.tg.msgs))

    def test_app_abre_direto_do_grupo(self):
        self.addCleanup(setattr, app, "url", None)
        self.addCleanup(bot.DIRETO.clear)
        app.url = "https://a.trycloudflare.com"
        velhos = [[{"text": "🎯 APOSTAR AGORA", "url": "https://jogada7.fun/c/ABC"}], bot.linha_minhas(7)]
        self.assertIn("callback_data", str(velhos))
        bot.DIRETO.update(bot="b", nome="apostas", url=app.url)
        bs = bot.religar(7, "5", velhos)
        self.assertEqual([b["url"] for l in bs for b in l], ["https://jogada7.fun/c/ABC",
                                                            "https://t.me/b/apostas?startapp=s7", "https://t.me/b/apostas?startapp=minhas"])
        self.assertEqual(bot.religar(7, "5", bs), bs)
        antigo = [[{"text": "x", "url": "https://a.trycloudflare.com/apostar/7/BR365"}, {"text": "y", "url": "https://a.trycloudflare.com/apostar/7/Jogada7?c=ABC"}]]
        novo = bot.religar(7, "5", antigo)
        self.assertEqual([b["url"] for b in novo[0]], ["https://t.me/b/apostas?startapp=a7-BR365", "https://jogada7.fun/c/ABC"])
        self.assertEqual(bot.religar(7, "5", novo), novo)
        app.url = None  # caiu: volta a ir direto para a casa, e o Salvar volta a funcionar pelo bot
        self.assertEqual(bot.religar(7, "5", bs), velhos)
        self.assertEqual(bot.religar(7, "5", novo)[0][0]["url"], valor.link("BR365", "5"))

    def test_topicos(self):
        self.tg = TelegramComAbas()
        bot.atender(self.db, self.tg, {"message": {"text": "/ativar abc123", "chat": {"id": 7, "is_forum": True}}})
        self.assertEqual([m for m, _ in self.tg.msgs].count("createForumTopic"), 5)
        self.assertEqual(self.tg.msgs[-1][0], "pinChatMessage")
        self.assertEqual(self.tg.msgs[-2][1]["message_thread_id"], int(bot.ler(self.db, "topico_menu")))


def assinar(quem, token="T", quando=None):
    c = {"auth_date": str(int(quando or time.time())), "user": json.dumps({"id": quem, "first_name": "Zé & Cia"})}
    k = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    c["hash"] = hmac.new(k, "\n".join(f"{a}={b}" for a, b in sorted(c.items())).encode(), hashlib.sha256).hexdigest()
    return urlencode(c)


class MiniApp(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.banco = banco = lambda: bot.abrir_banco(Path(pasta.name) / "t.db")
        db = banco()
        for i, rec in ((1, "cheia"), (2, "nao")):
            db.execute("""INSERT INTO apostas(id,chave,criada,inicio,jogo,pernas,casas,odd,rec,stake) VALUES(?,?,?,?,'A vs. B','[{"mercado":"Ambas marcam","escolha":"Sim"}]','BR365',1.5,?,50)""",
                       (i, str(i), bot.agora().isoformat(), bot.agora().isoformat(), rec))
        db.execute("UPDATE apostas SET msg=70 WHERE id=1")
        bot.gravar(db, "dono", 3)
        db.commit()
        db.close()
        s = app.criar_servidor(banco, "T", CFG, lambda q: q != 99, 0)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        self.base = f"http://127.0.0.1:{s.server_port}"

    def pedir(self, caminho, corpo=None, init=None):
        r = urllib.request.Request(self.base + caminho, json.dumps(corpo).encode() if corpo is not None else None, {"X-Telegram": init or assinar(3)})
        try:
            with urllib.request.urlopen(r) as x:
                return x.status, x.read()
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.read()

    def test_quem_entra(self):
        velho = assinar(3, quando=time.time() - 90000)
        self.assertEqual([self.pedir("/api/dados", init=i)[0] for i in (assinar(3), assinar(3, "outro"), assinar(3).replace("3%2C", "4%2C"), velho, "x", assinar(99))],
                         [200, 401, 401, 401, 401, 403])
        self.assertEqual([self.pedir(c)[0] for c in ("/", "/logo.png", "/logo-app.png", "/token.txt", "/../token.txt", "/bot.db")], [200, 200, 200, 404, 404, 404])

    def test_pedido_do_bilhete(self):
        self.addCleanup(setattr, valor, "baixar", valor.baixar)
        self.addCleanup(app._bilhetes.clear)
        def perna(i):
            return {"marketId": 10 + i, "oddId": i, "market": "M", "selection": f"E{i}"}
        so = [{"id": 77, "price": 3.5, "basePrice": 3, "betBuilder": True, "legs": [perna(1), perna(2)]},
              {"id": 78, "price": 1.5, "basePrice": 1.37, "legs": [perna(3)]}, {"id": 79, "price": 1.5, "basePrice": 1.3, "legs": [perna(4)]}]
        def m(i, *odds):
            return {"id": i, "typeId": i, "odds": [{"id": o, "label": f"L{o}", "typeId": 2501, "price": 1.37} for o in odds]}
        valor.baixar = lambda url: {"data": {"superOdds": so, "event": {"id": 5, "name": "A vs. B", "sportId": 66, "startDate": "x",
                                                                       "markets": [m(11, 1), m(12, 2), m(18630, 9, 3)]}}}
        def sel(ids):
            return json.loads(valor.bilhete("BR365", 5, ids)["betslip"])["selections"][0]
        b = sel([2, 1])
        self.assertEqual((b["odd"]["id"], b["odd"]["price"], [x["odd"]["id"] for x in b["bbSelections"]]), (77, 3.5, [1, 2]))
        b = sel([3])  # mercado de jogador: vem agrupado, com outro numero; com o numero errado a casa trava o bilhete
        self.assertEqual((b["market"]["id"], b["market"]["typeId"], b["market"]["oddIds"], b["event"]["marketIds"]), (18630, 18630, [9, 3], [18630]))
        self.assertEqual((b["odd"]["typeId"], b["odd"]["name"], b["odd"]["price"]), (2501, "L3", 1.5))
        self.assertIsNone(valor.bilhete("BR365", 5, [1]))
        self.assertIsNone(valor.bilhete("BR365", 5, [4]))  # mercado fora do ar
        db = self.banco()
        db.execute("UPDATE apostas SET chave='5:1,2' WHERE id=1")
        db.commit()
        db.close()
        c, corpo = self.pedir("/api/apostar/1/BR365")
        self.assertEqual((c, json.loads(corpo)["corpo"]["integration"]), (200, "24games2"))
        self.assertEqual([self.pedir(x)[0] for x in ("/api/apostar/1/Betou", "/api/apostar/999/BR365", "/api/apostar/x/BR365")], [404, 404, 404])
        self.assertEqual([self.pedir("/api/apostar/1/BR365", init=i)[0] for i in ("x", assinar(99))], [401, 403])
        app._bilhetes.clear()
        so[0]["exhausted"] = True
        d = json.loads(self.pedir("/api/apostar/1/BR365")[1])
        self.assertEqual((d["corpo"], d["aviso"], d["jogo"]), (None, "A casa tirou essa odd do ar.", valor.link("BR365", "5")))

    def test_botao_antigo_vai_para_a_casa(self):
        class Parar(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a):
                return None
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.build_opener(Parar).open(self.base + "/apostar/1/BR365?k=x")
        with e.exception as x:
            self.assertEqual((x.code, x.headers["Location"]), (302, valor.link("BR365", "1")))
        self.assertEqual(self.pedir("/apostar/1/Betou")[0], 404)

    def test_cartao(self):
        db = self.banco()
        db.execute("UPDATE apostas SET selo='S', liga='L' WHERE id=1")
        db.commit()
        db.close()
        self.assertEqual([self.pedir(x)[1][:2] for x in ("/cartao/1.jpg", "/cartao/1m.jpg")], [b"\xff\xd8"] * 2)
        self.assertNotEqual(self.pedir("/cartao/1.jpg")[1], self.pedir("/cartao/1m.jpg?v=2-1.6")[1])
        self.assertEqual([self.pedir(x)[0] for x in ("/cartao/2.jpg", "/cartao/9.jpg")], [404, 404])
        import cartao
        for casa in cartao.CASAS:  # toda casa sai com o proprio logo
            self.assertIsNotNone(cartao._logo_casa(casa, 300, 64), casa)

    def test_apostar_pelo_app(self):
        def links(quando, encerrada=None):
            b = json.dumps([[{"text": "🎯 BR365 · 1,50", "url": "https://a/1"}, {"text": "🎯 Betou · 1,50", "url": "https://b/2"}],
                            [{"text": "💾 Salvar aposta", "callback_data": "salvar:1"}]])
            return app.links({"botoes": b, "inicio": (bot.agora() + timedelta(hours=quando)).isoformat(), "encerrada": encerrada})
        self.assertEqual(links(1), [{"nome": "BR365 · 1,50", "url": "https://a/1"}, {"nome": "Betou · 1,50", "url": "https://b/2"}])
        self.assertEqual((links(-1), links(1, "x")), ([], []))
        velha = {"id": 7, "chave": "5:1", "botoes": None, "casas": "BR365, Jogada7", "inicio": (bot.agora() + timedelta(hours=1)).isoformat(), "encerrada": None}
        self.assertEqual(app.links(velha), [{"nome": "BR365", "casa": "BR365"}, {"nome": "Jogada7", "url": "https://jogada7.fun/matches/5"}])
        for u in ("https://t.me/b/apostas?startapp=a7-99play", "https://a.trycloudflare.com/apostar/7/99play", valor.link("99play", 5)):
            b = json.dumps([[{"text": "🎯 APOSTAR AGORA", "url": u}], [{"text": "💾 Salvar aposta", "url": "https://t.me/b/apostas?startapp=s7"}]])
            self.assertEqual(app.links(dict(velha, botoes=b)), [{"nome": "APOSTAR AGORA", "casa": "99play"}])

    def test_salvar_editar_apagar(self):
        def g(quem=3, acao="gravar", **d):
            c, b = self.pedir("/api/" + acao, d, assinar(quem))
            return c, json.loads(b)
        self.assertEqual([(x["id"], x["salva"]) for x in json.loads(self.pedir("/api/dados")[1])["grupo"]], [(1, False)])
        c, d = g(tipo="grupo", id=1, stake=20, odd=1.6, status=None)
        a = d["apostas"][0]
        self.assertEqual(a["escolha"], "Ambas marcam: Sim")
        self.assertEqual((c, a["stake"], a["odd"], a["status"], a["auto"], d["grupo"][0]["salva"]), (200, 20, 1.6, "pendente", True, True))
        self.assertEqual(g(tipo="grupo", id=1, stake=20, odd=1.6, status="green")[1]["apostas"][0]["status"], "green")
        m = {"tipo": "manual", "casas": "X", "jogo": "C x D", "escolha": "Z", "inicio": "2026-12-28T15:00:00.000Z", "stake": 10, "odd": 2, "status": "red"}
        d = g(**m)[1]
        i = next(x["id"] for x in d["apostas"] if x["tipo"] == "manual")
        self.assertEqual(len(d["apostas"]), 2)
        self.assertEqual(json.loads(self.pedir("/api/dados", init=assinar(4))[1])["apostas"], [])
        g(4, **dict(m, id=i, stake=999))
        g(4, "apagar", tipo="manual", id=i)  # outra pessoa nao mexe na minha
        self.assertEqual(sorted(x["stake"] for x in json.loads(self.pedir("/api/dados")[1])["apostas"]), [10, 20])
        for ruim in ({"stake": -1}, {"stake": None}, {"odd": 1}, {"status": "x"}, {"inicio": "x"}, {"jogo": " "}, {"id": "1"}):
            self.assertEqual(g(**dict(m, **ruim))[0], 400, ruim)
        self.assertEqual(len(g(acao="apagar", tipo="manual", id=i)[1]["apostas"]), 1)

    def test_ao_vivo(self):
        ps = [{"mercado": "Pontos", "escolha": "Austin Reaves (LAL) mais 24,5"}]
        db = self.banco()
        self.addCleanup(db.close)
        hora = lambda **t: (bot.agora() + timedelta(**t)).strftime("%Y-%m-%dT%H:%M:%SZ")
        for i, quando in ((1, hora(hours=-1)), (2, hora(hours=3)), (3, hora(days=-4)), (4, hora(hours=-1))):
            db.execute("INSERT OR REPLACE INTO apostas(id,chave,criada,inicio,jogo,esporte,pernas,casas,odd,rec,stake,msg) VALUES(?,?,?,?,?,67,?,'BR365',1.5,'cheia',50,1)",
                       (i, str(i), quando, quando, "ABCD"[i - 1] + " vs. Z", json.dumps(ps)))
        db.executemany("INSERT INTO salvas(usuario,aposta) VALUES(?,?)", [(3, 1), (3, 2), (3, 3), (4, 4)])
        db.commit()
        ver = lambda quem=3: json.loads(self.pedir("/api/aovivo", init=assinar(quem))[1])["jogos"]
        chamadas = []

        def situacao(jogo, inicio, esporte, apostas):
            chamadas.append(jogo)
            return {"fase": "vivo", "tempo": "3º quarto", "relogio": "4:10", "times": [["A", "70", None], ["Z", "66", None]],
                    "pernas": [[r.bateu(19, r.linha(p["escolha"])) for p in x] for x in apostas]}
        app._jogos.clear()
        self.addCleanup(app._jogos.clear)
        with mock.patch.object(r, "situacao", situacao):
            js = ver()
            self.assertEqual([(j["jogo"], j["fase"]) for j in js], [("A x Z", "vivo"), ("B x Z", "antes")])  # o de outra pessoa e o antigo ficam fora
            p = js[0]["apostas"][0]["pernas"][0]
            self.assertEqual((js[0]["tempo"], js[0]["times"], p["titulo"], p["feito"], p["falta"], p["estado"]),
                             ("3º quarto · 4:10", [["A", "70"], ["Z", "66"]], "Austin Reaves", 19, 6, None))
            ver()
            self.assertEqual(chamadas, ["A vs. Z"])  # abrir de novo logo depois nao pergunta outra vez para a fonte
            self.assertEqual([j["jogo"] for j in ver(4)], ["D x Z"])
        app._jogos.clear()
        with mock.patch.object(r, "situacao", side_effect=OSError), self.assertLogs("bot", "WARNING"):
            self.assertEqual([(j["jogo"], j["fase"]) for j in ver()], [("A x Z", "sem"), ("B x Z", "antes")])  # fonte fora do ar: a aposta continua na tela
        self.assertEqual(self.pedir("/api/aovivo", init=assinar(99))[0], 403)

    def test_apostas_lidas_na_casa(self):
        self.addCleanup(setattr, app, "url", app.url)
        app.url = "https://a.trycloudflare.com"
        hora = lambda **t: (bot.agora() + timedelta(**t)).strftime("%Y-%m-%dT%H:%M:%SZ")
        db = self.banco()
        self.addCleanup(db.close)
        db.execute("UPDATE apostas SET chave='18:7@BR365', esporte=66, inicio=? WHERE id=1", (hora(hours=2),))
        db.execute("INSERT INTO salvas(usuario,aposta) VALUES(3,1)")
        db.commit()

        def chave(quem, **d):
            c = json.loads(self.pedir("/api/extensao", d, assinar(quem))[1])["codigo"]
            return base64.urlsafe_b64decode(c + "=" * (-len(c) % 4)).decode().split("|")[1]

        def mandar(k, *apostas):
            try:
                with urllib.request.urlopen(urllib.request.Request(self.base + "/api/apostas", json.dumps({"apostas": apostas}).encode(), {"X-Extensao": k})) as x:
                    return x.status, json.load(x).get("guardadas")
            except urllib.error.HTTPError as e:
                with e:
                    return e.code, None
        dados = lambda quem=3: json.loads(self.pedir("/api/dados", init=assinar(quem))[1])
        ver = lambda quem=3: json.loads(self.pedir("/api/aovivo", init=assinar(quem))[1])
        jogo = lambda ev, nome, inicio, merc, esc, id_, esporte=67: {"evento": ev, "jogo": nome, "inicio": inicio, "esporte": esporte, "pernas": [{"id": id_, "mercado": merc, "escolha": esc}]}
        ap = lambda n, *jogos, **m: {"chave": f"BR365|{n}", "casa": "BR365", "criada": hora(hours=-3), "situacao": "pendente", "valor": 10, "odd": 2, "voltou": 0, "jogos": list(jogos), **m}
        pontos = lambda ev, nome, **t: jogo(ev, nome, hora(**t), "Pontos", "Austin Reaves (LAL) mais 24,5", 9)
        saldo = chave(3)
        k = chave(3, apostas=True)  # o codigo das apostas nao cancela o do saldo
        with closing(self.banco()) as outro:
            self.assertEqual([app.dono_da_extensao(outro, x) for x in (saldo, k, "x")], [3, 3, None])
        self.assertEqual(self.pedir("/api/extensao", {"apostas": True}, assinar(4))[0], 400)
        self.assertTrue(dados()["apostasLigadas"])
        banca = dados()["banca"]
        self.assertEqual(mandar(k, ap(1, {**jogo(18, "A x B", None, "Ambas marcam", "Sim", 7), "esporte": 0}),  # a mesma que estava salva: nao repete, e o horario vem do grupo
                                ap(2, pontos(20, "C x D", hours=-1), pontos(21, "E x F", hours=4)),
                                ap(3, pontos(22, "G x H", hours=-30), situacao="cashout", voltou=14),
                                {"chave": "BR365|4"}, ap(5, casa="Outra")), (200, 3))  # as duas ultimas vieram estranhas
        self.assertEqual(mandar("x")[0], 401)
        d = dados()
        self.assertEqual(sorted((a["tipo"], a["id"], a["status"], a["lucro"]) for a in d["apostas"]),
                         [("casa", "BR365|1", "pendente", 0), ("casa", "BR365|2", "pendente", 0), ("casa", "BR365|3", "green", 4)])
        self.assertEqual((d["banca"], dados(4)["apostas"], ver(4)["jogos"]), (banca, [], []))  # o saldo nao mexe, e ninguem mais ve
        app._jogos.clear()
        self.addCleanup(app._jogos.clear)
        sit = lambda jogo, inicio, esporte, apostas: {"fase": "vivo", "tempo": "2º quarto", "times": [["C", "9", None], ["D", "8", None]],
                                                      "pernas": [[r.bateu(15, r.linha(p["escolha"])) for p in x] for x in apostas]}
        with mock.patch.object(r, "situacao", sit):
            v = ver()
        self.assertTrue(v["lidas"])
        self.assertEqual([(j["jogo"], j["fase"], j["apostas"][0]["n"], j["apostas"][0]["jogos"]) for j in v["jogos"]],
                         [("C x D", "vivo", 1, 2), ("A x B", "antes", 1, 1), ("E x F", "antes", 2, 2)])
        self.assertEqual(v["jogos"][0]["apostas"][0]["pernas"][0]["falta"], 10)
        self.assertIsNone(v["jogos"][0]["apostas"][0]["previa"])
        for feito, esperado in ((15, "red"), (30, None)):  # uma perna perdida fecha a multipla; uma certa ainda espera o outro jogo
            app._jogos.clear()
            fim = lambda *x: {"fase": "final", "tempo": "", "times": [["C", "9", None], ["D", "8", None]], "pernas": [[r.bateu(feito, r.linha(p["escolha"])) for p in ps] for ps in x[3]]}
            with mock.patch.object(r, "situacao", fim):
                self.assertEqual({a["previa"] for j in ver()["jogos"] for a in j["apostas"] if a["id"] == "BR365|2"}, {esperado})
        self.assertEqual(mandar(k, ap(2, pontos(20, "C x D", hours=-9), situacao="green", voltou=20)), (200, 1))  # lida de novo: so atualiza
        self.assertEqual([(a["id"], a["lucro"]) for a in dados()["apostas"] if a["id"] == "BR365|2"], [("BR365|2", 10)])
        with closing(self.banco()) as outro:
            app.liberar(outro, 4, "Ana", None)
        self.assertEqual(mandar(chave(4), ap(9))[0], 403)  # cliente com a banca liberada ainda nao manda

    def test_banca(self):
        def g(acao, quem=3, **d):
            c, b = self.pedir("/api/" + acao, d, assinar(quem))
            return c, json.loads(b)
        def saldo(acao, **d):
            return g(acao, **d)[1]["banca"]["saldos"]
        e = {"tipo": "grupo", "id": 1, "stake": 20, "odd": 1.5}
        self.assertEqual(saldo("gravar", **e, status=None), {})
        # informou 100 com a aposta de 20 ja feita: green devolve 30, red nao tira de novo
        c, d = g("banca", saldos={"BR365": 100, "Betou": 0}, maximo=30)
        self.assertEqual((c, d["banca"]), (200, {"maximo": 30, "lidos": {}, "extensao": False, "saldos": {"BR365": 100, "Betou": 0}}))
        self.assertEqual([saldo("gravar", **e, status=s)["BR365"] for s in ("green", "red", "anulada", None)], [130, 100, 120, 100])
        m = {"tipo": "manual", "casas": " br365 ", "jogo": "C x D", "escolha": "Z", "inicio": "2026-12-28T15:00:00.000Z", "stake": 10, "odd": 2, "status": "pendente"}
        self.assertEqual(saldo("gravar", **m)["BR365"], 90)
        self.assertEqual(saldo("apagar", tipo="grupo", id=1)["BR365"], 110)
        self.assertEqual(saldo("banca", saldos={"BR365": 55.5, "Betou": None}), {"BR365": 55.5})
        self.assertEqual(g("banca", 4, saldos={})[0], 400)  # nao foi liberada
        for ruim in ({}, {"saldos": {"X": 1}}, {"saldos": {"BR365": -1}}, {"saldos": {"BR365": "9"}}, {"saldos": {}, "maximo": 0}):
            self.assertEqual(g("banca", **ruim)[0], 400, ruim)
        self.assertEqual(self.pedir("/api/banca", {"saldos": {}}, assinar(99))[0], 403)

    def test_extensao(self):
        self.addCleanup(setattr, app, "url", app.url)
        app.url = None
        self.assertEqual(self.pedir("/api/extensao", {})[0], 400)
        app.url = "https://a.trycloudflare.com"
        self.assertEqual(self.pedir("/api/extensao", {}, assinar(4))[0], 400)
        def codigo(quem=3):
            c = json.loads(self.pedir("/api/extensao", {}, assinar(quem))[1])["codigo"]
            return base64.urlsafe_b64decode(c + "=" * (-len(c) % 4)).decode().split("|")
        def ler(chave, **d):
            r = urllib.request.Request(self.base + "/api/saldo", json.dumps(d).encode(), {"X-Extensao": chave} if chave else {})
            try:
                with urllib.request.urlopen(r) as x:
                    return x.status, json.load(x)
            except urllib.error.HTTPError as e:
                with e:
                    return e.code, None
        def banca(quem=3):
            return json.loads(self.pedir("/api/dados", init=assinar(quem))[1])["banca"]
        endereco, chave = codigo()
        self.assertEqual(endereco, app.url)
        self.pedir("/api/gravar", {"tipo": "grupo", "id": 1, "stake": 20, "odd": 1.5, "status": None})
        self.assertEqual(ler(chave, casa="BR365", saldo=80.5), (200, {"ok": True}))  # nao devolve dado nenhum da pessoa
        b = banca()
        self.assertEqual((b["saldos"], list(b["lidos"]), b["extensao"]), ({"BR365": 80.5}, ["BR365"], True))
        self.assertIsNone(banca(4))
        self.assertEqual([ler(chave, casa=c, saldo=s)[0] for c, s in (("X y", 1), ("<b>", 1), (5, 1), ("a" * 31, 1), ("BR365", -1), ("BR365", "9"), ("BR365", None))], [400] * 7)
        self.assertEqual([ler(chave, casa=c, saldo=v)[0] for c, v in (("Farbet", 40), ("farbet", 45), ("br365", 80.5))], [200] * 3)  # casa fora da lista
        d = json.loads(self.pedir("/api/dados")[1])
        self.assertEqual((d["banca"]["saldos"], d["casas"]), ({"BR365": 80.5, "Farbet": 45}, [*CFG["casas"], "Farbet"]))
        self.assertEqual(json.loads(self.pedir("/api/dados", init=assinar(4))[1])["casas"], CFG["casas"])  # so na banca de quem usa
        m = {"tipo": "manual", "casas": "FARBET", "jogo": "C x D", "escolha": "Z", "inicio": "2026-12-28T15:00:00.000Z", "stake": 10, "odd": 2, "status": "pendente"}
        self.assertEqual(json.loads(self.pedir("/api/gravar", m)[1])["banca"]["saldos"]["Farbet"], 35)
        self.assertEqual(json.loads(self.pedir("/api/banca", {"saldos": {"Farbet": None}})[1])["banca"]["saldos"], {"BR365": 80.5})
        self.assertEqual(self.pedir("/api/banca", {"saldos": {"Outra": 5}})[0], 400)
        self.assertEqual([ler(c, casa="BR365", saldo=1)[0] for c in ("x", None)], [401, 401])
        self.assertEqual(self.pedir("/api/dados", init=chave)[0], 401)  # o codigo nao abre o app
        self.pedir("/api/banca", {"saldos": {"BR365": 10}})
        self.assertEqual((banca()["saldos"], banca()["lidos"]), ({"BR365": 10}, {}))
        nova = codigo()[1]
        self.assertEqual([ler(c, casa="BR365", saldo=7)[0] for c in (chave, nova)], [401, 200])
        self.assertEqual(json.loads(self.pedir("/api/desligar", {})[1])["banca"]["extensao"], False)
        self.assertEqual(ler(nova, casa="BR365", saldo=7)[0], 401)

    @unittest.skipUnless((Path(app.__file__).parent / "planilha").exists(), "a extensao nao vai para o servidor")
    def test_planilha_tem_todas_as_casas_do_grupo(self):
        pasta = Path(app.__file__).parent / "planilha"
        casas = (pasta / "contas.js").read_text(encoding="utf-8").split("const CASAS = {")[1].split("\n};")[0]
        sites = json.dumps(json.loads((pasta / "manifest.json").read_text(encoding="utf-8"))["content_scripts"])
        for c in CFG["casas"]:
            self.assertRegex(casas, rf"(?m)^  '?{c}'?: ", "casa nova no grupo: inclua na planilha/")
            self.assertIn(f"https://*.{valor.site(c).split('//')[1]}/*", sites)
        for site in re.findall(r"site: 'https://(?:www\.)?([^']+)'", casas):  # tambem as que nao saem no grupo
            self.assertIn(f"https://*.{site}/*", sites)
        for gancho in re.findall(r"gancho: '([^']+)'", casas):
            self.assertIn(gancho, sites)
            self.assertTrue((pasta / gancho).exists())

    def test_odds_do_grupo_para_a_extensao(self):
        self.addCleanup(setattr, app, "url", app.url)
        app.url = "https://a.trycloudflare.com"
        with closing(self.banco()) as db:
            db.execute("UPDATE apostas SET chave='18349164:5031215398,7@BR365' WHERE id=1")
            for i, chave, casas, dias in ((5, "9:8@Betou", "Betou", 40), (6, "9:j7:btts|yes|", "Jogada7", 0)):
                db.execute("""INSERT INTO apostas(id,chave,criada,inicio,jogo,pernas,casas,odd,rec,stake,msg) VALUES(?,?,?,?,'C vs. D','[]',?,2,'cheia',50,9)""",
                           (i, chave, (bot.agora() - timedelta(days=dias)).isoformat(), bot.agora().isoformat(), casas))
            db.commit()
        def grupo(chave):
            try:
                with urllib.request.urlopen(urllib.request.Request(self.base + "/api/grupo", headers={"X-Extensao": chave} if chave else {})) as x:
                    return x.status, json.load(x)["grupo"]
            except urllib.error.HTTPError as e:
                with e:
                    return e.code, None
        c = json.loads(self.pedir("/api/extensao", {})[1])["codigo"]
        chave = base64.urlsafe_b64decode(c + "=" * (-len(c) % 4)).decode().split("|")[1]
        codigo, lista = grupo(chave)
        self.assertEqual((codigo, len(lista)), (200, 2))  # so o que saiu no grupo, no mes
        self.assertEqual((lista[1]["evento"], lista[1]["odds"], lista[1]["casas"]), (9, ["j7:btts|yes|"], ["Jogada7"]))
        self.assertEqual({k: v for k, v in lista[0].items() if k != "criada"},
                         {"evento": 18349164, "odds": [5031215398, 7], "jogo": "A x B", "casas": ["BR365"], "odd": 1.5, "pernas": [{"mercado": "Ambas marcam", "escolha": "Sim"}]})
        self.assertEqual([grupo(x)[0] for x in ("x", None)], [401, 401])
        with closing(self.banco()) as db:  # cliente com a banca liberada tambem nao ve
            app.liberar(db, 4, "Ana", None)
        c = json.loads(self.pedir("/api/extensao", {}, assinar(4))[1])["codigo"]
        self.assertEqual(grupo(base64.urlsafe_b64decode(c + "=" * (-len(c) % 4)).decode().split("|")[1]), (403, None))

    def test_clientes(self):
        def g(caminho, quem=3, **d):
            c, b = self.pedir("/api/" + caminho, d or None, assinar(quem))
            return c, json.loads(b)
        with contextlib.closing(self.banco()) as db:
            bot.gravar(db, "bot", "b")
            bot.gravar(db, "direto_nome", "apostas")
        self.assertEqual([(g("dados", q)[1]["banca"] is None, g("dados", q)[1]["clientes"]) for q in (3, 4)], [(False, []), (True, None)])
        self.assertEqual(g("cliente", 4, acao="novo", nome="X", dias=30)[0], 400)  # so o dono
        self.assertEqual([g("cliente", acao="novo", nome=n, dias=x)[0] for n, x in ((" ", 30), ("A", 5), ("A", True), ("A", "30"))], [400] * 4)
        d = g("cliente", acao="novo", nome="Ana", dias=30)[1]
        self.assertEqual([(x["nome"], x["situacao"], x["dias"]) for x in d["clientes"]], [("Ana", "convite", 30)])
        self.assertTrue(d["link"].startswith("https://t.me/b/apostas?startapp=c"))
        cod = d["link"].split("startapp=c")[1]
        self.assertEqual([g("convite", q, codigo=c)[0] for q, c in ((3, cod), (99, cod), (4, "x"), (4, 5))], [400, 403, 400, 400])
        c, d = g("convite", 4, codigo=cod)
        self.assertEqual((c, d["banca"]["saldos"], d["clientes"]), (200, {}, None))
        self.assertEqual(g("convite", 5, codigo=cod)[0], 400)  # uso unico
        self.assertIsNone(g("dados", 5)[1]["banca"])
        def ana():
            return g("dados")[1]["clientes"][0]
        falta = lambda: round((bot.quando(ana()["ate"]) - bot.agora()).total_seconds() / 86400)
        self.assertEqual((ana()["situacao"], falta()), ("ativo", 30))
        g("cliente", acao="renovar", id=ana()["id"], dias=7)
        self.assertEqual(falta(), 37)
        self.addCleanup(setattr, app, "url", app.url)
        app.url = "https://a.trycloudflare.com"
        chave = base64.urlsafe_b64decode(g("extensao", 4, x=1)[1]["codigo"] + "==").decode().split("|")[1]
        def ler():
            try:
                with urllib.request.urlopen(urllib.request.Request(self.base + "/api/saldo", b'{"casa":"BR365","saldo":9}', {"X-Extensao": chave})) as x:
                    return x.status
            except urllib.error.HTTPError as e:
                with e:
                    return e.code
        self.assertEqual(ler(), 200)
        with contextlib.closing(self.banco()) as db:
            db.execute("UPDATE clientes SET ate='2026-01-01T00:00:00+00:00'")
            db.commit()
        self.assertEqual((ana()["situacao"], g("dados", 4)[1]["banca"], ler(), g("banca", 4, saldos={"BR365": 1})[0]), ("vencido", None, 403, 400))
        g("cliente", acao="renovar", id=ana()["id"], dias=30)  # vencido: conta de hoje, e a banca dela volta
        self.assertEqual((falta(), g("dados", 4)[1]["banca"]["saldos"]), (30, {"BR365": 9}))
        g("cliente", acao="renovar", id=ana()["id"], dias=None)
        self.assertIsNone(ana()["ate"])
        self.assertEqual(g("cliente", 4, acao="tirar", id=ana()["id"])[0], 400)
        self.assertEqual(g("cliente", acao="tirar", id=ana()["id"])[1]["clientes"], [])
        self.assertEqual((g("dados", 4)[1]["banca"], ler()), (None, 401))

    def test_liberar_por_contato(self):
        tg = FalsoTelegram()
        with contextlib.closing(self.banco()) as db:
            def manda(quem, **contato):
                n = len(tg.msgs)
                bot.atender(db, tg, {"message": {"contact": contato, "from": {"id": quem}, "chat": {"id": quem, "type": "private"}}}, lambda q: q == 4)
                return [m[1]["text"] for m in tg.msgs[n:]]
            self.assertEqual(manda(5, first_name="Eu", user_id=5), [])  # so o dono libera
            self.assertIn("não veio com a conta", manda(3, first_name="Zé")[0])
            self.assertNotIn("⚠️", manda(3, first_name="Ana", last_name="Lima", user_id=4)[0])
            self.assertIn("⚠️", manda(3, first_name="Bia", user_id=6)[0])
            self.assertEqual([(x["nome"], x["situacao"]) for x in app.clientes(db)], [("Ana Lima", "ativo"), ("Bia", "ativo")])
            self.assertEqual([app.tem_acesso(db, q) for q in (3, 4, 5, None)], [True, True, False, False])

    def test_banca_com_varias_casas(self):
        db = self.banco()
        db.execute("UPDATE apostas SET casas='BR365, Betou' WHERE id=1")
        db.commit()
        db.close()
        def g(acao, **d):
            return json.loads(self.pedir("/api/" + acao, d)[1])
        g("banca", saldos={"BR365": 100, "Betou": 100})
        e = {"tipo": "grupo", "id": 1, "stake": 20, "odd": 1.5, "status": None}
        d = g("gravar", **e)  # nao disse a casa: nao desconta de nenhuma
        self.assertEqual((d["apostas"][0]["casa"], d["banca"]["saldos"]), (None, {"BR365": 100, "Betou": 100}))
        self.assertEqual(g("gravar", **e, casa="Betou")["banca"]["saldos"], {"BR365": 100, "Betou": 80})
        self.assertEqual(g("gravar", **e)["apostas"][0]["casas"], "Betou")  # editar sem mandar a casa mantem
        self.assertEqual(self.pedir("/api/gravar", dict(e, casa="X"))[0], 400)


if __name__ == "__main__":
    unittest.main()
