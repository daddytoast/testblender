"""V2.04. Distances in mm. Five required inputs, optional reference choice."""
from numbers import Real
import numpy as np
from .calf_anatomy import Anatomy
from .calf_math import segment_coefficients

CASES = {
    "reference": ("Эталон",350,220,360,105,"right"),
    "short": ("Короткая",300,200,310,90,"right"),
    "long": ("Длинная",400,240,410,120,"right"),
    "full": ("Выраженная икра",350,180,400,105,"right"),
    "slim": ("Слабо выраженная икра",350,260,320,105,"right"),
    "high": ("Высокая икра",350,220,360,70,"right"),
    "low": ("Низкая икра",350,220,360,150,"right"),
    "left": ("Левая",350,220,360,105,"left"),
}


class ParametricCalf(Anatomy):
    def __init__(self,length,lower,maximum,peak,side,*,reference="C"):
        sizes=(length,lower,maximum,peak)
        if any(isinstance(v,bool) or not isinstance(v,Real) or not np.isfinite(v) for v in sizes):
            raise ValueError("Размеры должны быть конечными числами в миллиметрах.")
        if not (0<peak<length and 0<lower<maximum):
            raise ValueError("Нужны 0 < глубина пика < длина и 0 < нижний обхват < максимальный.")
        if side not in ("right","left") or reference not in ("C","D"):
            raise ValueError("Сторона должна быть right или left, эталон — C или D.")
        super().__init__(reference)
        self.side=side
        old=self.data.copy()
        idx=2
        old_peak=self.depth[idx]
        self.depth=np.where(self.depth<=old_peak,self.depth*peak/old_peak,
            peak+(self.depth-old_peak)*(length-peak)/(self.depth[-1]-old_peak))
        self.depth[[0,idx,-1]]=[0,peak,length]
        self.data[:,0]=lower+(maximum-lower)*(old[:,0]-old[-1,0])/(old[idx,0]-old[-1,0])
        # Solve the linear stationarity constraint with unit contrast data.
        unit=(self.data[:,0:1]-lower)/(maximum-lower)
        response=np.zeros_like(unit)
        response[1]=1
        influence=segment_coefficients(self.depth,response,"B")[1][idx,0]
        unit[1]-=segment_coefficients(self.depth,unit,"B")[1][idx,0]/influence
        self.data[1,0]=lower+(maximum-lower)*unit[1,0]
        self.data[:,1:3]*=(self.data[:,0]/old[:,0])[:,None]
        self.poly=segment_coefficients(self.depth,self.data,"B")
        if not all(np.isfinite(a).all() for a in self.poly):
            raise ValueError("Масштабы выходят за численную точность сплайна.")
        for i,h in enumerate(np.diff(self.depth)):
            a,b,c,e=(p[i] for p in self.poly)
            # Derivative in normalized interval coordinate, units of mm.
            q,r,s=b[0]*h,2*c[0]*h*h,3*e[0]*h**3
            times=[0,1]
            if s and 0 < -r/(2*s) < 1:
                times.append(-r/(2*s))
            t=np.array(times)
            sign=1 if i<idx else -1
            if (sign*(self.data[i+1,0]-a[0])<=0 or
                    np.min(sign*(q+r*t+s*t*t)) < -1e-11*(maximum-lower)):
                raise ValueError(f"Обхват теряет монотонность на участке {self.depth[i]:g}–{self.depth[i+1]:g} мм.")
            for j in range(3,len(a)):
                candidates=[0,h]+[z.real for z in np.roots([3*e[j],2*c[j],b[j]])
                                  if np.isreal(z) and 0<z.real<h]
                t=np.array(candidates)
                if np.min(a[j]+t*(b[j]+t*(c[j]+t*e[j])))<=0:
                    raise ValueError("Интерполяция дала неположительный радиальный вес.")

    def rings(self,depths,n=96):
        rings=super().rings(depths,n)
        if self.side=="left":
            rings=rings[:,(-np.arange(n))%n,:].copy()
            rings[:,:,0]*=-1
        return rings
