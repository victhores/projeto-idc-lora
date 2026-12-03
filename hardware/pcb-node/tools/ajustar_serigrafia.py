"""Afasta referencias e textos da serigrafia que encostam em pads, jumpers (F.Cu e vias), em outras linhas
da serigrafia, em textos soltos da placa ou na borda. Os jumpers ficam onde estao: so os textos se movem.

Uso (pcbnew do KiCad 7): /usr/bin/python3 ajustar_serigrafia.py no-idc.kicad_pcb no-idc.kicad_pcb
"""
import sys, pcbnew
from pcbnew import FromMM as M, ToMM
b = pcbnew.LoadBoard(sys.argv[1])
SILK = pcbnew.F_SilkS
ERR = M(0.01)

def text_poly(t, clr):
    bb = t.GetBoundingBox(); bb.Inflate(clr)
    return pcbnew.SHAPE_RECT(bb)

def hits(a, shapes, clr=0):
    return any(a.Collide(q, clr) for q in shapes)

texts = []      # textos de serigrafia de footprints (movíveis)
fixed = []      # linhas/círculos da serigrafia
pads = []
for fp in b.GetFootprints():
    for t in [fp.Reference()] + [g for g in fp.GraphicalItems() if isinstance(g, pcbnew.FP_TEXT)]:
        if t.GetLayer() == SILK and t.IsVisible():
            texts.append((fp, t))
    for g in fp.GraphicalItems():
        if g.GetLayer() == SILK and not isinstance(g, pcbnew.FP_TEXT):
            fixed.append(g.GetEffectiveShape())
    for p in fp.Pads():
        pads.append(p.GetEffectiveShape(pcbnew.F_Cu))
jumpers = []    # fios por cima da placa: trilhas em F.Cu e vias, com folga para a espessura do fio
for tr in b.GetTracks():
    if tr.GetClass() == 'PCB_VIA' or tr.GetLayer() == pcbnew.F_Cu:
        jumpers.append(tr.GetEffectiveShape(pcbnew.F_Cu))
for d in b.GetDrawings():
    if d.GetLayer() == SILK:
        fixed.append(d.GetEffectiveShape())
edge = b.GetBoardEdgesBoundingBox(); edge.Inflate(-M(0.6))

def ok(t, idx, placed):
    bb = t.GetBoundingBox()
    if not (edge.Contains(bb.GetOrigin()) and edge.Contains(bb.GetEnd())): return False
    tp = text_poly(t, M(0.1))
    others = [q for j, q in placed.items() if j != idx]
    return not (hits(tp, fixed) or hits(tp, pads) or hits(tp, jumpers, M(0.4)) or hits(tp, others))

placed = {i: text_poly(t, 0) for i, (fp, t) in enumerate(texts)}
bad = [i for i, (fp, t) in enumerate(texts) if not ok(t, i, placed)]
print("textos em conflito:", len(bad))
moved, failed = 0, []
for i in bad:
    fp, t = texts[i]
    orig, orig_ang, orig_size = t.GetPosition(), t.GetTextAngle(), t.GetTextSize()
    c = fp.GetPosition()
    fb = fp.GetBoundingBox(False, False)
    cx, cy = fb.GetCenter().x, fb.GetCenter().y
    cands = []
    # pequenos deslocamentos em torno da posição atual e nas bordas do footprint
    for d in (0.6, 1.0, 1.5, 2.0, 2.5, 3.0, 4.0):
        for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0), (-1, -1), (1, -1), (-1, 1), (1, 1)):
            cands.append((orig.x + M(d * dx), orig.y + M(d * dy)))
    hw, hh = fb.GetWidth() // 2, fb.GetHeight() // 2
    for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
        for g in (0.8, 1.3, 2.0):
            cands.append((cx + dx * (hw + M(g)), cy + dy * (hh + M(g))))
    cands.sort(key=lambda p: (p[0] - orig.x) ** 2 + (p[1] - orig.y) ** 2)
    done = False
    for size in (1.0, 0.8):
        for ang in (orig_ang, pcbnew.EDA_ANGLE(0, pcbnew.DEGREES_T), pcbnew.EDA_ANGLE(90, pcbnew.DEGREES_T)):
            t.SetTextAngle(ang)
            t.SetTextSize(pcbnew.VECTOR2I(M(size), M(size))); t.SetTextThickness(M(0.15 * size))
            for x, y in cands:
                t.SetPosition(pcbnew.VECTOR2I(int(x), int(y)))
                if ok(t, i, placed):
                    done = True; break
            if done: break
        if done: break
    if done:
        placed[i] = text_poly(t, 0); moved += 1
    else:
        t.SetPosition(orig); t.SetTextAngle(orig_ang); t.SetTextSize(orig_size)
        failed.append(f"{fp.GetReference()}:{t.GetText()}")
print("movidos", moved, "sem lugar", failed)
b.Save(sys.argv[2])
