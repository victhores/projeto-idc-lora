#!/usr/bin/env python3
"""Gera ../no-idc.kicad_pcb com os componentes POSICIONADOS (sem trilhas) a partir do esquematico.

Uso (precisa do KiCad 7 ou 8 com o modulo Python pcbnew):
    kicad-cli sch export netlist --format kicadsexpr -o ../no-idc.net ../no-idc.kicad_sch
    python3 gerar_pcb.py
As posicoes ficam em posicionamento.py. ATENCAO: depois que as trilhas forem desenhadas no KiCad,
o .kicad_pcb passa a ser a fonte; rodar este script de novo apaga o roteamento.
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from sexpr import parse
import pcbnew
from pcbnew import VECTOR2I, FromMM as MM

W, H = 125, 95                # placa em mm (cabe numa placa cobreada de 10 x 15 cm)
OX,OY = 50,40
FPDIR=os.environ.get('KICAD7_FOOTPRINT_DIR', os.environ.get('KICAD8_FOOTPRINT_DIR', '/usr/share/kicad/footprints'))
# Fora da placa na rev A (on_board no no esquematico): fase 2 e pull-ups R21-R24
DNP={'R21','R22','R23','R24','C30','C31','J9','J14','J15','JP10','R50','R51','R52','R53','R54','U20','U21'}

tree=parse(open(os.path.join(HERE,'..','no-idc.net'),encoding='utf-8').read())
def kids(n,tag): return [c for c in n if isinstance(c,list) and c and str(c[0])==tag]
def val(n,tag):
    k=kids(n,tag); return k[0][1] if k else None
root=tree
comps={}; nets={}
for c in kids(kids(root,'components')[0],'comp'):
    ref=val(c,'ref'); 
    if ref in DNP: continue
    comps[ref]=dict(value=val(c,'value'),fp=val(c,'footprint'),ts=val(c,'tstamps'))
for n in kids(kids(root,'nets')[0],'net'):
    name=val(n,'name')
    for nd in kids(n,'node'):
        nets[(val(nd,'ref'),val(nd,'pin'))]=name

from posicionamento import P   # ref -> (x, y, rotacao)
b=pcbnew.BOARD()
ds=b.GetDesignSettings()
netinfo={}
def net(name):
    if name not in netinfo:
        ni=pcbnew.NETINFO_ITEM(b,name); b.Add(ni); netinfo[name]=ni
    return netinfo[name]
missing=[]
for ref,c in comps.items():
    lib,name=c['fp'].split(':')
    local=os.path.join(HERE,'..','lib',lib+'.pretty')          # bibliotecas do projeto (lib/)
    m=pcbnew.FootprintLoad(local if os.path.isdir(local) else f'{FPDIR}/{lib}.pretty',name)
    m.SetReference(ref); m.SetValue(c['value'])
    m.SetPath(pcbnew.KIID_PATH('/'+c['ts']))
    m.SetFPIDAsString(c['fp'])
    if ref in P:
        x,y,r=P[ref]
        m.SetPosition(VECTOR2I(MM(OX+x),MM(OY+y)))
        m.SetOrientationDegrees(r)
    else:
        missing.append(ref); m.SetPosition(VECTOR2I(MM(OX+W+20),MM(OY+len(missing)*8)))
    b.Add(m)
    for p in m.Pads():
        k=(ref,p.GetNumber())
        if k in nets: p.SetNet(net(nets[k]))
# outline
pts=[(0,0),(W,0),(W,H),(0,H)]
for i in range(4):
    s=pcbnew.PCB_SHAPE(b); s.SetShape(pcbnew.SHAPE_T_SEGMENT); s.SetLayer(pcbnew.Edge_Cuts); s.SetWidth(MM(0.15))
    a=pts[i]; c2=pts[(i+1)%4]
    s.SetStart(VECTOR2I(MM(OX+a[0]),MM(OY+a[1]))); s.SetEnd(VECTOR2I(MM(OX+c2[0]),MM(OY+c2[1]))); b.Add(s)
print('fora da placa:',missing)
pcbnew.SaveBoard(os.path.join(HERE,'..','no-idc.kicad_pcb'), b)
