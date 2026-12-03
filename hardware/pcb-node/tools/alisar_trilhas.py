#!/usr/bin/env python3
"""Alisa as trilhas de B.Cu que o rotear.py deixa em degraus (grade de 0,25 mm).

Para cada trecho de trilha entre dois pontos fixos (pad, via, bifurcacao), troca a sequencia de
segmentos pelo menor numero de retas a 0, 45 ou 90 graus, saindo e chegando no centro dos pads, com
curvas de 90 graus chanfradas em duas de 45 (sem angulos quebrados nem cantos agudos) que respeitam a isolacao (0,4 mm + folga) de tudo o que e de
outra rede, a distancia da borda e a regiao de campo das DIs. Depois e preciso refazer o plano de
terra (plano_terra.py) e rodar o DRC.

Uso: /usr/bin/python3 alisar_trilhas.py entrada.kicad_pcb saida.kicad_pcb
"""
import re
import sys
import math
import pcbnew
from pcbnew import FromMM, ToMM, VECTOR2I

CLR = 0.4 + 0.05          # isolacao + folga
EDGE = 0.8

b = pcbnew.LoadBoard(sys.argv[1])
bb = b.GetBoardEdgesBoundingBox()
X0, Y0 = ToMM(bb.GetX()), ToMM(bb.GetY())
X1, Y1 = X0 + ToMM(bb.GetWidth()), Y0 + ToMM(bb.GetHeight())


def is_field(n):
    return n == '/COM_DI' or re.match(r'^/DI\d_(IN|Z|R|LED)$', n) is not None


def in_field(x, y):
    return (x - X0) >= 84 and (y - Y0) <= 42


# ---------- geometria ----------
def seg_dist(a, b_, c, d):
    """distancia entre os segmentos ab e cd"""
    def pt_seg(p, a, b_):
        ax, ay = a; bx, by = b_; px, py = p
        dx, dy = bx - ax, by - ay
        L = dx * dx + dy * dy
        t = 0 if L == 0 else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / L))
        return math.hypot(px - ax - t * dx, py - ay - t * dy)

    def cross(o, a, b_):
        return (a[0] - o[0]) * (b_[1] - o[1]) - (a[1] - o[1]) * (b_[0] - o[0])
    d1, d2, d3, d4 = cross(c, d, a), cross(c, d, b_), cross(a, b_, c), cross(a, b_, d)
    if ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0)):
        return 0.0
    return min(pt_seg(a, c, d), pt_seg(b_, c, d), pt_seg(c, a, b_), pt_seg(d, a, b_))


def pt_in_poly(p, poly):
    x, y = p; inside = False
    for i in range(len(poly)):
        (x1, y1), (x2, y2) = poly[i], poly[i - 1]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1 + 1e-12) + x1:
            inside = not inside
    return inside


# ---------- obstaculos ----------
pads = []      # (net, poly, bbox)
for fp in b.GetFootprints():
    for p in fp.Pads():
        sp = p.GetEffectivePolygon()
        o = sp.Outline(0)
        poly = [(ToMM(o.CPoint(i).x), ToMM(o.CPoint(i).y)) for i in range(o.PointCount())]
        xs = [q[0] for q in poly]; ys = [q[1] for q in poly]
        pads.append((p.GetNetname(), poly, (min(xs), min(ys), max(xs), max(ys)), p))
        if p.GetDrillSize().x > 0 and not p.GetNetname():     # furo de fixacao: cabeca do parafuso
            c = (ToMM(p.GetPosition().x), ToMM(p.GetPosition().y))
            circ = [(c[0] + 3 * math.cos(a / 16 * 2 * math.pi), c[1] + 3 * math.sin(a / 16 * 2 * math.pi)) for a in range(16)]
            pads.append(("", circ, (c[0] - 3, c[1] - 3, c[0] + 3, c[1] + 3), None))

vias = [(v.GetNetname(), (ToMM(v.GetPosition().x), ToMM(v.GetPosition().y)), ToMM(v.GetWidth()) / 2)
        for v in b.GetTracks() if v.GetClass() == 'PCB_VIA']
P = lambda v: (round(ToMM(v.x), 4), round(ToMM(v.y), 4))
def pt_on_seg(q, a, c):
    if q == a or q == c: return False
    return seg_dist(q, q, a, c) < 0.01


# divide segmentos onde outra trilha da mesma rede chega no meio (T), para o ponto ficar fixo
mudou = True
while mudou:
    mudou = False
    tracks = [t for t in b.GetTracks() if t.GetClass() == 'PCB_TRACK' and t.GetLayer() == pcbnew.B_Cu]
    ends = {}
    for t in tracks:
        for q in (P(t.GetStart()), P(t.GetEnd())): ends.setdefault(t.GetNetname(), set()).add(q)
    for t in tracks:
        a, c = P(t.GetStart()), P(t.GetEnd())
        for q in ends[t.GetNetname()]:
            if pt_on_seg(q, a, c):
                nt = pcbnew.PCB_TRACK(b); nt.SetLayer(pcbnew.B_Cu); nt.SetWidth(t.GetWidth()); nt.SetNet(t.GetNet())
                nt.SetStart(VECTOR2I(FromMM(q[0]), FromMM(q[1]))); nt.SetEnd(t.GetEnd()); b.Add(nt)
                t.SetEnd(VECTOR2I(FromMM(q[0]), FromMM(q[1])))
                mudou = True; break
        if mudou: break
tracks = [t for t in b.GetTracks() if t.GetClass() == 'PCB_TRACK' and t.GetLayer() == pcbnew.B_Cu]
segs = {}      # id -> (net, a, b, hw)
for t in tracks:
    segs[id(t)] = (t.GetNetname(), P(t.GetStart()), P(t.GetEnd()), ToMM(t.GetWidth()) / 2)


def clear(net, a, c, hw, skip):
    if min(a[0], c[0]) - X0 < EDGE + hw or X1 - max(a[0], c[0]) < EDGE + hw: return False
    if min(a[1], c[1]) - Y0 < EDGE + hw or Y1 - max(a[1], c[1]) < EDGE + hw: return False
    # regiao de campo: amostra o segmento
    f = is_field(net)
    L = math.hypot(c[0] - a[0], c[1] - a[1]); n = max(2, int(L / 0.25))
    for k in range(n + 1):
        x = a[0] + (c[0] - a[0]) * k / n; y = a[1] + (c[1] - a[1]) * k / n
        if in_field(x, y) != f: return False
    lo = (min(a[0], c[0]) - 3, min(a[1], c[1]) - 3, max(a[0], c[0]) + 3, max(a[1], c[1]) + 3)
    for (pn, poly, (bx0, by0, bx1, by1), _) in pads:
        if pn == net: continue
        if bx1 < lo[0] or bx0 > lo[2] or by1 < lo[1] or by0 > lo[3]: continue
        if pt_in_poly(a, poly) or pt_in_poly(c, poly): return False
        for i in range(len(poly)):
            if seg_dist(a, c, poly[i - 1], poly[i]) < hw + CLR: return False
    for (vn, vc, vr) in vias:
        if vn == net: continue
        if seg_dist(a, c, vc, vc) < hw + vr + CLR: return False
    for k, (sn, sa, sb, shw) in segs.items():
        if sn == net or k in skip: continue
        if max(sa[0], sb[0]) < lo[0] or min(sa[0], sb[0]) > lo[2] or max(sa[1], sb[1]) < lo[1] or min(sa[1], sb[1]) > lo[3]: continue
        if seg_dist(a, c, sa, sb) < hw + shw + CLR: return False
    return True


def octo(a, c):
    """reta horizontal, vertical ou a 45 graus"""
    dx, dy = abs(c[0] - a[0]), abs(c[1] - a[1])
    return dx < 1e-3 or dy < 1e-3 or abs(dx - dy) < 1e-3


def curva_ok(p0, p1, p2):
    """nao deixa curva mais fechada que 90 graus (canto agudo segura acido na corrosao)"""
    u = (p1[0] - p0[0], p1[1] - p0[1]); v = (p2[0] - p1[0], p2[1] - p1[1])
    return u[0] * v[0] + u[1] * v[1] >= -1e-6


def atalho(net, pts, a, c, hw, skip):
    """liga a ate c com 1 reta ou 2 retas, so a 0/45/90 graus; devolve os pontos novos ou None"""
    opcoes = []
    if octo(a, c):
        opcoes.append([c])
    else:
        dx, dy = c[0] - a[0], c[1] - a[1]
        s_ = min(abs(dx), abs(dy)); sx = math.copysign(s_, dx); sy = math.copysign(s_, dy)
        opcoes.append([(round(a[0] + sx, 4), round(a[1] + sy, 4)), c])     # diagonal primeiro
        opcoes.append([(round(c[0] - sx, 4), round(c[1] - sy, 4)), c])     # reta primeiro
    for op in opcoes:
        seq = [a] + op
        if len(pts) >= 2 and not curva_ok(pts[-2], a, seq[1]): continue
        if any(not curva_ok(seq[k], seq[k + 1], seq[k + 2]) for k in range(len(seq) - 2)): continue
        if all(clear(net, seq[k], seq[k + 1], hw, skip) for k in range(len(seq) - 1)):
            return op
    return None


def centro(net, q):
    """ponta de trilha dentro de um pad da mesma rede vai para o centro do pad (barramentos alinhados)"""
    for (pn, poly, (bx0, by0, bx1, by1), pad) in pads:
        if pad is not None and pn == net and bx0 - 1 <= q[0] <= bx1 + 1 and by0 - 1 <= q[1] <= by1 + 1 \
                and pad.HitTest(VECTOR2I(FromMM(q[0]), FromMM(q[1])), FromMM(0.45)):
            return P(pad.GetPosition())      # dentro do pad ou encostado na borda dele
    return q


def custo(seq):
    """cada reta custa 1; reta curta (degrau) custa mais, para nao sobrar desnivel pequeno"""
    c = 0
    for a, d in zip(seq, seq[1:]):
        L = math.hypot(d[0] - a[0], d[1] - a[1])
        c += 1 + (3 if L < 1.0 else 0)
    return c


def menor_caminho(net, chain, hw, skip):
    """menor custo de chain[0] ate chain[-1] usando atalhos a 0/45/90 graus entre pontos do trecho"""
    n = len(chain)
    best = [None] * n
    best[0] = (0, [chain[0]])
    for j in range(1, n):
        for i in range(j):
            if best[i] is None: continue
            ci, path = best[i]
            if best[j] is not None and ci + 1 >= best[j][0]: continue
            op = atalho(net, path, chain[i], chain[j], hw, skip)
            if op is None and i == j - 1:
                op = [chain[j]]; extra = 50       # trecho original do roteador
            elif op is None:
                continue
            else:
                extra = 0
            c = ci + custo([chain[i]] + op) + extra
            if best[j] is None or c < best[j][0]:
                best[j] = (c, path + op)
    return best[-1][1]


DIRS = [(1, 0), (0, 1), (1, 1), (1, -1)]


def cruza(p, d1, q, d2):
    """intersecao da reta p + t*d1 com q + u*d2 (None se paralelas)"""
    den = d1[0] * d2[1] - d1[1] * d2[0]
    if abs(den) < 1e-9: return None
    t = ((q[0] - p[0]) * d2[1] - (q[1] - p[1]) * d2[0]) / den
    return (round(p[0] + t * d1[0], 4), round(p[1] + t * d1[1], 4))


def endireitar(net, pts, hw, skip):
    """troca 1 a 3 quinas seguidas por uma so, na intersecao de retas a 0/45/90 graus que passam pelos
    pontos fixos dos lados. Tira o toquinho dentro do pad (a reta passa a sair pelo centro do furo) e os
    degraus em Z. So aceita se nao piorar a isolacao e se o custo (quinas + degraus curtos) cair."""
    mudou = True
    while mudou:
        mudou = False
        for w in (4, 3, 2):
            i = 0
            while i + w < len(pts):
                k = i + w
                a, c = pts[i], pts[k]
                atual = custo(pts[i:k + 1])
                melhor = None
                for d1 in DIRS:
                    for d2 in DIRS:
                        q = cruza(a, d1, c, d2)
                        if q is None or q == a or q == c: continue
                        if abs(q[0] - a[0]) > 60 or abs(q[1] - a[1]) > 60: continue
                        novo = [a, q, c]
                        if custo(novo) >= atual: continue
                        if i > 0 and not curva_ok(pts[i - 1], a, q): continue
                        if k + 1 < len(pts) and not curva_ok(q, c, pts[k + 1]): continue
                        if not curva_ok(a, q, c): continue
                        if not (clear(net, a, q, hw, skip) and clear(net, q, c, hw, skip)): continue
                        if melhor is None or custo(novo) < custo(melhor): melhor = novo
                    # reta unica
                if octo(a, c) and custo([a, c]) < atual and clear(net, a, c, hw, skip) \
                        and (i == 0 or curva_ok(pts[i - 1], a, c)) and (k + 1 >= len(pts) or curva_ok(a, c, pts[k + 1])):
                    melhor = [a, c]
                if melhor is not None:
                    pts = pts[:i] + melhor + pts[k + 1:]
                    mudou = True
                else:
                    i += 1
    return pts


def chanfrar(net, pts, hw, skip):
    """troca cada curva de 90 graus por duas de 45 (chanfro), do maior tamanho que couber na isolacao"""
    out = list(pts); k = 1
    while k < len(out) - 1:
        a, b_, c = out[k - 1], out[k], out[k + 1]
        u = (b_[0] - a[0], b_[1] - a[1]); v = (c[0] - b_[0], c[1] - b_[1])
        lu, lv = math.hypot(*u), math.hypot(*v)
        if lu < 1e-6 or lv < 1e-6 or abs(u[0] * v[0] + u[1] * v[1]) > 1e-6 * lu * lv:
            k += 1; continue                     # nao e 90 graus
        feito = False
        for t in (1.5, 1.0, 0.75, 0.5, 0.35):
            # nao comer mais que metade de um trecho que tem outra curva na ponta; ate o fim se for ponta fixa
            mu = lu if k - 1 == 0 else lu / 2
            mv = lv if k + 1 == len(out) - 1 else lv / 2
            tu = min(t, mu - 0.01); tv = min(t, mv - 0.01)
            tt = min(tu, tv)
            if tt < 0.3: break
            p1 = (round(b_[0] - u[0] / lu * tt, 4), round(b_[1] - u[1] / lu * tt, 4))
            p2 = (round(b_[0] + v[0] / lv * tt, 4), round(b_[1] + v[1] / lv * tt, 4))
            if clear(net, p1, p2, hw, skip):
                novo = [p1, p2]
                if p1 == a: novo = [p2]
                if p2 == c: novo = [p1] if p1 != a else []
                out = out[:k] + novo + out[k + 1:]
                feito = True; break
        k += 1 if not feito else max(1, len([1 for _ in ()]) + 1)
    return out


# ---------- trechos por rede ----------
antes = len(tracks); novos = 0
by_net = {}
for t in tracks:
    by_net.setdefault(t.GetNetname(), []).append(t)
for net, ts in by_net.items():
    deg = {}
    for t in ts:
        for q in (P(t.GetStart()), P(t.GetEnd())):
            deg[q] = deg.get(q, 0) + 1
    fixed = set(q for q, d in deg.items() if d != 2)
    for q in deg:
        if any(vn == net and math.hypot(q[0] - vc[0], q[1] - vc[1]) < 0.05 for vn, vc, _ in vias): fixed.add(q)
        for (pn, poly, (bx0, by0, bx1, by1), pad) in pads:
            if pn == net and bx0 <= q[0] <= bx1 and by0 <= q[1] <= by1 and pt_in_poly(q, poly): fixed.add(q)
    adj = {}
    for t in ts:
        a, c = P(t.GetStart()), P(t.GetEnd())
        adj.setdefault(a, []).append((c, t)); adj.setdefault(c, []).append((a, t))
    used = set()
    for start in list(fixed):
        for (nxt, t0) in adj.get(start, []):
            if id(t0) in used: continue
            chain = [start]; tl = []; cur = start; t = t0
            while True:
                used.add(id(t)); tl.append(t)
                a, c = P(t.GetStart()), P(t.GetEnd())
                cur = c if a == cur else a
                chain.append(cur)
                if cur in fixed: break
                nx = [(q, tt) for q, tt in adj[cur] if id(tt) not in used]
                if not nx: break
                t = nx[0][1]
            orig = list(chain)
            chain = [centro(net, chain[0]), *chain[1:-1], centro(net, chain[-1])]
            hw = max(ToMM(x.GetWidth()) for x in tl) / 2
            skip = set(id(x) for x in tl)
            pts = chanfrar(net, endireitar(net, menor_caminho(net, chain, hw, skip), hw, skip), hw, skip)
            if pts == orig or (len(pts) - 1 >= len(tl) and chain == orig): continue
            ni = tl[0].GetNet(); w = tl[0].GetWidth()
            for x in tl:
                del segs[id(x)]; b.Remove(x)
            for a, c in zip(pts, pts[1:]):
                nt = pcbnew.PCB_TRACK(b); nt.SetLayer(pcbnew.B_Cu); nt.SetWidth(w); nt.SetNet(ni)
                nt.SetStart(VECTOR2I(FromMM(a[0]), FromMM(a[1]))); nt.SetEnd(VECTOR2I(FromMM(c[0]), FromMM(c[1])))
                b.Add(nt); novos += 1; segs[('novo', novos)] = (net, a, c, ToMM(w) / 2)
depois = sum(1 for t in b.GetTracks() if t.GetClass() == 'PCB_TRACK' and t.GetLayer() == pcbnew.B_Cu)
pcbnew.SaveBoard(sys.argv[2], b)
print(f"segmentos em B.Cu: {antes} -> {depois}")
