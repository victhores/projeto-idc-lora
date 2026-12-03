"""Caixa impressa em 3D do no LoRa, para trilho DIN (desafio "encapsulamento impresso").

Rev B da caixa, para a placa-base rev A com o Heltec no footprint correto (U2).
Medidas e posicoes da placa (125 x 95 mm) vem de layout_placa.json, gerado a partir do KiCad
por extrair_layout.py. Se o layout mudar: rodar extrair_layout.py e depois este script.

    python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt   # uma vez
    .venv/bin/python encapsulamento.py            # confere interferencias e grava os STL
    .venv/bin/python encapsulamento.py --ver      # abre no OCP CAD Viewer do VS Code

Eixos: X = comprimento da placa (USB do Heltec em X negativo), Y = largura (antena em Y
positivo), Z = altura. Medidas em mm. Origem no centro da placa, Z = 0 embaixo da caixa.
"""

import json
import sys
from pathlib import Path

import cadquery as cq

AQUI = Path(__file__).resolve().parent
LAYOUT = json.loads((AQUI / "layout_placa.json").read_text(encoding="utf-8"))

# ---------------------------------------------------------------------------
# 1. Medidas que voce pode precisar ajustar
# ---------------------------------------------------------------------------
PCB_C = LAYOUT["placa"]["comprimento"]    # 125 mm
PCB_L = LAYOUT["placa"]["largura"]        # 95 mm
PCB_E = 1.6                               # espessura da placa
FOLGA = 1.0                               # placa ate a parede (placa cortada a mao: medir!)
ALT_SOB = 5.0                             # postes: espaco embaixo da placa (pontas soldadas)
ALT_SOBRE = 20.0                          # topo da placa ate a face de baixo da tampa

PAREDE, FUNDO, TAMPA_E = 2.4, 2.4, 2.0    # espessuras (2,4 = 6 linhas de 0,4)
RAIO = 2.5                                # arredondamento das quinas por fora

# Pilha do Heltec: barra femea na placa-base + espacador plastico da barra macho do Heltec
BARRA_FEMEA = 8.5
ESPACADOR_MACHO = 2.5
HELTEC_PCB = 1.2
ADS_PCB = 1.6
BORNE_ALT = 10.0                          # altura do borne KF301 / MKDS acima da placa

# ---------------------------------------------------------------------------
# 2. Medidas derivadas
# ---------------------------------------------------------------------------
IN_X, IN_Y = PCB_C + 2 * FOLGA, PCB_L + 2 * FOLGA       # vao interno
EXT_X, EXT_Y = IN_X + 2 * PAREDE, IN_Y + 2 * PAREDE
Z_PCB = FUNDO + ALT_SOB                   # face de baixo da placa
TOPO_PCB = Z_PCB + PCB_E                  # face de cima da placa
ALT_BASE = TOPO_PCB + ALT_SOBRE           # altura da base (a tampa apoia aqui)
ALT_TOTAL = ALT_BASE + TAMPA_E

FUROS_PCB = [tuple(f) for f in LAYOUT["furos"]]

# Heltec (posicoes reais dos pinos; o resto vem do desenho oficial da Heltec V3)
H = LAYOUT["heltec"]
P1X, P1Y = H["pino1_j2"]                  # pino 1 da J2 (GND), na ponta do USB
J3Y = H["pino1_j3"][1]                    # fileira J3 (em cima)
H_X0, H_X1 = P1X - 3.43, P1X + 46.77      # placa do Heltec 50,2 mm
H_Y0, H_Y1 = P1Y - 1.32, J3Y + 1.32       # 25,5 mm
HY = (P1Y + J3Y) / 2                      # eixo do USB-C
USB_X0 = P1X - 4.79                       # face do USB-C (sai 1,4 mm da placa do Heltec)
Z_HELTEC = TOPO_PCB + BARRA_FEMEA + ESPACADOR_MACHO   # face de baixo da placa do Heltec
Z_HELTEC_TOPO = Z_HELTEC + HELTEC_PCB
Z_USB = Z_HELTEC_TOPO + 1.6               # centro do USB-C (3,2 mm de altura)
# Area visivel do OLED e botoes, medidos no pinout oficial da Heltec (conferir na placa)
OLED = ((P1X + 14.9, P1X + 41.2), (J3Y - 17.0, J3Y - 2.7))
BOTOES = {"PRG": (P1X - 0.3, J3Y - 3.3), "RST": (P1X - 0.3, J3Y - 19.7)}

# Antena: SMA femea de painel na parede de cima, logo depois da ponta do Heltec (IPEX)
SMA_X = H_X1 + 5.5
SMA_Z = TOPO_PCB + 14.0
SMA_FURO = 6.6                            # rosca 1/4"-36

# Parafusos da tampa: torres nas quinas, metade dentro da parede (nao tocam a placa)
TORRE_D = 6.8
TORRE_DESL = 1.8                          # centro da torre alem da quina interna
TORRES = [(sx * (IN_X / 2 + TORRE_DESL), sy * (IN_Y / 2 + TORRE_DESL)) for sx in (-1, 1) for sy in (-1, 1)]

# Clipe DIN: trilho ao longo de X (caixa "deitada" no painel, OLED legivel)
CLIPE_PARAFUSOS = [(0.0, -24.0), (0.0, 22.0)]


# ---------------------------------------------------------------------------
# 3. Funcoes de apoio
# ---------------------------------------------------------------------------
def caixa(x, y, z):
    """Bloco definido pelos intervalos (min, max) em X, Y e Z."""
    return (cq.Workplane("XY")
            .box(x[1] - x[0], y[1] - y[0], z[1] - z[0])
            .translate(((x[0] + x[1]) / 2, (y[0] + y[1]) / 2, (z[0] + z[1]) / 2)))


def cilindro(x, y, z0, d, h):
    return cq.Workplane("XY").circle(d / 2).extrude(h).translate((x, y, z0))


def tubo(x, y, z0, d_ext, d_int, h):
    return cilindro(x, y, z0, d_ext, h).cut(cilindro(x, y, z0 - 0.1, d_int, h + 0.2))


def perfil_xz(pontos, y0, y1):
    """Desenha um perfil no plano XZ (pontos (x, z)) e o estende de y0 a y1."""
    solido = cq.Workplane("XY").polyline(pontos).close().extrude(y1 - y0)
    return solido.rotate((0, 0, 0), (1, 0, 0), 90).translate((0, y1, 0))


def contorno_externo(h, z0=0.0):
    """Retangulo arredondado da caixa + as torres das quinas."""
    s = cq.Workplane("XY").box(EXT_X, EXT_Y, h, centered=(True, True, False)).edges("|Z").fillet(RAIO)
    for x, y in TORRES:
        s = s.union(cilindro(x, y, 0, TORRE_D, h))
    return s.translate((0, 0, z0))


# ---------------------------------------------------------------------------
# 4. Placa e componentes (posicoes do KiCad, alturas tipicas) - para conferir interferencias
# ---------------------------------------------------------------------------
ALTURAS = {                                # altura acima da placa, pelo nome do footprint
    "TerminalBlock": BORNE_ALT, "Relay_SPDT": 15.6, "DIP-4": 4.5, "R_Axial": 3.5, "DO-35": 3.0,
    "DO-41": 3.5, "DO-15": 4.5, "DO-201AD": 6.5, "C_Disc_D5.0": 9.0, "C_Disc_D7.5": 14.0,
    "CP_Radial_D8.0": 13.0, "CP_Radial_D5.0": 12.5, "LED_D3.0": 6.5, "TO-92": 6.5,
    "PinHeader_1x03": 10.0, "PinHeader_1x08": 8.5, "PinSocket": BARRA_FEMEA, "TRACO_TSR-1": 10.2,
}


def placa_e_componentes():
    """Blocos simples para ver se cabe. Retorna {nome: (solido, cor)}."""
    z = TOPO_PCB
    placa = caixa((-PCB_C / 2, PCB_C / 2), (-PCB_L / 2, PCB_L / 2), (Z_PCB, TOPO_PCB))
    for x, y in FUROS_PCB:
        placa = placa.cut(cilindro(x, y, Z_PCB - 0.1, 3.2, PCB_E + 0.2))
    pecas = {"placa": (placa, "darkgreen")}
    for ref, c in LAYOUT["componentes"].items():
        if ref == "U2" or c["fab"] is None:
            continue
        alt = next((a for k, a in ALTURAS.items() if k in c["footprint"]), 3.0)
        x0, x1, y0, y1 = c["fab"]
        cor = "seagreen" if "Terminal" in c["footprint"] else "deepskyblue" if "Relay" in c["footprint"] else "dimgray"
        pecas[ref] = (caixa((x0, x1), (y0, y1), (z, z + alt)), cor)
    for x, y in FUROS_PCB:                 # cabeca dos parafusos M3 da placa
        pecas[f"parafuso {x},{y}"] = (cilindro(x, y, z, 5.6, 2.4), "silver")

    # Heltec nas barras femeas
    zh, zt = Z_HELTEC, Z_HELTEC_TOPO
    pecas["barras femeas"] = (caixa((P1X - 1.3, P1X + 44.5), (P1Y - 1.3, P1Y + 1.3), (z, z + BARRA_FEMEA))
                              .union(caixa((P1X - 1.3, P1X + 44.5), (J3Y - 1.3, J3Y + 1.3), (z, z + BARRA_FEMEA))), "black")
    pecas["heltec"] = (caixa((H_X0, H_X1), (H_Y0, H_Y1), (zh, zt)), "white")
    pecas["oled"] = (caixa((OLED[0][0] - 3, OLED[0][1] + 1), (OLED[1][0] - 1.5, OLED[1][1] + 1.5), (zt, zt + 3.5)), "black")
    pecas["usb-c"] = (caixa((USB_X0, USB_X0 + 7.3), (HY - 4.5, HY + 4.5), (zt, zt + 3.2)), "silver")
    for nome, (bx, by) in BOTOES.items():
        pecas[nome] = (caixa((bx - 2, bx + 2), (by - 1.5, by + 1.5), (zt, zt + 2.0)), "silver")
    pecas["ipex"] = (cilindro(P1X + 44.5, HY, zt, 3, 1.5), "gold")
    pecas["bateria (embaixo)"] = (caixa((H_X0 + 1, H_X0 + 7), (HY - 3, HY + 3), (zh - 3.0, zh)), "white")

    # modulo ADS1115 deitado sobre o soquete J13, corpo para Y negativo
    a = LAYOUT["ads1115"]
    ax = (a["pino1"][0] + a["pino10"][0]) / 2
    ay = a["pino1"][1]
    za = z + BARRA_FEMEA + 2.5
    pecas["ads1115"] = (caixa((ax - 14, ax + 14), (ay - 14.5, ay + 2.0), (za, za + ADS_PCB + 2.0)), "midnightblue")

    # SMA de painel (por dentro: porca 8 mm e rosca ate 8 mm para dentro)
    yi = IN_Y / 2
    pecas["sma"] = (cq.Workplane("XZ").polygon(6, 9.3).extrude(2.5).translate((SMA_X, yi, SMA_Z))
                    .union(cq.Workplane("XZ").circle(3.15).extrude(8).translate((SMA_X, yi, SMA_Z))), "gold")
    return pecas


def cabo_usb():
    """Capa de um cabo USB-C comum (12,5 x 7 mm) encostada no conector: precisa passar livre."""
    return caixa((USB_X0 - 30, USB_X0 - 0.3), (HY - 6.25, HY + 6.25), (Z_USB - 3.5, Z_USB + 3.5))


# ---------------------------------------------------------------------------
# 5. Base da caixa
# ---------------------------------------------------------------------------
def janela_borne(t, folga_lado=0.8):
    """Janela na parede em frente a entrada dos fios de um borne."""
    x0, x1, y0, y1 = t["caixa"]
    zz = (TOPO_PCB + 0.6, TOPO_PCB + BORNE_ALT + 0.5)
    if t["parede"] in ("x-", "x+"):
        x = -(IN_X / 2 + PAREDE / 2) if t["parede"] == "x-" else IN_X / 2 + PAREDE / 2
        return caixa((x - 3, x + 3), (y0 + folga_lado, y1 - folga_lado), zz)
    y = -(IN_Y / 2 + PAREDE / 2) if t["parede"] == "y-" else IN_Y / 2 + PAREDE / 2
    return caixa((x0 + folga_lado, x1 - folga_lado), (y - 3, y + 3), zz)


def recorte_usb():
    """Rasgo aberto em cima na parede da esquerda: a capa do cabo entra ate o conector."""
    x = -(IN_X / 2 + PAREDE / 2)
    return caixa((x - 3, x + 3), (HY - 7.0, HY + 7.0), (Z_USB - 5.5, ALT_BASE + 5))


def base():
    corpo = contorno_externo(ALT_BASE)
    vao = cq.Workplane("XY").box(IN_X, IN_Y, ALT_BASE, centered=(True, True, False)).edges("|Z").fillet(1.0)
    corpo = corpo.cut(vao.translate((0, 0, FUNDO)))
    for x, y in TORRES:                        # torres da tampa: furo de 2,5 mm para M3 autoatarraxante
        corpo = corpo.union(cilindro(x, y, FUNDO, TORRE_D, ALT_BASE - FUNDO))
        corpo = corpo.cut(cilindro(x, y, ALT_BASE - 12, 2.5, 12.1))
    for x, y in FUROS_PCB:                     # postes da placa (M3 x 6 autoatarraxante)
        corpo = corpo.union(cilindro(x, y, FUNDO - 0.1, 7, ALT_SOB + 0.1))
        corpo = corpo.cut(cilindro(x, y, FUNDO + 0.6, 2.5, ALT_SOB))

    for t in LAYOUT["bornes"]:
        corpo = corpo.cut(janela_borne(t))
    corpo = corpo.cut(recorte_usb())
    yi = IN_Y / 2 - 0.5
    corpo = corpo.cut(cq.Workplane("XZ").circle(SMA_FURO / 2).extrude(-(PAREDE + 2)).translate((SMA_X, yi, SMA_Z)))

    # clipe DIN: parafusos M3 de cabeca chata vindos de dentro (cabeca embutida no fundo)
    for x, y in CLIPE_PARAFUSOS:
        corpo = corpo.cut(cilindro(x, y, -0.1, 3.4, FUNDO + 0.2))
        corpo = corpo.cut(cq.Workplane("XY").circle(3.3).workplane(offset=-1.75).circle(1.6)
                          .loft().translate((x, y, FUNDO + 0.05)))
    return corpo


# ---------------------------------------------------------------------------
# 6. Tampa (modelada na posicao de uso: face de baixo em Z = ALT_BASE)
# ---------------------------------------------------------------------------
ROTULOS = []                                   # (texto, x, y, tamanho, alinhamento)
for t in LAYOUT["bornes"]:
    nomes = {"J1": ["+24", "0V"], "J2": ["+24", "0V"], "J4": ["DI1", "DI2", "COM"], "J5": ["DI3", "DI4", "COM"],
             "J6": ["COM", "NA", "NF"], "J7": ["COM", "NA", "NF"], "J8": ["AI1", "AI2", "0V"]}[t["ref"]]
    for (px, py), n in zip(t["pinos"], nomes):
        if t["parede"] == "x-":
            ROTULOS.append((n, px + 3.6, py, 2.6, "esq"))
        elif t["parede"] == "x+":
            ROTULOS.append((n, px - 3.6, py, 2.6, "dir"))
        else:
            ROTULOS.append((n, px, py + 4.6, 2.6, "centro"))
_rele = lambda ref: ((LAYOUT["componentes"][ref]["fab"][0] + LAYOUT["componentes"][ref]["fab"][1]) / 2,
                     (LAYOUT["componentes"][ref]["fab"][2] + LAYOUT["componentes"][ref]["fab"][3]) / 2)
_y = lambda ref: sum(p[1] for p in next(t for t in LAYOUT["bornes"] if t["ref"] == ref)["pinos"]) / len(
    next(t for t in LAYOUT["bornes"] if t["ref"] == ref)["pinos"])
ROTULOS += [("24V ENTRADA", -46.5, _y("J1"), 2.6, "esq"), ("24V SAIDA", -46.5, _y("J2"), 2.6, "esq"),
            ("DO1", _rele("K1")[0], _rele("K1")[1] + 10.3, 3.0, "centro"),
            ("DO2", _rele("K2")[0], _rele("K2")[1] + 10.3, 3.0, "centro"),
            ("NÓ LoRa IdC", -27.5, 8.5, 4.5, "centro"), ("PRG", BOTOES["PRG"][0] + 3.2, BOTOES["PRG"][1], 2.2, "esq"),
            ("RST", BOTOES["RST"][0] + 3.2, BOTOES["RST"][1], 2.2, "esq")]


def texto(txt, x, y, tam, alinhar, prof):
    halign = {"esq": "left", "dir": "right", "centro": "center"}[alinhar]
    return (cq.Workplane("XY").text(txt, tam, prof + 0.1, halign=halign, valign="center", kind="bold")
            .translate((x, y, ALT_TOTAL - prof)))


def tampa():
    z0, z1 = ALT_BASE, ALT_TOTAL
    t = contorno_externo(TAMPA_E, z0)
    # saia de encaixe por dentro das paredes (0,25 mm de folga, 3 mm de altura)
    saia_ext = cq.Workplane("XY").box(IN_X - 0.5, IN_Y - 0.5, 3.0, centered=(True, True, False)).edges("|Z").fillet(0.75)
    saia_int = cq.Workplane("XY").box(IN_X - 3.3, IN_Y - 3.3, 3.2, centered=(True, True, False)).translate((0, 0, -0.1))
    saia = saia_ext.cut(saia_int).translate((0, 0, z0 - 3.0))
    for x, y in TORRES:
        saia = saia.cut(cilindro(x, y, z0 - 4, TORRE_D + 0.8, 5))
    saia = saia.cut(caixa((-IN_X / 2 - 1, -IN_X / 2 + 3), (HY - 7.5, HY + 7.5), (z0 - 4, z0)))       # USB
    saia = saia.cut(caixa((SMA_X - 7, SMA_X + 7), (IN_Y / 2 - 3, IN_Y / 2 + 1), (z0 - 4, z0)))        # SMA
    t = t.union(saia)
    # lingua que fecha o rasgo do USB por cima (desce ate 1 mm acima da capa do cabo)
    x = -(IN_X / 2 + PAREDE / 2)
    t = t.union(caixa((x - PAREDE / 2 + 0.2, x + PAREDE / 2 - 0.2), (HY - 6.8, HY + 6.8), (Z_USB + 4.5, z0)))

    furo = lambda x, y: cilindro(x, y, z0 - 5, 3.4, 10).union(
        cq.Workplane("XY").circle(1.7).workplane(offset=1.8).circle(3.5).loft().translate((x, y, z1 - 1.8 + 0.01)))
    for x, y in TORRES:                        # M3 cabeca chata, escareado
        t = t.cut(furo(x, y))

    zz = (z0 - 6, z1 + 1)
    (ox0, ox1), (oy0, oy1) = OLED                # janela do OLED com chanfro de 1 mm por fora
    t = t.cut(caixa((ox0 - 1.0, ox1 + 1.0), (oy0 - 1.0, oy1 + 1.0), zz))
    t = t.cut(cq.Workplane("XY").rect(ox1 - ox0 + 2, oy1 - oy0 + 2).workplane(offset=1.01)
              .rect(ox1 - ox0 + 4, oy1 - oy0 + 4).loft().translate(((ox0 + ox1) / 2, (oy0 + oy1) / 2, z1 - 1.0)))

    for led in LAYOUT["leds"]:                 # guia de luz: tubo da tampa ate 3,5 mm acima do LED
        x, y = led["centro"]
        h = z0 - (TOPO_PCB + ALTURAS["LED_D3.0"] + 3.5)
        t = t.union(tubo(x, y, z0 - h, 6.0, 3.4, h + 0.1)).cut(cilindro(x, y, z0 - h - 1, 3.4, h + TAMPA_E + 2))
    for bx, by in BOTOES.values():             # PRG e RST do Heltec: guia para um clipe/palito
        h = z0 - (Z_HELTEC_TOPO + 2.0 + 1.5)
        t = t.union(tubo(bx, by, z0 - h, 5.0, 2.6, h + 0.1)).cut(cilindro(bx, by, z0 - h - 1, 2.6, h + TAMPA_E + 2))

    for b in LAYOUT["bornes"]:                 # chave de fenda dos parafusos dos bornes
        xs = [p[0] for p in b["pinos"]]; ys = [p[1] for p in b["pinos"]]
        if b["parede"] in ("x-", "x+"):
            t = t.cut(caixa((xs[0] - 2.25, xs[0] + 2.25), (min(ys) - 2.3, max(ys) + 2.3), zz))
        else:
            t = t.cut(caixa((min(xs) - 2.3, max(xs) + 2.3), (ys[0] - 2.25, ys[0] + 2.25), zz))

    for c in ("K1", "K2"):                     # ventilacao sobre os reles
        x0, x1, y0, y1 = LAYOUT["componentes"][c]["fab"]
        x, y = (x0 + x1) / 2, (y0 + y1) / 2
        for i in range(5):
            xv = x - 7 + i * 3.5
            t = t.cut(caixa((xv - 0.9, xv + 0.9), (y - 5.5, y + 5.5), zz))

    for txt, x, y, tam, al in ROTULOS:         # rotulos gravados 0,6 mm na face de cima
        t = t.cut(texto(txt, x, y, tam, al, 0.6))
    return t


# ---------------------------------------------------------------------------
# 7. Clipe de trilho DIN (parafusado embaixo da base). Trilho ao longo de X.
# ---------------------------------------------------------------------------
def clipe_din():
    """Gancho fixo do lado Y positivo (antena, em cima no painel); haste flexivel com trava do
    lado Y negativo (em baixo). Apoia-se o gancho na aba de cima do trilho e empurra-se a parte de
    baixo ate a trava estalar. Para soltar, puxa-se a haste com uma chave de fenda por baixo.
    Modelado com o trilho ao longo de Y e girado 90 graus no fim.
    """
    borda = 17.5                       # meia largura do trilho de 35 mm
    placa_z = (-2.0, 0.0)
    labio = (-4.9, -3.4)               # o labio fica 1,4 mm abaixo da placa: aba de 1 mm + folga
    y = (-14.0, 14.0)

    clipe = caixa((-28, 26), y, placa_z)
    clipe = clipe.union(caixa((borda + 0.3, 26), y, (labio[0], placa_z[0])))   # gancho fixo
    clipe = clipe.union(caixa((borda - 1.5, 26), y, labio))

    haste_x = (-borda - 2.1, -borda - 0.5)
    fenda = 0.6
    clipe = clipe.cut(caixa((haste_x[0] - fenda, haste_x[1] + fenda), (y[0] - 0.1, 10), (placa_z[0] - 0.1, 0.1)))
    clipe = clipe.union(caixa(haste_x, (-12, 14), (labio[0], placa_z[1])))
    trava = perfil_xz([(haste_x[0], labio[0]), (-borda + 1.5, labio[0] + 1.0),
                       (-borda + 1.5, labio[1]), (haste_x[0], labio[1])], -12, -4)
    clipe = clipe.union(trava)
    for x in (-24, 22):                # furos M3 (parafusos vem de dentro da base)
        clipe = clipe.cut(cilindro(x, 0, labio[0] - 0.1, 3.4, -labio[0] + 0.2))
        if x > 0:                      # no gancho (4,9 mm) cabe a porca embutida
            clipe = clipe.cut(cq.Workplane("XY").polygon(6, 6.6).extrude(2.6).translate((x, 0, labio[0] - 0.1)))
    return clipe.rotate((0, 0, 0), (0, 0, 1), 90)


def trilho_din(comprimento=160):
    """Trilho TS35 x 7,5 (perfil chapeu), com o topo em Z = 0, ao longo do eixo X."""
    perfil = [(-17.5, 0), (-12.5, 0), (-12.5, -6.5), (12.5, -6.5), (12.5, 0), (17.5, 0),
              (17.5, -1), (13.5, -1), (13.5, -7.5), (-13.5, -7.5), (-13.5, -1), (-17.5, -1)]
    return perfil_xz(perfil, -comprimento / 2, comprimento / 2).rotate((0, 0, 0), (0, 0, 1), 90)


# ---------------------------------------------------------------------------
# 8. Conferencia de interferencias
# ---------------------------------------------------------------------------
def volume(a, b):
    try:
        return a.intersect(b).val().Volume()
    except Exception:
        return 0.0


def conferir(b, t):
    """Volume em comum entre a caixa e cada componente (tem que dar zero)."""
    problemas = []
    for nome, (obj, _) in placa_e_componentes().items():
        if nome == "sma":
            continue                              # a SMA atravessa a parede de proposito
        for peca, s in (("base", b), ("tampa", t)):
            v = volume(obj, s)
            if v > 0.01:
                problemas.append(f"{nome} x {peca}: {v:.2f} mm3")
    v = volume(cabo_usb(), b) + volume(cabo_usb(), t)
    if v > 0.01:
        problemas.append(f"cabo USB-C x caixa: {v:.2f} mm3")
    sma = placa_e_componentes()["sma"][0]
    for nome, (obj, _) in placa_e_componentes().items():
        if nome not in ("sma",) and volume(obj, sma) > 0.01:
            problemas.append(f"SMA x {nome}")
    return problemas


# ---------------------------------------------------------------------------
# 9. Exportacao para a impressora 3D
# ---------------------------------------------------------------------------
def na_mesa(peca, virar=False):
    """Posicao de impressao: vira de cabeca para baixo se pedido e apoia na mesa (Z = 0)."""
    if virar:
        peca = peca.rotate((0, 0, 0), (1, 0, 0), 180)
    bb = peca.val().BoundingBox()
    return peca.translate((-(bb.xmin + bb.xmax) / 2, -(bb.ymin + bb.ymax) / 2, -bb.zmin))


def exportar_para_impressao(b, t, c, pasta="stl"):
    """Base com o fundo na mesa; tampa com a face de fora na mesa; clipe com a placa na mesa."""
    destino = AQUI / pasta
    destino.mkdir(exist_ok=True)
    for nome, peca in (("base", na_mesa(b)), ("tampa", na_mesa(t, virar=True)), ("clipe_din", na_mesa(c, virar=True))):
        arquivo = destino / f"{nome}.stl"
        cq.exporters.export(peca, str(arquivo), tolerance=0.02, angularTolerance=0.1)
        print(f"gravado stl/{arquivo.name}")


if __name__ == "__main__":
    b, t, c = base(), tampa(), clipe_din()
    print(f"caixa: {EXT_X:.1f} x {EXT_Y:.1f} x {ALT_TOTAL:.1f} mm (sem o clipe e as torres)")
    for p in ("base", "tampa", "clipe"):
        print(f"  {p}: solido valido = {dict(base=b, tampa=t, clipe=c)[p].val().isValid()}")
    problemas = conferir(b, t)
    print("interferencias:", "nenhuma" if not problemas else "\n  " + "\n  ".join(problemas))
    if "--ver" in sys.argv:
        from ocp_vscode import show
        objs = [b, t.translate((0, 0, 25)), c.translate((0, 0, -15)), trilho_din().translate((0, 0, -17 - 15))]
        nomes = ["base", "tampa", "clipe DIN", "trilho DIN"]
        for nome, (obj, cor) in placa_e_componentes().items():
            objs.append(obj); nomes.append(nome)
        show(*objs, names=nomes)
    else:
        exportar_para_impressao(b, t, c)
