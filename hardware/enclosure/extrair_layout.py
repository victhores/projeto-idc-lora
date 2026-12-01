#!/usr/bin/env python3
"""Le a placa-base do KiCad e grava layout_placa.json com o que a caixa precisa saber.

Uso (precisa do KiCad 7/8 com o modulo pcbnew):
    python3 extrair_layout.py            # le ../pcb-node/no-idc.kicad_pcb
Rodar de novo sempre que o layout da placa mudar; depois rodar encapsulamento.py.

Coordenadas do JSON: mm, origem no CENTRO da placa, X para a direita (lado do USB = X negativo)
e Y para CIMA na vista de cima (o KiCad usa Y para baixo; aqui ja vem invertido).
"""
import json
from pathlib import Path
import pcbnew

AQUI = Path(__file__).resolve().parent
b = pcbnew.LoadBoard(str(AQUI.parent / "pcb-node" / "no-idc.kicad_pcb"))
# contorno pela linha central do Edge.Cuts (a caixa delimitadora do KiCad inclui a espessura da linha)
pts = [(pcbnew.ToMM(v.x), pcbnew.ToMM(v.y)) for d in b.GetDrawings() if d.GetLayer() == pcbnew.Edge_Cuts
       for v in (d.GetStart(), d.GetEnd())]
X0, Y0 = min(x for x, _ in pts), min(y for _, y in pts)
W, H = max(x for x, _ in pts) - X0, max(y for _, y in pts) - Y0
mm = lambda v: round(pcbnew.ToMM(v), 2)


def xy(x, y):
    """KiCad (mm) -> coordenadas da caixa (centro da placa, Y para cima)."""
    return round(x - X0 - W / 2, 2), round(-(y - Y0 - H / 2), 2)


def pads(ref):
    fp = b.FindFootprintByReference(ref)
    return {p.GetNumber(): xy(pcbnew.ToMM(p.GetPosition().x), pcbnew.ToMM(p.GetPosition().y)) for p in fp.Pads()}


def caixa_fp(ref):
    fp = b.FindFootprintByReference(ref)
    bb = fp.GetCourtyard(pcbnew.F_CrtYd).BBox()
    (x0, y0), (x1, y1) = xy(pcbnew.ToMM(bb.GetX()), pcbnew.ToMM(bb.GetY())), xy(pcbnew.ToMM(bb.GetRight()), pcbnew.ToMM(bb.GetBottom()))
    return [min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)]


def lado(x0, x1, y0, y1):
    d = {"x-": x0 + W / 2, "x+": W / 2 - x1, "y-": y0 + H / 2, "y+": H / 2 - y1}
    return min(d, key=d.get)


dados = {"placa": {"comprimento": round(W, 2), "largura": round(H, 2)}}
dados["furos"] = [list(pads(f"H{i}").values())[0] for i in range(1, 5)]

j2, j3 = pads("J10"), pads("J11")           # barras J2 e J3 do Heltec
xs = [p[0] for p in list(j2.values()) + list(j3.values())]
cx = (min(xs) + max(xs)) / 2
cy = (j2["1"][1] + j3["1"][1]) / 2
usb_neg = j2["1"][0] < j2["18"][0]          # pino 1 (GND) fica do lado do USB
dados["heltec"] = {"centro": [round(cx, 2), round(cy, 2)], "usb_em": "x-" if usb_neg else "x+",
                   "comprimento": 50.2, "largura": 25.5}

dados["bornes"] = []
for ref in ("J1", "J2", "J4", "J5", "J6", "J7", "J8"):
    c = caixa_fp(ref)
    fp = b.FindFootprintByReference(ref)
    dados["bornes"].append({"ref": ref, "nome": fp.GetValue(), "caixa": c, "parede": lado(*c),
                            "pinos": list(pads(ref).values())})

dados["reles"] = []
for ref in ("K1", "K2"):
    p = pads(ref)                            # corpo do SRD fica centrado nos 5 pinos
    xs = [v[0] for v in p.values()]; ys = [v[1] for v in p.values()]
    dados["reles"].append({"ref": ref, "centro": [round((min(xs) + max(xs)) / 2, 2), round((min(ys) + max(ys)) / 2, 2)]})

p = pads("J13")                             # soquete do ADS1115: modulo fica para baixo (Y-)
xs = [v[0] for v in p.values()]
dados["ads1115"] = {"pinos_y": p["1"][1], "x": [min(xs), max(xs)]}

cores = {"D4": "green"} | {f"D2{i}": "yellow" for i in range(1, 5)} | {"D43": "red", "D44": "red"}
dados["leds"] = []
for ref, cor in cores.items():
    v = list(pads(ref).values())
    dados["leds"].append({"ref": ref, "cor": cor, "centro": [round((v[0][0] + v[1][0]) / 2, 2), round((v[0][1] + v[1][1]) / 2, 2)]})

c1 = list(pads("C1").values())
dados["c1"] = [round((c1[0][0] + c1[1][0]) / 2, 2), round((c1[0][1] + c1[1][1]) / 2, 2)]

(AQUI / "layout_placa.json").write_text(json.dumps(dados, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
print("gravado layout_placa.json")
