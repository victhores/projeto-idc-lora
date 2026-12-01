"""Gera previa.png: imagem da caixa (fechada, aberta com a placa e as duas paredes de bornes).

Nao precisa do VS Code: usa so CadQuery + matplotlib.  python3 previa.py
"""
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import to_rgba
from mpl_toolkits.mplot3d.art3d import Poly3DCollection

sys.path.insert(0, str(Path(__file__).resolve().parent))
import encapsulamento as e  # noqa: E402

LUZ = np.array((0.3, -0.6, 0.8)) / np.linalg.norm((0.3, -0.6, 0.8))


def subdividir(t, lim=3.0):
    """Quebra triangulos grandes: o matplotlib ordena por triangulo, e triangulos grandes se sobrepoem errado."""
    saida = []
    while len(t):
        lados = [np.linalg.norm(t[:, i] - t[:, (i + 1) % 3], axis=1) for i in range(3)]
        grande = np.maximum.reduce(lados) > lim
        saida.append(t[~grande])
        t = t[grande]
        if len(t):
            a, b, c = t[:, 0], t[:, 1], t[:, 2]
            ab, bc, ca = (a + b) / 2, (b + c) / 2, (c + a) / 2
            t = np.concatenate([np.stack(v, 1) for v in ((a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca))])
    return np.concatenate(saida)


def triangulos(obj, dz=0.0):
    v, f = obj.val().tessellate(0.2, 0.2)
    v = np.array([(p.x, p.y, p.z + dz) for p in v])
    return subdividir(v[np.array(f)])


def cena(itens):
    tris, cores = [], []
    for obj, cor, dz in itens:
        t = triangulos(obj, dz)
        n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
        n /= np.linalg.norm(n, axis=1)[:, None] + 1e-9
        k = 0.45 + 0.55 * np.abs(n @ LUZ)
        tris.append(t)
        cores.append(np.clip(np.array(to_rgba(cor))[None, :3] * k[:, None], 0, 1))
    return np.concatenate(tris), np.concatenate(cores)


def main(saida="previa.png"):
    b, t, c = e.base(), e.tampa(), e.clipe_din()
    comp = [(o, cor, 0) for o, cor in e.placa_e_componentes().values()]
    h = e.ALT_BASE
    caixa, tampa = (b, "#f0a040", 0), (t, "#f5b860", h)
    vistas = [
        ("Fechada: janelas da tampa (OLED, LEDs, bornes, relés)", [caixa, tampa, (c, "dimgray", 0)], (32, -120)),
        ("Base com a placa, sem tampa", [caixa] + comp, (50, -105)),
        ("Esquerda: USB-C, 24 V entrada e saída", [caixa, tampa] + comp, (14, -150)),
        ("Direita: DI1–DI4 e DO1–DO2", [caixa, tampa] + comp, (14, -30)),
    ]
    fig = plt.figure(figsize=(16, 11), dpi=120)
    for i, (titulo, itens, (el, az)) in enumerate(vistas):
        ax = fig.add_axes([(i % 2) * 0.5, 0.47 - (i // 2) * 0.46, 0.5, 0.46], projection="3d")
        tris, cores = cena(itens)
        ax.add_collection3d(Poly3DCollection(tris, facecolors=cores, edgecolors="none"))
        ax.set_xlim(-73, 73); ax.set_ylim(-73, 73); ax.set_zlim(-20, 50)
        ax.set_box_aspect((146, 146, 70), zoom=1.2)
        ax.view_init(el, az)
        ax.set_axis_off()
        ax.set_title(titulo, fontsize=14, y=0.92)
    fig.text(0.5, 0.97, f"Caixa do nó rev A: {e.EXT_X:.0f} × {e.EXT_Y:.0f} × {e.ALT_BASE + e.TAMPA_E:.0f} mm, "
             f"placa {e.PCB_C:.0f} × {e.PCB_L:.0f} mm", ha="center", fontsize=18)
    destino = Path(__file__).resolve().parent / saida
    fig.savefig(destino)
    print(f"gravado {destino.name}")


if __name__ == "__main__":
    main(*sys.argv[1:])
