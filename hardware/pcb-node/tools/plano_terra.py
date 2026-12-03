#!/usr/bin/env python3
"""Plano de GND em B.Cu, fora do lado de campo das DIs e dos contatos dos reles.

O contorno ja deixa essas regioes de fora (em vez de recortar com areas de regra) e tem as quinas
arredondadas (raio 2 mm). Espessura minima de 1,5 mm: sem filetes, pontas e mordidas que parecem falha
na impressao e soltam na transferencia. Os pads de GND ligam direto no plano (sem raios de alivio termico,
que saiam cortados). Trilhas de GND que ficaram inteiras dentro do plano sao apagadas (o plano ja liga)
e o plano e preenchido de novo, para nao deixar calombos onde a trilha encostava na borda.

Uso (pcbnew do KiCad 7): /usr/bin/python3 plano_terra.py entrada.kicad_pcb saida.kicad_pcb
Coordenadas em mm da folha (as mesmas do rodape do KiCad); a placa vai de (50, 40) a (175, 135).
"""
import sys
import pcbnew
from pcbnew import FromMM as M

b = pcbnew.LoadBoard(sys.argv[1])
antigas = list(b.Zones())          # manter a lista viva: o SWIG do KiCad 7 se perde se os objetos sumirem
for zz in antigas:
    b.Remove(zz)

z = pcbnew.ZONE(b)
z.SetLayer(pcbnew.B_Cu)
z.SetNet(b.FindNet("GND"))
z.SetZoneName("GND")
z.SetLocalClearance(M(1.0))            # isolacao larga: bom para transferencia termica
z.SetMinThickness(M(1.5))
z.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
z.SetThermalReliefGap(M(0.6))
z.SetThermalReliefSpokeWidth(M(0.8))
z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
# Placa de (50, 40) a (175, 135); o plano fica 1 mm para dentro da borda. Fica de fora: x >= 134,2 ate y = 82,5 (campo das DIs) e
# x >= 139 abaixo disso (contatos dos reles).
o = z.Outline(); o.NewOutline()
for x, y in ((51, 41), (134.2, 41), (134.2, 82.5), (139, 82.5), (139, 134), (51, 134)):
    o.Append(M(x), M(y))
z.SetCornerSmoothingType(pcbnew.ZONE_SETTINGS.SMOOTHING_FILLET)
z.SetCornerRadius(M(2.0))
b.Add(z)

for f in b.GetFootprints():
    for p in f.Pads():
        if p.GetNetname() == "GND":
            p.SetZoneConnection(pcbnew.ZONE_CONNECTION_INHERITED)
pcbnew.ZONE_FILLER(b).Fill(b.Zones())

# trilhas de GND inteiras dentro do plano: redundantes
cheio = z.GetFilledPolysList(pcbnew.B_Cu)
redundantes = []
for t in b.GetTracks():
    if t.GetClass() == "PCB_TRACK" and t.GetLayer() == pcbnew.B_Cu and t.GetNetname() == "GND":
        s_, e_ = t.GetStart(), t.GetEnd()
        if all(cheio.Contains(pcbnew.VECTOR2I(int(s_.x + (e_.x - s_.x) * k / 10), int(s_.y + (e_.y - s_.y) * k / 10)))
               for k in range(11)):
            redundantes.append(t)
def desligados():
    pcbnew.ZONE_FILLER(b).Fill(b.Zones()); b.BuildConnectivity()
    return b.GetConnectivity().GetUnconnectedCount(False)


base = desligados()
apagadas = 0
for t in redundantes:              # apaga uma a uma e devolve se o GND se partir
    b.Remove(t)
    if desligados() > base:
        b.Add(t)
    else:
        apagadas += 1
desligados()
print("trilhas de GND apagadas (dentro do plano):", apagadas, "de", len(redundantes))
b.Save(sys.argv[2])
print("plano de GND preenchido:", z.GetFilledPolysList(pcbnew.B_Cu).OutlineCount(), "partes")
