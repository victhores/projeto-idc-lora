"""Caixa impressa em 3D do no LoRa, para trilho DIN (desafio "encapsulamento impresso").

PROTOTIPO com medidas genericas de catalogo: o layout da placa ainda nao existe no KiCad.
Trocar as medidas e posicoes das secoes 1, 4 e 6 pelas reais e gerar de novo. Ver README.md.

Rodar com o visualizador aberto (extensao OCP CAD Viewer do VS Code):
    python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt   # uma vez
    .venv/bin/python encapsulamento.py

Mostra a placa com os componentes dentro da caixa, a tampa e o clipe afastados (vista
explodida) e o trilho DIN. Com EXPORTAR = True, grava os STL em stl/ ja na posicao de impressao.
Eixos: X = comprimento da placa, Y = largura, Z = altura. Medidas em mm.
"""

import cadquery as cq
from ocp_vscode import show

# ---------------------------------------------------------------------------
# 1. Medidas (genericas: trocar pelas reais quando o layout da placa existir)
# ---------------------------------------------------------------------------
PCB_C, PCB_L, PCB_E = 100.0, 70.0, 1.6   # placa-base: comprimento, largura, espessura
FURO_BORDA = 4.0                          # centro do furo de fixacao ate a borda
ALT_SOB = 5.0                             # espaco embaixo da placa (pontas soldadas)
ALT_SOBRE = 20.0                          # componente mais alto acima da placa

PAREDE, FUNDO, TAMPA_E = 2.0, 2.5, 2.0    # espessuras da caixa
FOLGA = 1.0                               # entre placa e parede
ESP_PILAR = 8.0                           # espaco nas pontas para os pilares da tampa
RAIO = 3.0                                # arredondamento das quinas

EXPLODIR = 25.0                           # afastamento da tampa e do clipe na vista (0 = montado)
EXPORTAR = False                          # True grava base.stl, tampa.stl e clipe_din.stl

# ---------------------------------------------------------------------------
# 2. Medidas derivadas
# ---------------------------------------------------------------------------
IN_X = PCB_C + 2 * ESP_PILAR              # vao interno
IN_Y = PCB_L + 2 * FOLGA
IN_Z = ALT_SOB + PCB_E + ALT_SOBRE
EXT_X, EXT_Y = IN_X + 2 * PAREDE, IN_Y + 2 * PAREDE
ALT_BASE = FUNDO + IN_Z
Z_PCB = FUNDO + ALT_SOB                   # face de baixo da placa
TOPO_PCB = Z_PCB + PCB_E                  # face de cima da placa

FUROS_PCB = [(sx * (PCB_C / 2 - FURO_BORDA), sy * (PCB_L / 2 - FURO_BORDA))
             for sx in (-1, 1) for sy in (-1, 1)]
PILARES = [(sx * (IN_X / 2 - 3.3), sy * (IN_Y / 2 - 3.3)) for sx in (-1, 1) for sy in (-1, 1)]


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


def perfil_xz(pontos, y0, y1):
    """Desenha um perfil no plano XZ (pontos (x, z)) e o estende de y0 a y1."""
    solido = cq.Workplane("XY").polyline(pontos).close().extrude(y1 - y0)
    return solido.rotate((0, 0, 0), (1, 0, 0), 90).translate((0, y1, 0))


# ---------------------------------------------------------------------------
# 4. Placa-base e componentes (blocos simples, so para ver se cabem)
# ---------------------------------------------------------------------------
def placa_e_componentes():
    z = TOPO_PCB
    pecas = {
        "placa": (caixa((-PCB_C / 2, PCB_C / 2), (-PCB_L / 2, PCB_L / 2), (Z_PCB, TOPO_PCB)), "darkgreen"),
        # Heltec V3 em barras femeas (8,5 mm); USB-C para a parede de X negativo
        "barras femeas": (caixa((-47, -0), (-13, 13), (z, z + 8.5)), "black"),
        "heltec": (caixa((-48, 2.2), (-12.75, 12.75), (z + 8.5, z + 10.1)), "royalblue"),
        "oled": (caixa((-42, -18), (-7, 7), (z + 10.1, z + 11.6)), "gray"),
        "usb-c": (caixa((-49.5, -42), (-4.5, 4.5), (z + 10.1, z + 13.3)), "silver"),
        # dois reles SRD-05VDC e o modulo ADS1115
        "rele 1": (caixa((12, 31), (8, 23.5), (z, z + 15.5)), "deepskyblue"),
        "rele 2": (caixa((33, 47), (8, 23.5), (z, z + 15.5)), "deepskyblue"),
        "ads1115": (caixa((12, 40), (-22, -5), (z, z + 10)), "midnightblue"),
    }
    # bornes 5,08 mm: 8 vias na borda de Y negativo (24 V, DI1..4, COM), 9 na de Y positivo (AI, DO)
    for nome, vias, y in (("bornes entradas", 8, -PCB_L / 2), ("bornes saidas", 9, PCB_L / 2)):
        comp = vias * 5.08
        y0, y1 = (y, y + 7.5) if y < 0 else (y - 7.5, y)
        pecas[nome] = (caixa((-comp / 2, comp / 2), (y0, y1), (z, z + 10)), "seagreen")
    # LEDs de 3 mm: um por entrada e por saida
    for i in range(4):
        pecas[f"led di{i + 1}"] = (cilindro(-20 + i * 6, -24, z, 3, 5), "yellow")
    for i in range(2):
        pecas[f"led do{i + 1}"] = (cilindro(22 + i * 21, 3, z, 3, 5), "red")
    return pecas


# ---------------------------------------------------------------------------
# 5. Base da caixa
# ---------------------------------------------------------------------------
def base():
    corpo = cq.Workplane("XY").box(EXT_X, EXT_Y, ALT_BASE, centered=(True, True, False))
    corpo = corpo.edges("|Z").fillet(RAIO)
    vao = cq.Workplane("XY").box(IN_X, IN_Y, IN_Z + 1, centered=(True, True, False))
    corpo = corpo.cut(vao.edges("|Z").fillet(1.5).translate((0, 0, FUNDO)))

    for x, y in FUROS_PCB:                     # postes da placa (parafuso M3)
        corpo = corpo.union(cilindro(x, y, FUNDO, 6, ALT_SOB)).cut(cilindro(x, y, FUNDO, 2.5, ALT_SOB + 0.1))
    for x, y in PILARES:                       # pilares dos parafusos da tampa
        corpo = corpo.union(cilindro(x, y, FUNDO, 7, IN_Z)).cut(cilindro(x, y, ALT_BASE - 10, 2.5, 10.1))

    # aberturas dos fios nas paredes longas, na altura dos bornes: duas janelas de 22 mm em
    # vez de uma de 50 mm, para a impressora conseguir fazer a "ponte" de cima sem suporte
    for sy in (-1, 1):
        y = sy * (IN_Y / 2 + PAREDE / 2)
        for x0, x1 in ((-24, -2), (2, 24)):
            corpo = corpo.cut(caixa((x0, x1), (y - 2, y + 2), (TOPO_PCB, TOPO_PCB + 10)))
    # USB do Heltec (parede X negativo) e antena SMA (parede X positivo)
    x = -(IN_X / 2 + PAREDE / 2)
    corpo = corpo.cut(caixa((x - 2, x + 2), (-6.5, 6.5), (TOPO_PCB + 7.5, TOPO_PCB + 15.5)))
    antena = cq.Workplane("YZ").circle(3.25).extrude(PAREDE + 2)
    corpo = corpo.cut(antena.translate((IN_X / 2 - 1, 0, TOPO_PCB + 12)))
    # furos do clipe DIN
    for x in (-24, 22):
        corpo = corpo.cut(cilindro(x, 0, -0.1, 3.4, FUNDO + 0.2))
    return corpo


# ---------------------------------------------------------------------------
# 6. Tampa
# ---------------------------------------------------------------------------
def tampa():
    placa = cq.Workplane("XY").box(EXT_X, EXT_Y, TAMPA_E, centered=(True, True, False))
    placa = placa.edges("|Z").fillet(RAIO)
    placa = placa.faces(">Z").workplane().pushPoints(PILARES).cskHole(3.4, 6.5, 90)
    z = (-1, TAMPA_E + 1)
    placa = placa.cut(caixa((-43, -17), (-8, 8), z))              # janela do OLED
    placa = placa.cut(caixa((-22, 0), (-25.5, -22.5), z))          # LEDs das entradas
    placa = placa.cut(caixa((20, 45), (1.5, 4.5), z))              # LEDs das saidas
    for sy in (-1, 1):                                             # chave de fenda dos bornes
        y = sy * (PCB_L / 2 - 3.5)
        placa = placa.cut(caixa((-23, 23), (y - 2, y + 2), z))
    for i in range(5):                                             # ventilacao sobre os reles
        x = 14 + i * 7
        placa = placa.cut(caixa((x - 1.2, x + 1.2), (-20, -6), z))
    return placa


# ---------------------------------------------------------------------------
# 7. Clipe de trilho DIN (parafusado embaixo da base)
# ---------------------------------------------------------------------------
def clipe_din():
    """Gancho fixo do lado X positivo; haste flexivel com trava do lado X negativo.

    Encaixa-se o gancho fixo numa aba do trilho e empurra-se o outro lado: a haste cede
    e a trava prende. Para soltar, puxa-se a haste com uma chave de fenda.
    """
    borda = 17.5                       # meia largura do trilho de 35 mm
    placa_z = (-2.0, 0.0)
    labio = (-4.9, -3.4)               # o labio fica 1,4 mm abaixo da placa: aba de 1 mm + folga
    y = (-14.0, 14.0)

    clipe = caixa((-28, 26), y, placa_z)
    clipe = clipe.union(caixa((borda + 0.3, 26), y, (labio[0], placa_z[0])))   # gancho fixo
    clipe = clipe.union(caixa((borda - 1.5, 26), y, labio))

    # Haste flexivel: uma lingueta da altura toda, presa so na ponta de Y positivo e separada
    # da placa por fendas de 0,6 mm. Imprime apoiada na mesa e dobra em X para travar.
    haste_x = (-borda - 2.1, -borda - 0.5)
    fenda = 0.6
    clipe = clipe.cut(caixa((haste_x[0] - fenda, haste_x[1] + fenda), (y[0] - 0.1, 10), (placa_z[0] - 0.1, 0.1)))
    clipe = clipe.union(caixa(haste_x, (-12, 14), (labio[0], placa_z[1])))
    trava = perfil_xz([(haste_x[0], labio[0]), (-borda + 1.5, labio[0] + 1.0),
                       (-borda + 1.5, labio[1]), (haste_x[0], labio[1])], -12, -4)
    clipe = clipe.union(trava)
    for x in (-24, 22):
        clipe = clipe.cut(cilindro(x, 0, labio[0] - 0.1, 3.4, -labio[0] + 0.2))
    return clipe


def trilho_din(comprimento=140):
    """Trilho TS35 x 7,5 (perfil chapeu), com o topo em Z = 0, ao longo do eixo Y."""
    perfil = [(-17.5, 0), (-12.5, 0), (-12.5, -6.5), (12.5, -6.5), (12.5, 0), (17.5, 0),
              (17.5, -1), (13.5, -1), (13.5, -7.5), (-13.5, -7.5), (-13.5, -1), (-17.5, -1)]
    return perfil_xz(perfil, -comprimento / 2, comprimento / 2)


# ---------------------------------------------------------------------------
# 8. Exportacao para a impressora 3D
# ---------------------------------------------------------------------------
def na_mesa(peca, virar=False):
    """Posicao de impressao: vira de cabeca para baixo se pedido e apoia na mesa (Z = 0)."""
    if virar:
        peca = peca.rotate((0, 0, 0), (1, 0, 0), 180)
    return peca.translate((0, 0, -peca.val().BoundingBox().zmin))


def exportar_para_impressao(b, t, c, pasta="stl"):
    """Grava os STL ja na posicao de impressao, sem suporte:
    base com o fundo na mesa; tampa com a face de fora na mesa; clipe com a placa na mesa.
    """
    from pathlib import Path
    destino = Path(__file__).resolve().parent / pasta
    destino.mkdir(exist_ok=True)
    for nome, peca in (("base", na_mesa(b)), ("tampa", na_mesa(t, virar=True)), ("clipe_din", na_mesa(c, virar=True))):
        arquivo = destino / f"{nome}.stl"
        cq.exporters.export(peca, str(arquivo), tolerance=0.02, angularTolerance=0.1)
        print(f"gravado {arquivo.name}")


# ---------------------------------------------------------------------------
# 9. Montagem e visualizacao
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    b, t, c = base(), tampa(), clipe_din()
    objetos, nomes, cores, transp = [], [], [], []

    def adiciona(obj, nome, cor, alfa=1.0):
        objetos.append(obj)
        nomes.append(nome)
        cores.append(cor)
        transp.append(alfa)

    adiciona(b, "base", "orange", 0.5)
    adiciona(t.translate((0, 0, ALT_BASE + EXPLODIR)), "tampa", "orange", 0.8)
    adiciona(c.translate((0, 0, -EXPLODIR)), "clipe DIN", "dimgray")
    adiciona(trilho_din().translate((0, 0, -2 - 2 * EXPLODIR)), "trilho DIN", "lightgray")
    for nome, (obj, cor) in placa_e_componentes().items():
        adiciona(obj, nome, cor)

    show(*objetos, names=nomes, colors=cores, alphas=transp)
    print(f"caixa: {EXT_X:.0f} x {EXT_Y:.0f} x {ALT_BASE + TAMPA_E:.0f} mm (sem o clipe)")

    if EXPORTAR:
        exportar_para_impressao(b, t, c)
