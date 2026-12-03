#!/usr/bin/env python3
"""Padroniza os furos dos componentes em 3 brocas (0,8 / 1,0 / 1,3 mm) para a placa caseira.

Uso: python3 padronizar_furos.py entrada.kicad_pcb saida.kicad_pcb
0,9 -> 0,8 (LEDs), 1,1 e 1,2 -> 1,0 (1N5819, zeners, P6KE), 1,6 -> 1,3 (1N5822).
U1 (regulador SIP-3) usa 0,8: os pinos tem ~0,5 mm e o pad de 1,5 mm ficava com anel de so 0,25 mm.
Furos de fixacao (3,2 mm, M3) ficam como estao.
"""
import sys
import pcbnew
from pcbnew import FromMM, ToMM, VECTOR2I

MAPA = {0.9: 0.8, 1.1: 1.0, 1.2: 1.0, 1.6: 1.3}
POR_REF = {"U1": 0.8}
b = pcbnew.LoadBoard(sys.argv[1])
mudou = {}
for fp in b.GetFootprints():
    for p in fp.Pads():
        d = round(ToMM(p.GetDrillSize().x), 2)
        if d == 0 or d >= 3:
            continue
        nova = POR_REF.get(fp.GetReference(), MAPA.get(d, d))
        if abs(nova - d) > 1e-6:
            p.SetDrillSize(VECTOR2I(FromMM(nova), FromMM(nova)))
            mudou.setdefault(f"{d} -> {nova}", set()).add(fp.GetReference())
for k, v in mudou.items():
    print(k, sorted(v))
pcbnew.SaveBoard(sys.argv[2], b)
