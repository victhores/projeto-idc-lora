"""Caixa impressa em 3D do no LoRa, para trilho DIN (desafio "encapsulamento impresso").

Medidas e posicoes da placa-base rev A (125 x 95 mm) vem de layout_placa.json, gerado a partir
do KiCad por extrair_layout.py. Se o layout mudar: rodar extrair_layout.py e depois este script.

Rodar com o visualizador aberto (extensao OCP CAD Viewer do VS Code):
    python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt   # uma vez
    .venv/bin/python encapsulamento.py

Mostra a placa com os componentes dentro da caixa, a tampa e o clipe afastados (vista
explodida) e o trilho DIN. Com EXPORTAR = True, grava os STL em stl/ ja na posicao de impressao.
Eixos: X = comprimento da placa, Y = largura, Z = altura. Medidas em mm.
"""

import json
from pathlib import Path

import cadquery as cq

try:                                       # visualizador do VS Code (opcional)
    from ocp_vscode import show
except ImportError:
    show = None

LAYOUT = json.loads((Path(__file__).resolve().parent / "layout_placa.json").read_text(encoding="utf-8"))

# ---------------------------------------------------------------------------
# 1. Medidas (placa-base rev A, lidas de layout_placa.json)
# ---------------------------------------------------------------------------
PCB_C = LAYOUT["placa"]["comprimento"]    # 125 mm
PCB_L = LAYOUT["placa"]["largura"]        # 95 mm
PCB_E = 1.6                               # espessura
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

FUROS_PCB = [tuple(f) for f in LAYOUT["furos"]]   # H1..H4 (nao simetricos: H4 fica no meio da borda de cima)
H = LAYOUT["heltec"]
HX, HY = H["centro"]                      # centro do Heltec; USB-C na parede de X negativo
H_X0, H_X1 = HX - H["comprimento"] / 2, HX + H["comprimento"] / 2
OLED_X = (H_X0 + 6, H_X0 + 30)            # janela do OLED a partir da ponta do USB (conferir na placa)
ANTENA_X = H_X1 + 2                       # SMA de painel na parede de cima (Y+), perto do IPEX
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
# 4. Placa-base e componentes (posicoes reais do KiCad; blocos simples, so para ver se cabem)
# ---------------------------------------------------------------------------
BORNE_ALT = 10.0                          # altura do borne KF301 acima da placa


def placa_e_componentes():
    z = TOPO_PCB
    placa = caixa((-PCB_C / 2, PCB_C / 2), (-PCB_L / 2, PCB_L / 2), (Z_PCB, TOPO_PCB))
    for x, y in FUROS_PCB:
        placa = placa.cut(cilindro(x, y, Z_PCB - 0.1, 3.2, PCB_E + 0.2))
    pecas = {
        "placa": (placa, "darkgreen"),
        # Heltec V3 em barras femeas (8,5 mm), USB-C para a parede de X negativo
        "barras femeas": (caixa((H_X0 + 3.5, H_X1 - 3.5), (HY - 12.7, HY + 12.7), (z, z + 8.5)), "black"),
        "heltec": (caixa((H_X0, H_X1), (HY - 12.75, HY + 12.75), (z + 8.5, z + 10.1)), "royalblue"),
        "oled": (caixa(OLED_X, (HY - 7, HY + 7), (z + 10.1, z + 11.6)), "gray"),
        "usb-c": (caixa((H_X0 - 1.5, H_X0 + 6), (HY - 4.5, HY + 4.5), (z + 10.1, z + 13.3)), "silver"),
        "ipex": (cilindro(H_X1 - 3, HY, z + 10.1, 3, 1.5), "gold"),
        "c1 100uF": (cilindro(*LAYOUT["c1"], z, 8, 13), "black"),
    }
    for r in LAYOUT["reles"]:                # SRD-05VDC: 19 x 15,5 x 15,5 mm
        x, y = r["centro"]
        pecas[r["ref"]] = (caixa((x - 9.5, x + 9.5), (y - 7.75, y + 7.75), (z, z + 15.5)), "deepskyblue")
    a = LAYOUT["ads1115"]                    # modulo 28 x 17 mm em soquete, corpo para Y negativo
    ax = (a["x"][0] + a["x"][1]) / 2
    pecas["ads1115"] = (caixa((ax - 14, ax + 14), (a["pinos_y"] - 15.5, a["pinos_y"] + 1.5), (z + 8.5, z + 10.1)), "midnightblue")
    for t in LAYOUT["bornes"]:
        x0, x1, y0, y1 = t["caixa"]
        pecas[t["ref"]] = (caixa((x0, x1), (y0, y1), (z, z + BORNE_ALT)), "seagreen")
    for led in LAYOUT["leds"]:
        pecas[led["ref"]] = (cilindro(*led["centro"], z, 3, 5), led["cor"])
    return pecas


def abertura_borne(t, folga=1.5):
    """Janela na parede em frente a entrada dos fios de um borne (vai do topo da placa ate +10 mm)."""
    x0, x1, y0, y1 = t["caixa"]
    zz = (TOPO_PCB, TOPO_PCB + BORNE_ALT)
    if t["parede"] in ("x-", "x+"):
        x = -(IN_X / 2 + PAREDE / 2) if t["parede"] == "x-" else IN_X / 2 + PAREDE / 2
        return caixa((x - 2, x + 2), (y0 + folga, y1 - folga), zz)
    y = -(IN_Y / 2 + PAREDE / 2) if t["parede"] == "y-" else IN_Y / 2 + PAREDE / 2
    return caixa((x0 + folga, x1 - folga), (y - 2, y + 2), zz)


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

    # uma janela por borne, em frente a entrada dos fios (no maximo 14 mm de vao, para a
    # impressora fazer a "ponte" de cima sem suporte)
    for t in LAYOUT["bornes"]:
        corpo = corpo.cut(abertura_borne(t))
    # USB do Heltec (parede X negativo), na altura do conector
    x = -(IN_X / 2 + PAREDE / 2)
    corpo = corpo.cut(caixa((x - 2, x + 2), (HY - 6.5, HY + 6.5), (TOPO_PCB + 7.5, TOPO_PCB + 15.5)))
    # antena: SMA de painel na parede de cima (Y+), logo depois da ponta do Heltec onde fica o IPEX
    y = IN_Y / 2 - 1
    antena = cq.Workplane("XZ").circle(3.25).extrude(-(PAREDE + 2))
    corpo = corpo.cut(antena.translate((ANTENA_X, y, TOPO_PCB + 14)))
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
    placa = placa.cut(caixa((OLED_X[0] - 1, OLED_X[1] + 1), (HY - 8, HY + 8), z))   # janela do OLED
    for led in LAYOUT["leds"]:                                     # um furo de 3,5 mm por LED
        placa = placa.cut(cilindro(*led["centro"], z[0], 3.5, z[1] - z[0]))
    for t in LAYOUT["bornes"]:                                     # chave de fenda dos parafusos
        xs = [p[0] for p in t["pinos"]]; ys = [p[1] for p in t["pinos"]]
        if t["parede"] in ("x-", "x+"):
            placa = placa.cut(caixa((xs[0] - 2, xs[0] + 2), (min(ys) - 2, max(ys) + 2), z))
        else:
            placa = placa.cut(caixa((min(xs) - 2, max(xs) + 2), (ys[0] - 2, ys[0] + 2), z))
    for r in LAYOUT["reles"]:                                      # ventilacao sobre os reles
        x, y = r["centro"]
        for i in range(5):
            xv = x - 7 + i * 3.5
            placa = placa.cut(caixa((xv - 1.0, xv + 1.0), (y - 6, y + 6), z))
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

    if show is not None:
        show(*objetos, names=nomes, colors=cores, alphas=transp)
    print(f"caixa: {EXT_X:.0f} x {EXT_Y:.0f} x {ALT_BASE + TAMPA_E:.0f} mm (sem o clipe)")

    if EXPORTAR:
        exportar_para_impressao(b, t, c)
