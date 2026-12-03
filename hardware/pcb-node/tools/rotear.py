#!/usr/bin/env python3
"""Roteador automatico da placa-base do no: trilhas em B.Cu (face simples) e jumpers em F.Cu.

Congestionamento negociado (PathFinder) numa grade de 0,25 mm. Cada jumper e uma trilha em F.Cu
entre duas vias: na placa caseira vira um fio soldado por cima. A regiao de campo das DIs
(x >= 84 mm e y <= 42 mm, a partir do canto da placa) so aceita as redes de campo, para manter a
isolacao dos PC817.

Uso (KiCad 7/8 com pcbnew no Python, numpy e scipy):
    python3 rotear.py ../no-idc.kicad_pcb saida.kicad_pcb [semente] [iteracoes] [custo_via] [crescimento]
A placa da rev A saiu com: FTURN=100, semente 0, 45 iteracoes, custo de via 300, crescimento 1,3
(8 jumpers curtos, quase todos retos, 65 mm de fio no total). Nenhum jumper passa embaixo do Heltec (U2)
nem do modulo ADS1115 (J13). Variaveis de ambiente opcionais: FCOST (custo da F.Cu, padrao 4) e
FTURN (custo de cada curva de um jumper, padrao 6; com 6 saem 7 jumpers, mas longos e com curvas).
A entrada precisa estar sem trilhas (saida do gerar_pcb.py).
"""
import sys, heapq, math, random, json
import numpy as np
from scipy.ndimage import binary_dilation
import pcbnew
from pcbnew import VECTOR2I, FromMM, ToMM

G = 0.25                      # passo da grade (mm)
CLR = 0.4                     # isolacao (mm)
MARGIN = 0.3                  # folga de rasterizacao
EDGE = 0.8                    # isolacao da borda
POWER = {'+24V','/VIN_RAW','/VIN_F','+5V','/+5V_HELTEC','/DO1_COM','/DO1_NA','/DO1_NF','/DO2_COM','/DO2_NA','/DO2_NF'}
def width(n): return 1.0 if n in POWER else 0.8
def is_field(n):
    import re
    return n == '/COM_DI' or re.match(r'^/DI\d_(IN|Z|R|LED)$', n) is not None

src = sys.argv[1]; dst = sys.argv[2]
seed = int(sys.argv[3]) if len(sys.argv) > 3 else 0
b = pcbnew.LoadBoard(src)
bb = b.GetBoardEdgesBoundingBox()
X0, Y0 = ToMM(bb.GetX()), ToMM(bb.GetY())
W, H = ToMM(bb.GetWidth()), ToMM(bb.GetHeight())
NX, NY = int(round(W / G)) + 1, int(round(H / G)) + 1
xs = X0 + np.arange(NX) * G; ys = Y0 + np.arange(NY) * G
def cell(xmm, ymm): return int(round((xmm - X0) / G)), int(round((ymm - Y0) / G))
def mm(i, j): return X0 + i * G, Y0 + j * G

def disk(r_mm):
    r = r_mm / G; R = int(math.ceil(r))
    yy, xx = np.mgrid[-R:R+1, -R:R+1]
    return (xx*xx + yy*yy) <= r*r + 1e-9

# ---- redes e pads ----
netnames = []; netid = {}
def nid(n):
    if n not in netid: netid[n] = len(netnames); netnames.append(n)
    return netid[n]
owner = [np.full((NX, NY), -1, np.int32), np.full((NX, NY), -1, np.int32)]  # 0=B.Cu 1=F.Cu
pads_of = {}      # net -> list of (pad cells array)
for fp in b.GetFootprints():
    for p in fp.Pads():
        n = p.GetNetname()
        is_npth = p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH
        pb = p.GetBoundingBox()
        i0, j0 = cell(ToMM(pb.GetX()), ToMM(pb.GetY())); i1, j1 = cell(ToMM(pb.GetRight()), ToMM(pb.GetBottom()))
        cells = []
        for i in range(max(i0-1,0), min(i1+2,NX)):
            for j in range(max(j0-1,0), min(j1+2,NY)):
                x, y = mm(i, j)
                if p.HitTest(VECTOR2I(FromMM(x), FromMM(y))): cells.append((i, j))
        if is_npth or not n:
            # furo de fixacao: bloqueia a cabeca do parafuso (raio 3 mm)
            cx, cy = ToMM(p.GetPosition().x), ToMM(p.GetPosition().y)
            ci, cj = cell(cx, cy); R = int(3.0 / G)
            for i in range(ci-R, ci+R+1):
                for j in range(cj-R, cj+R+1):
                    if 0 <= i < NX and 0 <= j < NY and (i-ci)**2 + (j-cj)**2 <= R*R:
                        owner[0][i, j] = owner[1][i, j] = -2
            continue
        k = nid(n)
        for (i, j) in cells: owner[0][i, j] = owner[1][i, j] = k
        if not n.startswith('unconnected'):
            ctr = cell(ToMM(p.GetPosition().x), ToMM(p.GetPosition().y))
            pads_of.setdefault(n, []).append(dict(cells=cells, ctr=ctr, ref=fp.GetReference()+'-'+p.GetNumber()))
pad_owner = [o.copy() for o in owner]

# distancia ate a borda (em mm, ao centro da celula)
ii, jj = np.meshgrid(np.arange(NX), np.arange(NY), indexing='ij')
edgedist = np.minimum.reduce([ii*G, (NX-1-ii)*G, jj*G, (NY-1-jj)*G])
lx = ii*G; ly = jj*G
field_region = (lx >= 84) & (ly <= 42)

# Sem jumper (F.Cu) embaixo dos modulos encaixados em barra femea: Heltec (U2) e ADS1115 (J13).
def _pads_mm(ref):
    fp = b.FindFootprintByReference(ref)
    return [(ToMM(p.GetPosition().x) - X0, ToMM(p.GetPosition().y) - Y0) for p in fp.Pads()] if fp else []
NOJUMP = []
_u = _pads_mm('U2')
if _u:
    xs_, ys_ = [p[0] for p in _u], [p[1] for p in _u]
    NOJUMP.append((min(xs_) - 3.6, min(ys_) - 1.4, max(xs_) + 3.6, max(ys_) + 1.4))   # 50,2 x 25,5 mm
_a = _pads_mm('J13')
if _a:
    xs_, ys_ = [p[0] for p in _a], [p[1] for p in _a]
    cx_ = (min(xs_) + max(xs_)) / 2
    NOJUMP.append((cx_ - 14, ys_[0] - 1.5, cx_ + 14, ys_[0] + 15.5))                  # modulo 28 x 17 mm
nojump = np.zeros((NX, NY), bool)
for (a0, b0, a1, b1) in NOJUMP:
    nojump |= (lx >= a0 - 1.0) & (lx <= a1 + 1.0) & (ly >= b0 - 1.0) & (ly <= b1 + 1.0)
print('zonas sem jumper:', [tuple(round(v, 1) for v in z) for z in NOJUMP])

DIRS = [(1,0),(-1,0),(0,1),(0,-1),(1,1),(1,-1),(-1,1),(-1,-1)]

import time
ITERS = int(sys.argv[4]) if len(sys.argv) > 4 else 20
VIA_COST = float(sys.argv[5]) if len(sys.argv) > 5 else 60.0
import os
FCOST = float(os.environ.get('FCOST', '4.0'))
FTURN = float(os.environ.get('FTURN', '6.0'))
PGROW = float(sys.argv[6]) if len(sys.argv) > 6 else 1.5
INF = float('inf')
nets = [n for n in pads_of if len(pads_of[n]) > 1]
N = NX * NY
padmask = [pad_owner[l] for l in (0, 1)]

def hard_for(n):
    k = netid[n]; hw = width(n) / 2
    out = []
    for l in (0, 1):
        o = padmask[l]
        foreign = ((o >= 0) & (o != k)) | (o == -2)
        blk = binary_dilation(foreign, structure=disk(hw + CLR + MARGIN))
        blk |= edgedist < (EDGE + hw)
        blk |= (~field_region) if is_field(n) else field_region
        if l == 1: blk |= nojump
        out.append(blk)
    return out
HARD = {n: hard_for(n) for n in nets}
NEARPAD = binary_dilation(padmask[0] != -1, structure=disk(0.8 + CLR + MARGIN))
track_cnt = [np.zeros((NX, NY), np.int16) for _ in (0, 1)]
hist = [np.zeros((NX, NY), np.float32) for _ in (0, 1)]
net_cu = {}      # n -> [mask B, mask F]
net_paths = {}

def copper_of(paths, hw):
    m = [np.zeros((NX, NY), bool), np.zeros((NX, NY), bool)]
    vias = np.zeros((NX, NY), bool)
    for path in paths:
        for (i, j, l) in path: m[l][i, j] = True
        for a, c in zip(path, path[1:]):
            if a[2] != c[2]: vias[a[0], a[1]] = True
    out = [binary_dilation(m[l], structure=disk(hw)) if m[l].any() else m[l] for l in (0, 1)]
    if vias.any():
        dv = binary_dilation(vias, structure=disk(0.8))
        out = [out[0] | dv, out[1] | dv]
    return out

def ripup(n):
    if n in net_cu:
        for l in (0, 1): track_cnt[l] -= net_cu[n][l]
        del net_cu[n]

def commit(n, paths):
    cu = copper_of(paths, width(n) / 2)
    for l in (0, 1): track_cnt[l] += cu[l]
    net_cu[n] = cu; net_paths[n] = paths

def soft_for(n):
    hw = width(n) / 2
    return [binary_dilation(track_cnt[l] > 0, structure=disk(hw + CLR + MARGIN)) for l in (0, 1)]

def astar_cost(sources, targets, cost, viaok):
    # cost: [flat list B, flat list F] with INF for blocked; viaok: flat list bool
    tl = np.array(sorted({(i, j) for (i, j, l) in targets}))
    tx0, ty0 = tl.min(0); tx1, ty1 = tl.max(0)
    tset = targets
    def h(i, j):
        dx = max(tx0 - i, 0, i - tx1); dy = max(ty0 - j, 0, j - ty1)
        return max(dx, dy) + 0.4142 * min(dx, dy)
    g = {}; par = {}; openh = []
    for s in sources:
        g[s] = 0.0; par[s] = None; heapq.heappush(openh, (h(s[0], s[1]), 0.0, s, -1))
    cnt = 0
    while openh:
        f, gc, s, d0 = heapq.heappop(openh)
        if gc > g[s] + 1e-9: continue
        if s in tset:
            path = []
            while s is not None: path.append(s); s = par[s]
            return path[::-1]
        cnt += 1
        if cnt > 600000: return None
        i, j, l = s
        cl = cost[l]
        for di, (dx, dy) in enumerate(DIRS):
            a = i + dx; c = j + dy
            if a < 0 or c < 0 or a >= NX or c >= NY: continue
            cc = cl[a * NY + c]
            if cc == INF: continue
            if dx and dy:
                if cl[(i + dx) * NY + j] == INF and cl[i * NY + j + dy] == INF: continue
                step = 1.4142 * cc
            else: step = cc
            if l == 1: step *= FCOST
            if d0 >= 0 and d0 != di: step += 0.5 if l == 0 else FTURN
            ns = (a, c, l); ng = gc + step
            if ng < g.get(ns, INF):
                g[ns] = ng; par[ns] = s; heapq.heappush(openh, (ng + h(a, c), ng, ns, di))
        vcst = viaok[i * NY + j]
        if vcst != INF:
            ns = (i, j, 1 - l); ng = gc + vcst
            if ng < g.get(ns, INF):
                g[ns] = ng; par[ns] = s; heapq.heappush(openh, (ng + h(i, j), ng, ns, -1))
    return None

def route(n, pres):
    ripup(n)
    hw = width(n) / 2
    hard = HARD[n]; soft = soft_for(n)
    cost = []
    for l in (0, 1):
        c = (1.0 + hist[l]) * (1.0 + pres * soft[l].astype(np.float32))
        c[hard[l]] = INF
        cost.append(c.ravel().tolist())
    vb = binary_dilation(hard[0] | hard[1], structure=disk(max(0.8 - hw, 0) + 0.01))
    sv = binary_dilation((track_cnt[0] > 0) | (track_cnt[1] > 0), structure=disk(0.8 + CLR + MARGIN))
    vc = VIA_COST * (1.0 + pres * sv.astype(np.float32))
    vc[vb] = INF
    vc[NEARPAD] = INF
    viaok = vc.ravel().tolist()
    pads = pads_of[n]
    comp = set((i, j, 0) for (i, j) in pads[0]['cells'] if not hard[0][i, j])
    rest = list(pads[1:]); paths = []; fails = []
    while rest:
        targets = {}
        for pi, p in enumerate(rest):
            for (i, j) in p['cells']:
                if not hard[0][i, j]: targets[(i, j, 0)] = pi
        if not comp or not targets:
            fails += [p['ref'] for p in rest]; break
        path = astar_cost(comp, set(targets), cost, viaok)
        if path is None:
            fails.append(rest[0]['ref']); rest = rest[1:]; continue
        p = rest.pop(targets[path[-1]])
        paths.append(path); comp |= set(path)
        comp |= set((i, j, 0) for (i, j) in p['cells'] if not hard[0][i, j])
    commit(n, paths)
    return fails

def conflicts():
    bad = {}
    for n in nets:
        if n not in net_paths: continue
        own = net_cu[n]
        others = [(track_cnt[l] - own[l]) > 0 for l in (0, 1)]
        hw = width(n) / 2
        zone = [binary_dilation(others[l], structure=disk(hw + CLR + MARGIN)) for l in (0, 1)]
        cells = [(i, j, l) for path in net_paths[n] for (i, j, l) in path if zone[l][i, j]]
        zv = binary_dilation(others[0] | others[1], structure=disk(0.8 + CLR + MARGIN))
        for path in net_paths[n]:
            for a, c in zip(path, path[1:]):
                if a[2] != c[2] and zv[a[0], a[1]]: cells += [a, c]
        if cells: bad[n] = cells
    return bad

def span(n):
    c = np.array([p['ctr'] for p in pads_of[n]]); return (c.max(0) - c.min(0)).sum()
order = sorted(nets, key=span)
pres = 0.5
best = None
t0 = time.time()
for it in range(ITERS):
    fails = {}
    for n in order:
        f = route(n, pres)
        if f: fails[n] = f
    bad = conflicts()
    for n, cells in bad.items():
        for (i, j, l) in cells: hist[l][i, j] += 1.0
    nj = sum(1 for n in nets for path in net_paths.get(n, []) for a, c in zip(path, path[1:]) if a[2] != c[2]) // 2
    print(f'it {it}: redes em conflito {len(bad)}, falhas {len(fails)}, jumpers {nj}, pres {pres:.1f}, {time.time()-t0:.0f}s', flush=True)
    if not bad and not fails:
        score = nj
        if best is None or score < best[0]:
            best = (score, {n: list(p) for n, p in net_paths.items()})
        if it >= ITERS // 2: break
    pres *= PGROW
    # rotear primeiro quem teve conflito
    order = [n for n in order if n in bad] + [n for n in order if n not in bad]
if best is None:
    print('sem solucao legal; usando a ultima'); paths_final = net_paths
else:
    print('melhor solucao legal: jumpers', best[0]); paths_final = best[1]

def segs(path):
    out = []; start = path[0]; prev = path[0]; d = None
    for s in path[1:]:
        nd = (s[0]-prev[0], s[1]-prev[1], s[2]-prev[2])
        if nd[2] != 0:
            if prev != start: out.append((start, prev))
            out.append(('via', prev)); start = s; d = None; prev = s; continue
        if d is not None and nd != d:
            out.append((start, prev)); start = prev
        d = nd; prev = s
    if prev != start: out.append((start, prev))
    return out
ntr = nvia = 0
for n, plist in paths_final.items():
    ni = b.FindNet(n); w = FromMM(width(n))
    for path in plist:
        for sg in segs(path):
            if sg[0] == 'via':
                x, y = mm(*sg[1][:2])
                v = pcbnew.PCB_VIA(b); v.SetPosition(VECTOR2I(FromMM(x), FromMM(y)))
                v.SetDrill(FromMM(0.8)); v.SetWidth(FromMM(1.6)); v.SetNet(ni); b.Add(v); nvia += 1; continue
            a, c = sg
            t = pcbnew.PCB_TRACK(b)
            t.SetStart(VECTOR2I(FromMM(mm(a[0], a[1])[0]), FromMM(mm(a[0], a[1])[1])))
            t.SetEnd(VECTOR2I(FromMM(mm(c[0], c[1])[0]), FromMM(mm(c[0], c[1])[1])))
            t.SetLayer(pcbnew.B_Cu if a[2] == 0 else pcbnew.F_Cu)
            t.SetWidth(w); t.SetNet(ni); b.Add(t); ntr += 1
pcbnew.SaveBoard(dst, b)
print(f'trilhas {ntr}, vias {nvia} (jumpers = vias/2)')
