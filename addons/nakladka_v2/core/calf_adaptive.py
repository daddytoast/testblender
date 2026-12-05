"""V2.05. Smooth axial transport and contrast-dependent regional variation."""
from numbers import Real
import numpy as np
from .calf_anatomy import Anatomy
from .calf_parametric import ParametricCalf


class AdaptiveCalf(ParametricCalf):
    def __init__(self,length,lower,maximum,peak,side,*,reference="C"):
        if any(isinstance(v,bool) or not isinstance(v,Real) or not np.isfinite(v)
               for v in (length,lower,maximum,peak)):
            raise ValueError("Размеры должны быть конечными числами.")
        if not (0<peak<length and 0<lower<maximum):
            raise ValueError("Требуются 0 < глубина пика < длина и 0 < нижний обхват < максимальный.")
        if side not in ("right","left") or reference not in ("C","D"):
            raise ValueError("Сторона right/left, конфигурация C/D.")
        self.template=Anatomy(reference)
        self.length,self.lower,self.maximum=length,lower,maximum
        self.side=side
        self.quad=self.template.quad
        h=peak/length
        self.odds=(h/(1-h))/(.3/.7)
        u=self.template.depth/350
        self.depth=self.template.depth*(length/350)*self.odds/(1+(self.odds-1)*u)
        self.depth[[0,2,-1]]=[0,peak,length]
        self.contrast=(maximum-lower)/maximum
        # A smooth gain for low contrast. It leaves large contrasts intact.
        deficit=max(0.,1-self.contrast/(140/360))
        self.gain=np.exp(-2.5*deficit**3/(.04**2+deficit**2))
        self.anchor=self.template.data[2,3:]
        self.data=self.values(self.depth)

    def template_depth(self,depths):
        v=np.atleast_1d(depths)/self.length
        if np.any((v<0)|(v>1)):
            raise ValueError("Глубина вне границ модели.")
        return 350*v/(v+self.odds*(1-v))

    def values(self,depths):
        raw=self.template.values(self.template_depth(depths))
        p= self.lower+(self.maximum-self.lower)*(raw[:,0]-220)/140
        data=raw.copy()
        data[:,0]=p
        data[:,1:3]=raw[:,1:3]*(p/raw[:,0])[:,None]*self.gain
        data[:,3:]=self.anchor+self.gain*(raw[:,3:]-self.anchor)
        return data
