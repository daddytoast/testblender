"""C2 anatomy profiles. One free perimeter node enforces a stationary peak."""
import json
import numpy as np
from .calf_math import ROOT, Surface, angular, segment_coefficients


def basis16(theta, order=0):
    # The eight old cardinal functions are sampled at double angular speed.
    # Lift each nonzero local column to its actual index on the 16-knot circle.
    theta = np.asarray(theta)
    compressed = angular(2*theta, order)*2**order
    first = np.floor(2*theta*(4/np.pi)).astype(int)-1
    cols = (first[:,None]+np.arange(4))%16
    basis = np.zeros((len(theta),16))
    np.put_along_axis(basis,cols,np.take_along_axis(compressed,cols%8,axis=1),axis=1)
    return basis


def refine_eight(w):
    result = np.empty((*w.shape[:-1],16))
    result[...,::2] = (np.roll(w,1,axis=-1)+6*w+np.roll(w,-1,axis=-1))/8
    result[...,1::2] = (w+np.roll(w,-1,axis=-1))/2
    return result


class Anatomy(Surface):
    def __init__(self, variant):
        spec = json.loads((ROOT/f"data/calf_v203_{variant}.json").read_text(encoding="utf-8"))
        rows = spec["levels"]
        self.depth = np.array([r[0] for r in rows],float)
        self.data = np.array([r[1:4]+r[4] for r in rows],float)
        if self.data.shape[1]!=19 or np.any(np.diff(self.depth)<=0):
            raise ValueError("Invalid anatomical levels")
        free, = np.flatnonzero(np.isnan(self.data[:,0]))
        peak, = np.flatnonzero(self.depth==spec["peak_depth_mm"])
        self.data[free,0] = self.data[peak,0]
        trial = self.data[:,:1].copy()
        trial[free] += 1
        slope = segment_coefficients(self.depth,self.data[:,:1],"B")[1][peak,0]
        perturbed = segment_coefficients(self.depth,trial,"B")[1][peak,0]
        self.data[free,0] -= slope/(perturbed-slope)
        self.poly = segment_coefficients(self.depth,self.data,"B")
        x, weights = np.polynomial.legendre.leggauss(12)
        theta = ((np.arange(16)[:,None]+(x+1)/2)*np.pi/8).ravel()
        self.quad = basis16(theta), basis16(theta,1), np.tile(weights*np.pi/16,16)

    def rings(self, depths, n=96):
        values = self.values(depths)
        w = values[:,3:]
        if np.any(w<=0) or np.any(values[:,0]<=0):
            raise ValueError("Nonpositive section")
        b, db, weights = self.quad
        scale = values[:,0]/(np.hypot(w@b.T,w@db.T)@weights)
        theta = np.arange(n)*2*np.pi/n
        radius = (w@basis16(theta).T)*scale[:,None]
        xy = values[:,None,1:3]+radius[:,:,None]*np.column_stack((np.cos(theta),np.sin(theta)))
        return np.dstack((xy,np.broadcast_to(-np.asarray(depths)[:,None],radius.shape)))
