"""Gera vista-de-cima.png: cortes da tampa e da base sobre os componentes da placa (conferencia 2D)."""
import sys; from pathlib import Path; AQUI=Path(__file__).resolve().parent; sys.path.insert(0,str(AQUI))
import encapsulamento as e, cadquery as cq, trimesh, numpy as np, matplotlib
matplotlib.use('Agg'); import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
def mesh(o):
    v,f=o.val().tessellate(0.05,0.1); return trimesh.Trimesh([(p.x,p.y,p.z) for p in v],f)
t=mesh(e.tampa()); b=mesh(e.base())
fig,axs=plt.subplots(1,2,figsize=(26,10),dpi=110)
for ax,(m,zs,tit) in zip(axs,[(t,[e.ALT_TOTAL-0.3,e.ALT_BASE+1],'tampa vista de cima'),(b,[e.TOPO_PCB+5, e.FUNDO+1, e.Z_USB],'base cortes')]):
    for c in e.LAYOUT['componentes'].values():
        if c['fab']:
            x0,x1,y0,y1=c['fab']; ax.add_patch(Rectangle((x0,y0),x1-x0,y1-y0,fill=False,ec='green',lw=0.6))
    ax.add_patch(Rectangle((-62.5,-47.5),125,95,fill=False,ec='darkgreen',lw=1.5))
    ax.add_patch(Rectangle((e.H_X0,e.H_Y0),e.H_X1-e.H_X0,e.H_Y1-e.H_Y0,fill=False,ec='blue',lw=1))
    (ox0,ox1),(oy0,oy1)=e.OLED; ax.add_patch(Rectangle((ox0,oy0),ox1-ox0,oy1-oy0,fill=True,fc='#0002',ec='k'))
    for z,col in zip(zs,['r','m','c']):
        seg=trimesh.intersections.mesh_plane(m,[0,0,1],[0,0,z])
        from matplotlib.collections import LineCollection
        ax.add_collection(LineCollection(seg[:,:,:2],colors=col,lw=0.8))
    ax.set_aspect('equal'); ax.set_title(tit); ax.grid(alpha=.3)
plt.savefig(AQUI/'vista-de-cima.png',bbox_inches='tight')
