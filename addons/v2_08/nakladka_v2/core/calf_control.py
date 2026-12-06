"""Optional upper perimeter on top of the unmodified V2.05 generator."""
import numpy as np
from .calf_adaptive import AdaptiveCalf


class ControlledCalf(AdaptiveCalf):
    def __init__(self,*args,upper=None,**kwargs):
        self.upper=None
        super().__init__(*args,**kwargs)
        self.auto_upper=self.data[0,0]
        if upper is None or upper==self.auto_upper:
            return
        if not np.isfinite(upper) or not 0<upper<self.maximum:
            raise ValueError("Верхний обхват должен быть больше нуля и меньше максимального.")
        self.upper=upper
        self.peak_depth=self.depth[2]
        if upper>self.auto_upper:
            lo,hi=0.,self.peak_depth
            for _ in range(52):
                mid=(lo+hi)/2
                if super().values([mid])[0,0]<upper:
                    lo=mid
                else:
                    hi=mid
            self.warp=(self.peak_depth/(self.peak_depth-(lo+hi)/2))**2-1
        self.data=self.values(self.depth)

    def values(self,depths):
        if self.upper is None:
            return super().values(depths)
        z=np.atleast_1d(depths).astype(float)
        mask=z<self.peak_depth
        if self.upper>self.auto_upper:
            s=(self.peak_depth-z[mask])/self.peak_depth
            z[mask]=self.peak_depth*(1-s/np.sqrt(1+self.warp*s*s))
            return super().values(z)
        v=super().values(z)
        deficit=self.maximum-v[mask,0]
        b=1/(self.maximum-self.upper)-1/(self.maximum-self.auto_upper)
        v[mask,0]=self.maximum-deficit/(1+b*deficit)
        return v
