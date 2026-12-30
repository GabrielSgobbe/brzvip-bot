"""Cartao da entrada em imagem (PNG)."""
import io
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

L = 800
BRANCO, CINZA, VERDE = (255, 255, 255), (181, 181, 181), (62, 214, 120)
ESCURO, GRAFITE, PRATA = (16, 16, 16), (44, 44, 44), (224, 224, 224)


# identidade de cada casa, como no grupo de referencia: cantos do fundo (cima esq/dir, baixo esq/dir) e cor de destaque
# o logo oficial fica em casas/<nome>.png; casa sem cadastro sai no cinza da marca, com o nome escrito
CASAS = {
    "br365": (((5, 22, 14), (2, 90, 58), (54, 86, 39), (10, 57, 41)), (247, 218, 26)),
    "99play": (((9, 18, 35), (15, 49, 95), (21, 74, 131), (15, 51, 101)), (52, 178, 255)),
    "velvetspin": (((7, 8, 10), (29, 76, 34), (25, 67, 31), (12, 33, 14)), (80, 224, 83)),
    "betou": (((5, 30, 34), (84, 67, 23), (12, 101, 105), (13, 80, 86)), (9, 198, 187)),
    "betaro": (((9, 9, 19), (75, 21, 17), (70, 20, 9), (38, 13, 9)), (240, 78, 32)),
    "jogada7": (((1, 22, 41), (12, 77, 57), (12, 89, 135), (0, 65, 107)), (63, 196, 255)),
}
VELHO = (240, 84, 84)


def _f(tam, negrito=False):
    try:
        return ImageFont.truetype("segoeuib.ttf" if negrito else "segoeui.ttf", tam)
    except OSError:  # servidor Linux (pacote fonts-open-sans)
        return ImageFont.truetype("OpenSans-Bold.ttf" if negrito else "OpenSans-Regular.ttf", tam)


def _quebrar(d, texto, fonte, larg):
    linhas, atual = [], ""
    for p in texto.split():
        t = f"{atual} {p}".strip()
        if atual and d.textlength(t, fonte) > larg:
            linhas.append(atual)
            atual = p
        else:
            atual = t
    return linhas + [atual]


def _mistura(a, b, t):
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


def _fundo(casa, larg, alt):
    """Fundo nas cores da casa e a cor de destaque dela."""
    cantos, cor = CASAS.get(casa.lower(), ((GRAFITE, GRAFITE, ESCURO, ESCURO), PRATA))
    img = Image.new("RGB", (2, 2))
    img.putdata(cantos)
    return img.resize((larg, alt), Image.BICUBIC), cor


def _logo_casa(casa, larg, alt):
    """Logo oficial cabendo em larg x alt; None quando nao ha arquivo."""
    if casa.lower() not in CASAS:
        return None
    try:
        with Image.open(Path(__file__).with_name("casas") / f"{casa.lower()}.png") as arquivo:
            logo = arquivo.convert("RGBA")
    except OSError:
        return None
    k = min(larg / logo.width, alt / logo.height)
    return logo.resize((round(logo.width * k), round(logo.height * k)), Image.LANCZOS)


def mini(p, br):
    """Miniatura da lista do app: so a casa e a odd, para dar para ler."""
    larg, alt = 208, 256
    img, cor = _fundo(p["casa"], larg, alt)
    d = ImageDraw.Draw(img)

    def centro(y, texto, cor_, tam, negrito=True):
        while d.textlength(texto, _f(tam, negrito)) > larg - 20:
            tam -= 1
        d.text((larg / 2, y), texto, cor_, _f(tam, negrito), anchor="mm")
        return d.textlength(texto, _f(tam, negrito))

    logo = _logo_casa(p["casa"], larg - 28, 56)
    if logo:
        img.paste(logo, ((larg - logo.width) // 2, 44 - logo.height // 2), logo)
    else:
        centro(44, p["casa"], BRANCO, 42)
    d.line([(24, 84), (larg - 24, 84)], cor, 3)
    if p["odd_base"]:
        w = centro(120, br(p["odd_base"]), VELHO, 40, False)
        d.line([(larg / 2 - w / 2 - 4, 124), (larg / 2 + w / 2 + 4, 124)], VELHO, 4)
    centro(192 if p["odd_base"] else 168, br(p["odd"]), cor, 84)
    b = io.BytesIO()
    img.save(b, "PNG")
    return b.getvalue()


def gerar(p, stake, hora, nome, br):
    d0 = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    f_jogo, f_esc, larg = _f(30, True), _f(29, True), L - 136
    multipla = len(p["pernas"]) > 1
    jogo = _quebrar(d0, p["jogo"].replace(" vs. ", " x "), f_jogo, larg)
    pernas = [(x["mercado"], _quebrar(d0, x["escolha"], f_esc, larg if multipla else larg - 226)) for x in p["pernas"]]
    alt_caixa = 92 + 40 * len(jogo) + 34 + sum(30 + 38 * len(e) + 14 for _, e in pernas) + (52 if multipla else 0) + 190
    alt = 124 + alt_caixa + 92

    img, cor = _fundo(p["casa"], L, alt)
    caixa = Image.new("RGBA", (L, alt))
    ImageDraw.Draw(caixa).rounded_rectangle((40, 116, L - 40, 116 + alt_caixa), 22, (0, 0, 0, 105), (255, 255, 255, 60), 2)
    img.paste(caixa, (0, 0), caixa)
    d = ImageDraw.Draw(img)
    traco = _mistura(ESCURO, BRANCO, .3)

    logo = _logo_casa(p["casa"], 300, 64)
    if logo:
        img.paste(logo, (40, 66 - logo.height // 2), logo)
    else:
        d.text((40, 36), p["casa"], BRANCO, _f(46, True))
    selo, fs = ("GOLDEN BOOST" if p["selo"] == "Golden Boost" else p["selo"].upper()), _f(22, True)
    w = d.textlength(selo, fs)
    d.rounded_rectangle((L - 40 - w - 44, 44, L - 40, 90), 23, cor)
    d.text((L - 40 - w - 22, 67), selo, ESCURO, fs, anchor="lm")

    x, y, dir_ = 68, 138, L - 68
    d.text((x, y), "MÚLTIPLA" if multipla else "SIMPLES", cor, _f(21, True))
    d.text((dir_, y), f"{p['casa'].upper()}  ·  {hora}", CINZA, _f(21), anchor="ra")
    y += 38
    d.line([(x, y), (dir_, y)], traco, 2)
    y += 16
    for l in jogo:
        d.text((x, y), l, BRANCO, f_jogo)
        y += 40
    d.text((x, y), p["liga"], CINZA, _f(21))
    y += 38

    def precos(yy):
        novo = br(p["odd"])
        d.text((dir_, yy), novo, cor, _f(42, True), anchor="rm")
        if not p["odd_base"]:  # entrada antiga, sem a odd original guardada
            return
        velho = br(p["odd_base"])
        xv = dir_ - d.textlength(novo, _f(42, True)) - 40
        d.text((xv + 20, yy - 2), "›", CINZA, _f(30), anchor="mm")
        wv = d.textlength(velho, _f(27))
        d.text((xv, yy), velho, VELHO, _f(27), anchor="rm")
        d.line([(xv - wv - 3, yy + 3), (xv + 3, yy + 3)], VELHO, 3)

    for merc, esc in pernas:
        while d.textlength(merc, _f(20)) > larg:
            merc = merc[:-2].rstrip("…") + "…"
        d.text((x, y), merc, CINZA, _f(20))
        y += 30
        if not multipla:
            precos(y + 19)
        for l in esc:
            d.text((x, y), l, cor, f_esc)
            y += 38
        y += 14
    if multipla:
        d.text((x, y + 20), "Odd total", CINZA, _f(25), anchor="lm")
        precos(y + 20)
        y += 52
    d.line([(x, y), (dir_, y)], traco, 2)
    y += 20
    for rot, val, c, tam in (("Odd total", br(p["odd"]), BRANCO, 27), ("Valor da aposta", f"R$ {br(stake)}", BRANCO, 27),
                             ("Ganho possível", f"R$ {br(stake * p['odd'])}", VERDE, 34)):
        d.text((x, y + 18), rot, CINZA, _f(25), anchor="lm")
        d.text((dir_, y + 18), val, c, _f(tam, True), anchor="rm")
        y += 46

    logo = _marca(68)
    img.paste(logo, (40, alt - 81), logo)
    d.text((122, alt - 62), nome, BRANCO, _f(25, True), anchor="lm")
    d.text((122, alt - 32), "simulação · aposte com responsabilidade · 18+", CINZA, _f(17), anchor="lm")
    d.text((L - 40, alt - 48), "aposte pelo botão abaixo", CINZA, _f(18), anchor="rm")
    b = io.BytesIO()
    img.save(b, "PNG", optimize=True)
    return b.getvalue()


# ---------- cartao do jogo: em andamento e resultado ----------

TINTA = {"green": (0, 168, 89), "red": (208, 36, 44), "anulada": (92, 96, 102), "pendente": (48, 51, 56)}
PLURAL = {"green": ("GREEN", "GREEN"), "red": ("RED", "RED"), "anulada": ("DEVOLVIDA", "DEVOLVIDAS"), "pendente": ("EM ABERTO", "EM ABERTO")}
_figuras = {}


def _figura(url):
    """Escudo ou foto da ESPN; None quando nao da para baixar (o cartao sai sem ela)."""
    if not url or not url.startswith("https://a.espncdn.com/"):
        return None
    if url not in _figuras:
        if len(_figuras) > 200:
            _figuras.clear()
        # os escudos tem uma versao propria para fundo escuro
        escura = url.replace("/500/scoreboard/", "/500-dark/").replace("/500/", "/500-dark/")
        for u in dict.fromkeys((escura, url)):
            try:
                with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=10) as r:
                    _figuras[url] = Image.open(io.BytesIO(r.read(3_000_000))).convert("RGBA")
                    break
            except Exception:
                continue
    return _figuras.get(url)


def _marca(tam):
    with Image.open(Path(__file__).with_name("logo.png")) as arquivo:
        logo = arquivo.convert("RGBA").resize((tam, tam), Image.LANCZOS)
    masc = Image.new("L", (tam * 4, tam * 4))
    ImageDraw.Draw(masc).ellipse((0, 0, masc.width - 1, masc.height - 1), 255)
    logo.putalpha(masc.resize((tam, tam), Image.LANCZOS))
    return logo


def _nome_marca(alt):
    """So o nome BRZ, com a letra do logo e sem o emblema."""
    with Image.open(Path(__file__).with_name("logo-transparente.png")) as arquivo:
        logo = arquivo.convert("RGBA")
    nome = logo.crop((0, round(logo.height * .815), logo.width, logo.height))
    nome = nome.crop(nome.getchannel("A").point(lambda v: 255 * (v > 40)).getbbox())
    return nome.resize((round(nome.width * alt / nome.height), alt), Image.LANCZOS)


def _fc(tam, peso="Bold"):
    """Letra condensada dos placares (Barlow Condensed, licenca livre em fontes/OFL.txt)."""
    return ImageFont.truetype(str(Path(__file__).with_name("fontes") / f"BarlowCondensed-{peso}.ttf"), tam)


def _num(n):
    return f"{n:g}".replace(".", ",")


def jogo(c):
    """c: fase, tempo, times [[nome, gols, escudo]], data, nome e linhas [{titulo, sub, status, pernas, foto, escudo}].
    Placar de transmissao: fundo liso, um time por linha e as apostas em lista. Desenha maior e reduz, para as bordas ficarem lisas."""
    W, M = 1600, 72
    PRETO, OSSO, APAGADO, FIO = (15, 16, 18), (244, 243, 239), (146, 150, 156), (50, 53, 58)
    vivo = c["fase"] == "vivo"
    alturas = [184 if len(l["pernas"]) == 1 else 156 + 62 * len(l["pernas"]) for l in c["linhas"]]
    topo = 600
    H = topo + sum(alturas) + 110
    img = Image.new("RGBA", (W, H), PRETO)
    d = ImageDraw.Draw(img)

    def escrever(xy, texto, cor, tam, anchor="lm", larg=None, peso="Bold"):
        """Diminui e, se ainda nao couber, corta. Devolve a largura usada."""
        while larg and tam > 34 and d.textlength(texto, _fc(tam, peso)) > larg:
            tam -= 2
        while larg and len(texto) > 4 and d.textlength(texto, _fc(tam, peso)) > larg:
            texto = texto[:-2].rstrip("… ") + "…"
        d.text(xy, texto, cor, _fc(tam, peso), anchor=anchor)
        return d.textlength(texto, _fc(tam, peso))

    def colar(fig, cx, cy, larg, alt, rodape=False):
        if fig is None:
            return
        k = min(larg / fig.width, alt / fig.height)
        fig = fig.resize((max(1, int(fig.width * k)), max(1, int(fig.height * k))), Image.LANCZOS)
        img.alpha_composite(fig, (int(cx - fig.width / 2), int(cy + alt / 2 - fig.height) if rodape else int(cy - fig.height / 2)))

    colar(_nome_marca(46), W / 2, 84, 400, 46)
    x = M
    if vivo:
        d.ellipse((M, 71, M + 26, 97), TINTA["red"])
        x += 46
    escrever((x, 84), "EM ANDAMENTO" if vivo else "RESULTADO FINAL", OSSO, 54, "lm")
    escrever((W - M, 84), " · ".join(x for x in (c["tempo"], c.get("relogio") or c["data"]) if x), APAGADO, 46, "rm", 560, "Medium")

    gols = [t[1] for t in c["times"]]
    tem_placar = None not in gols
    n = [int(g) if str(g).isdigit() else 0 for g in gols]
    for i, (nome, g, escudo) in enumerate(c["times"]):
        y = 240 + 164 * i
        fig = _figura(escudo)
        colar(fig, M + 66, y, 132, 132)
        perdeu = tem_placar and not vivo and n[i] < n[1 - i]
        cor = APAGADO if perdeu else OSSO
        escrever((M + 176 if fig else M, y), nome.upper(), cor, 104, "lm", W - 2 * M - 176 - 260)
        if tem_placar:
            escrever((W - M, y), str(g), cor, 176, "rm")

    conta = [(s, sum(l["status"] == s for l in c["linhas"])) for s in PLURAL]
    conta = [(q, s) for s, q in conta if q]
    escrever((M, topo - 58), "APOSTA" if len(c["linhas"]) == 1 else "APOSTAS", APAGADO, 44, "lm", peso="SemiBold")
    if len(c["linhas"]) > 1:
        x = W - M
        for q, s in reversed(conta):
            x -= escrever((x, topo - 58), f"{q} {PLURAL[s][q > 1]}", _mistura(TINTA[s], BRANCO, .25 if s in ("green", "red") else .6), 44, "rm") + 36

    fotos = [_figura(l["foto"]) for l in c["linhas"]]
    figs = [f or _figura(l["escudo"]) for f, l in zip(fotos, c["linhas"])]
    xt, dir_ = M + 262 + (190 if any(figs) else 0), W - M
    y = topo
    for l, alt, foto, fig in zip(c["linhas"], alturas, fotos, figs):
        s = l["status"]
        d.line([(M, y), (dir_, y)], FIO, 3)
        d.rounded_rectangle((M, y + alt / 2 - 70, M + 222, y + alt / 2 + 70), 36, TINTA[s])
        escrever((M + 111, y + alt / 2), {"green": "GREEN", "red": "RED", "anulada": "DEVOLVIDA", "pendente": "EM JOGO" if vivo else "CONFERINDO"}[s],
                 BRANCO, 64, "mm", 194)
        if foto:
            colar(foto, M + 336, y + alt / 2, 190, min(alt, 184) - 6, True)
        else:
            colar(fig, M + 336, y + alt / 2, 120, 120)
        if len(l["pernas"]) > 1:
            escrever((xt, y + 56), l["titulo"], OSSO, 64, "lm", dir_ - xt)
            escrever((xt, y + 112), l["sub"], APAGADO, 42, "lm", dir_ - xt, "Medium")
            for i, p in enumerate(l["pernas"]):
                yy = y + 172 + 62 * i
                num = f"{_num(p['feito'])} / {_num(p['linha'])}" if p["feito"] is not None else p["nota"] or ""
                wn = escrever((dir_, yy), num, OSSO, 48, "rm") if num else 0
                cor = {"green": (70, 214, 140), "red": (255, 104, 104)}.get(p["res"], OSSO)
                escrever((xt, yy), p["texto"], cor, 46, "lm", dir_ - wn - 30 - xt, "SemiBold")
        else:
            p, wn = l["pernas"][0], 0
            if p["feito"] is not None:
                falta = p.get("falta")
                pe = (f"falta{'m' * (falta > 1)} {falta} · " if falta else "") + f"linha {_num(p['linha'])}"
                wn = escrever((dir_, y + 74), _num(p["feito"]), OSSO, 104, "rm")
                wn = max(wn, escrever((dir_, y + 140), pe, APAGADO, 40, "rm", peso="Medium")) + 40
            elif p["nota"]:
                wn = escrever((dir_, y + alt / 2), p["nota"], APAGADO, 46, "rm", peso="SemiBold") + 40
            escrever((xt, y + 68), l["titulo"], OSSO, 70, "lm", dir_ - wn - xt)
            escrever((xt, y + 128), l["sub"], APAGADO, 42, "lm", dir_ - wn - xt, "Medium")
            if p.get("falta"):  # quanto do caminho ja foi
                d.rectangle((xt, y + 164, dir_, y + 171), FIO)
                if p["feito"]:
                    d.rectangle((xt, y + 164, xt + (dir_ - xt) * p["feito"] / (p["feito"] + p["falta"]), y + 171), OSSO)
        y += alt
    d.line([(M, y), (dir_, y)], FIO, 3)
    escrever((M, y + 56), c["nome"], OSSO, 40, "lm")
    escrever((dir_, y + 56), "18+ aposte com responsabilidade", APAGADO, 38, "rm", peso="Medium")
    b = io.BytesIO()
    img.convert("RGB").resize((1000, round(H * 1000 / W)), Image.LANCZOS).save(b, "PNG")
    return b.getvalue()


# ---------- tabela de lucro ----------

VERMELHO = (255, 92, 92)


def tabela(c, reais):
    """Lucro do dia, da semana ou do mes, com o dia a dia. Desenha no dobro do tamanho e reduz."""
    W, M = 2160, 100
    duas = len(c["linhas"]) > 8
    por_coluna = (len(c["linhas"]) + 1) // 2 if duas else len(c["linhas"])
    passo = 76 if duas else 104
    y_mes, y_tab = 780, 1160
    y_pe = y_tab + 190 + passo * por_coluna + 50
    H = y_pe + 210
    cor = lambda v: CINZA if v is None else VERMELHO if v < 0 else VERDE
    img = Image.new("RGB", (1, 256))
    for y in range(256):
        img.putpixel((0, y), _mistura((30, 32, 34), (10, 11, 12), y / 255))
    img = img.resize((W, H), Image.BICUBIC)
    # luz suave na cor do resultado, atras do valor principal
    luz = Image.radial_gradient("L").point(lambda v: round(72 * max(0, 1 - v / 176) ** 1.6)).resize((2700, 1800), Image.BICUBIC)
    img.paste(Image.new("RGB", luz.size, cor(c["valor"])), (0, -580), luz)
    img = img.convert("RGBA")

    def caixa(xy, raio=52, fundo=(255, 255, 255, 13), borda=(255, 255, 255, 34)):
        cam = Image.new("RGBA", (W, H))
        ImageDraw.Draw(cam).rounded_rectangle(xy, raio, fundo, borda, 3 if borda else 0)
        img.alpha_composite(cam)

    def texto(xy, t, cor_, tam, larg, anchor, negrito=True):
        d = ImageDraw.Draw(img)
        while tam > 24 and d.textlength(t, _f(tam, negrito)) > larg:
            tam -= 2
        d.text(xy, t, cor_, _f(tam, negrito), anchor=anchor)

    with Image.open(Path(__file__).with_name("logo-transparente.png")) as arquivo:
        logo = arquivo.convert("RGBA")
    logo = logo.resize((round(logo.width * 560 / logo.height), 560), Image.LANCZOS)
    img.alpha_composite(logo, (M + 40, 110))
    x = M + 40 + logo.width + 130
    larg = W - M - x
    texto((x, 235), c["titulo"], PRATA, 76, larg, "lm")
    texto((x - 8, 405), reais(c["valor"]), cor(c["valor"]), 230, larg, "lm")
    if c["sub"]:
        texto((x, 565), c["sub"], CINZA, 56, larg, "lm", False)

    div = 1300
    caixa((M, y_mes, div - 20, y_mes + 290))
    texto((M + 64, y_mes + 80), c["titulo2"], CINZA, 50, div - M - 150, "lm")
    texto((M + 60, y_mes + 185), reais(c["valor2"]), cor(c["valor2"]), 128, div - M - 150, "lm")
    caixa((div + 20, y_mes, W - M, y_mes + 290))
    x1, x2 = div + 84, W - M - 64
    texto((x1, y_mes + 80), c["titulo_acerto"], CINZA, 50, x2 - x1, "lm")
    texto((x1 - 4, y_mes + 185), c["acerto"], BRANCO, 128, 330, "lm")
    texto((x2, y_mes + 152), f"{c['greens']} green", VERDE, 46, 270, "rm")
    texto((x2, y_mes + 216), f"{c['reds']} red", VERMELHO, 46, 270, "rm")

    caixa((M, y_tab, W - M, y_pe))
    texto((M + 64, y_tab + 92), c["faixa"], BRANCO, 58, W - 2 * M - 130, "lm")
    vao = 100
    larg = (W - 2 * M - 128 - vao) / 2 if duas else W - 2 * M - 128
    tam = 46 if duas else 58
    for i, (rotulo, v) in enumerate(c["linhas"]):
        x = M + 64 + (larg + vao) * (i // por_coluna)
        y = y_tab + 165 + passo * (i % por_coluna)
        if i == 0 and c["destaque"]:
            caixa((x - 28, y + 5, x + larg + 28, y + passo - 5), 24, (*cor(v), 38), None)
        elif i % por_coluna and not (i == 1 and c["destaque"]):
            caixa((x, y - 1, x + larg, y + 1), 0, (255, 255, 255, 22), None)
        texto((x, y + passo / 2), rotulo, PRATA, tam, larg / 2, "lm", False)
        texto((x + larg, y + passo / 2), "—" if v is None else reais(v), cor(v), tam, larg / 2, "rm")

    texto((W / 2, y_pe + 78), c["rodape"], PRATA, 46, W - 2 * M, "mm")
    texto((W / 2, y_pe + 140), f"{c['regra']} · 18+", CINZA, 40, W - 2 * M, "mm", False)
    b = io.BytesIO()
    img.convert("RGB").resize((W // 2, H // 2), Image.LANCZOS).save(b, "PNG")
    return b.getvalue()
