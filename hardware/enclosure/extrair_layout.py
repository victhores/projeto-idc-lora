#!/usr/bin/env python3
"""Le a placa-base do KiCad e grava layout_placa.json com o que a caixa precisa saber.

Nao precisa do KiCad instalado: le o arquivo .kicad_pcb direto (formato texto do KiCad 7 a 10).
    python3 extrair_layout.py                          # le ../pcb-node/no-idc.kicad_pcb
    python3 extrair_layout.py caminho/da/placa.kicad_pcb
Rodar de novo sempre que o layout da placa mudar; depois rodar encapsulamento.py.

Coordenadas do JSON: mm, origem no CENTRO da placa, X para a direita (lado do USB = X negativo)
e Y para CIMA na vista de cima (o KiCad usa Y para baixo; aqui ja vem invertido).
"""
import json
import math
import re
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
ARQ = Path(sys.argv[1]) if len(sys.argv) > 1 else AQUI.parent / "pcb-node" / "no-idc.kicad_pcb"


# --- leitor de expressoes S do KiCad -------------------------------------------------------
def ler_sexp(txt):
    pilha = [[]]
    for m in re.finditer(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()]+', txt):
        t = m.group()
        if t == "(":
            pilha.append([])
        elif t == ")":
            no = pilha.pop()
            pilha[-1].append(no)
        else:
            pilha[-1].append(t[1:-1] if t[0] == '"' else t)
    return pilha[0][0]


def filhos(no, chave):
    return [c for c in no if isinstance(c, list) and c and c[0] == chave]


def filho(no, chave):
    r = filhos(no, chave)
    return r[0] if r else None


placa = ler_sexp(ARQ.read_text(encoding="utf-8"))

# --- contorno da placa (Edge.Cuts) ----------------------------------------------------------
pts = []
for tipo in ("gr_line", "gr_rect", "gr_arc"):
    for g in filhos(placa, tipo):
        if filho(g, "layer")[1] == "Edge.Cuts":
            pts += [(float(p[1]), float(p[2])) for p in g if isinstance(p, list) and p[0] in ("start", "end", "mid")]
X0, Y0 = min(x for x, _ in pts), min(y for _, y in pts)
W, H = max(x for x, _ in pts) - X0, max(y for _, y in pts) - Y0


def xy(x, y):
    """KiCad (mm) -> coordenadas da caixa (centro da placa, Y para cima)."""
    return round(x - X0 - W / 2, 2), round(-(y - Y0 - H / 2), 2)


# --- footprints -----------------------------------------------------------------------------
def referencia(fp):
    for p in filhos(fp, "property"):
        if p[1] == "Reference":
            return p[2]
    for t in filhos(fp, "fp_text"):
        if t[1] == "reference":
            return t[2]


def valor(fp):
    for p in filhos(fp, "property"):
        if p[1] == "Value":
            return p[2]
    for t in filhos(fp, "fp_text"):
        if t[1] == "value":
            return t[2]


def transformador(fp):
    at = filho(fp, "at")
    fx, fy = float(at[1]), float(at[2])
    a = math.radians(float(at[3]) if len(at) > 3 else 0.0)
    c, s = math.cos(a), math.sin(a)
    # KiCad: angulo positivo = anti-horario na tela, com Y para baixo
    return lambda px, py: xy(fx + px * c + py * s, fy - px * s + py * c)


def contorno(fp, camada, tr):
    """Caixa (xmin, xmax, ymin, ymax) dos desenhos de uma camada do footprint, ja na caixa."""
    p = []
    for g in fp:
        if not (isinstance(g, list) and g and g[0] in ("fp_line", "fp_rect", "fp_arc", "fp_circle", "fp_poly")):
            continue
        if (filho(g, "layer") or [0, ""])[1] != camada:
            continue
        if g[0] == "fp_circle":
            cx, cy = map(float, filho(g, "center")[1:3])
            ex, ey = map(float, filho(g, "end")[1:3])
            r = math.hypot(ex - cx, ey - cy)
            p += [tr(cx + dx, cy + dy) for dx, dy in ((r, 0), (-r, 0), (0, r), (0, -r))]
        elif g[0] == "fp_poly":
            p += [tr(float(v[1]), float(v[2])) for v in filho(g, "pts") if isinstance(v, list) and v[0] == "xy"]
        else:
            p += [tr(float(v[1]), float(v[2])) for v in g if isinstance(v, list) and v[0] in ("start", "end", "mid")]
    if not p:
        return None
    xs, ys = [q[0] for q in p], [q[1] for q in p]
    return [round(min(xs), 2), round(max(xs), 2), round(min(ys), 2), round(max(ys), 2)]


componentes = {}
for fp in filhos(placa, "footprint"):
    tr = transformador(fp)
    ref = referencia(fp)
    pads = {}
    for pd in filhos(fp, "pad"):
        at = filho(pd, "at")
        pads.setdefault(pd[1], tr(float(at[1]), float(at[2])))
    componentes[ref] = {"footprint": fp[1].split(":")[-1], "valor": valor(fp), "pads": pads,
                        "fab": contorno(fp, "F.Fab", tr), "courtyard": contorno(fp, "F.CrtYd", tr)}


def lado(x0, x1, y0, y1):
    d = {"x-": x0 + W / 2, "x+": W / 2 - x1, "y-": y0 + H / 2, "y+": H / 2 - y1}
    return min(d, key=d.get)


dados = {"origem": ARQ.name, "placa": {"comprimento": round(W, 2), "largura": round(H, 2)}}
dados["furos"] = [list(componentes[f"H{i}"]["pads"].values())[0] if componentes[f"H{i}"]["pads"]
                  else None for i in range(1, 5)]
for i, f in enumerate(dados["furos"]):          # furo sem pad: usa a posicao do footprint
    if f is None:
        raise SystemExit(f"H{i + 1} sem pad")

# Heltec (U2): pads 1-18 = barra J2 (pad 1 = GND na ponta do USB), 19-36 = barra J3
u2 = componentes["U2"]["pads"]
dados["heltec"] = {"pino1_j2": u2["1"], "pino18_j2": u2["18"], "pino1_j3": u2["19"],
                   "contorno": componentes["U2"]["fab"]}

dados["bornes"] = []
for ref in ("J1", "J2", "J4", "J5", "J6", "J7", "J8"):
    c = componentes[ref]
    dados["bornes"].append({"ref": ref, "nome": c["valor"], "caixa": c["courtyard"], "parede": lado(*c["courtyard"]),
                            "pinos": list(c["pads"].values())})

dados["leds"] = []
cores = {"D4": "green"} | {f"D2{i}": "yellow" for i in range(1, 5)} | {"D43": "red", "D44": "red"}
for ref, cor in cores.items():
    v = list(componentes[ref]["pads"].values())
    dados["leds"].append({"ref": ref, "cor": cor, "centro": [round((v[0][0] + v[1][0]) / 2, 2),
                                                             round((v[0][1] + v[1][1]) / 2, 2)]})

j13 = componentes["J13"]["pads"]                # soquete do ADS1115 (modulo deitado para Y-)
dados["ads1115"] = {"pino1": j13["1"], "pino10": j13["10"]}

dados["componentes"] = {r: {k: c[k] for k in ("footprint", "valor", "fab", "courtyard")} | {"pads": list(c["pads"].values())}
                        for r, c in sorted(componentes.items())}

(AQUI / "layout_placa.json").write_text(json.dumps(dados, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
print(f"gravado layout_placa.json a partir de {ARQ.name}: placa {W:.1f} x {H:.1f} mm, {len(componentes)} componentes")
