"""Numerical comparisons and single-factor counterfactuals on the same angular grid."""
import csv
import sys
from pathlib import Path
import numpy as np
from types import SimpleNamespace
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"scripts"))
from calf_math import ROOT,segment_coefficients
from calf_anatomy import Anatomy
from calf_parametric import ParametricCalf,CASES
from calf_adaptive import AdaptiveCalf
OUT=ROOT/"renders/V2_05"
PROBLEMS=("short","slim","high","low")


def profiles(m,d,n):
    rings=Anatomy.rings(m,d,n)
    return np.column_stack((-rings[:,:,0].min(1),rings[:,:,0].max(1),
                            -rings[:,:,1].min(1),rings[:,:,1].max(1)))


def waves(d,bounds):
    """Adverse excursions before/after the global outward peak on each side."""
    rows=[]
    for col,name in enumerate(("medial","lateral","back","front")):
        y=bounds[:,col]
        slope=np.gradient(y,d)
        curvature=np.gradient(slope,d)/(1+slope**2)**1.5
        peak=np.argmax(y)
        adverse=np.r_[np.diff(y[:peak+1]) < -1e-10,np.diff(y[peak:]) > 1e-10]
        cuts=np.flatnonzero(np.diff(np.r_[False,adverse,False].astype(int)))
        for i,j in cuts.reshape(-1,2):
            rows.append((name,d[i],d[j],abs(y[j]-y[i]),d[j]-d[i],max(abs(curvature[i:j+1]))))
    return sorted(rows,key=lambda r:-r[3])


def proxy(m,fn):
    return SimpleNamespace(values=fn,quad=m.quad)


def study():
    OUT.mkdir(exist_ok=True,parents=True)
    records=[]
    for key in PROBLEMS:
        _,*args=CASES[key]
        old=ParametricCalf(*args)
        alt=ParametricCalf(*args,reference="D")
        new=AdaptiveCalf(*args)
        z=np.linspace(0,args[0],args[0]*2+1)
        ratio=new.contrast/(140/360)
        h=args[3]/args[0]
        mix=1-np.exp(-6*((ratio-1)**2+((h-.3)/.3)**2))
        baseline=old.values(z)
        exact=new.values(z)
        mapped=np.interp(z,old.depth,new.template.depth)
        piece=new.template.values(mapped)
        piece[:,0]=args[1]+(args[2]-args[1])*(piece[:,0]-220)/140
        raw=new.template.values(mapped)
        piece[:,1:3]*=(piece[:,0]/raw[:,0])[:,None]
        # Shift the physical node locations alone, then refit a natural cubic.
        from calf_math import Surface
        moved=SimpleNamespace(depth=new.depth,poly=segment_coefficients(new.depth,old.data,"B"))
        level_only=Surface.values(moved,z)
        angular=np.arange(16)*np.pi/8
        ellipse=np.column_stack([np.cos(2*angular),np.sin(2*angular)])
        changes=baseline[:,3:]-old.data[2,3:]
        oval=(changes@ellipse)@ellipse.T/8
        variants={"V204":baseline,"A_D":alt.values(z),"B_mix":(1-mix)*baseline+mix*alt.values(z),
                  "level_only":level_only,"piecewise_clock":piece,"V205":exact}
        for label in ("perimeter_only","center_constant","oval_constant","residual_constant","shape_clock_only"):
            v=baseline.copy()
            if label=="perimeter_only": v[:,0]=exact[:,0]
            if label=="center_constant": v[:,1:3]=old.data[2,1:3]
            if label=="oval_constant": v[:,3:]-=oval
            if label=="residual_constant": v[:,3:]-=changes-oval
            if label=="shape_clock_only": v[:,3:]=new.template.values(new.template_depth(z))[:,3:]
            variants[label]=v
        for strength in [1.5,2.5,3.5]:
            deficit=max(0,1-ratio)
            gain=np.exp(-strength*deficit**3/(.04**2+deficit**2))
            v=new.template.values(new.template_depth(z))
            v[:,1:3]*=(exact[:,0]/v[:,0]*gain)[:,None]
            v[:,0]=exact[:,0]
            v[:,3:]=new.anchor+gain*(v[:,3:]-new.anchor)
            variants[f"gain_{strength}"]=v
        for label,data in variants.items():
            w=waves(z,profiles(proxy(new,lambda _:data),z,192))
            records.append([key,label,len(w),*(w[0] if w else ("",0,0,0,0,0))])
    with (OUT/"experiments.csv").open("w",newline="") as f:
        writer=csv.writer(f)
        writer.writerow(["case","experiment","excursions","side","from_mm","to_mm","amplitude_mm","span_mm","max_abs_curvature_per_mm"])
        writer.writerows(records)
    for row in records:
        print(row[0],row[1],row[2],round(row[6],4),round(row[7],2),round(row[8],5))


if __name__=="__main__":
    study()
