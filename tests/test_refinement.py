"""Regression tests for the physical refinement budget."""
import unittest
from unittest.mock import patch

import numpy as np
from modeltri import _topology
from modeltri.refine import PROBES, split


class TwoColors:
    palette = [0, 1]


class SelectiveRefinementTests(unittest.TestCase):
    def setUp(self):
        v=np.array([[0,0,0],[.1,0,0],[0,2,0],[0,0,1.]],float)
        f=np.array([[0,2,1],[0,1,3],[0,3,2],[1,2,3]])
        uv=np.tile(np.array([[0,0],[1,0],[0,1.]]),(4,1,1))
        self.args=v,f,uv,np.zeros((4,3,3)),np.arange(4),[],TwoColors()

    def run_split(self, detector, cap=100, edge=.5, depth=1):
        with patch("modeltri.refine.labels",side_effect=detector):
            return split(*self.args,edge,depth,cap)

    @staticmethod
    def mixed_first(uv,rgb,mid,mats,matcher,probes=PROBES):
        out=np.zeros((len(mid),len(probes)),dtype=np.int32)
        if len(probes)>1: out[mid==0,-1]=1
        return out

    def test_short_edge_not_split_and_mesh_stays_closed(self):
        v,f,_,limited=self.run_split(self.mixed_first)
        self.assertEqual(len(f),8)
        self.assertFalse(limited)
        self.assertFalse(np.any(np.all(v==[.05,0,0],axis=1)))
        self.assertEqual(_topology(f),(0,0,0))

    def test_budget_keeps_useful_progress(self):
        v,f,_,limited=self.run_split(self.mixed_first,cap=6)
        self.assertTrue(limited)
        self.assertEqual(len(f),6)
        self.assertEqual(_topology(f),(0,0,0))

    def test_uniform_and_no_refinement(self):
        def uniform(uv,rgb,mid,mats,matcher,probes=PROBES):
            return np.zeros((len(mid),len(probes)),dtype=np.int32)
        self.assertEqual(len(self.run_split(uniform)[1]),4)
        self.assertEqual(len(self.run_split(self.mixed_first,depth=0)[1]),4)

    def test_large_face_gets_second_look(self):
        def misses_sparse(uv,rgb,mid,mats,matcher,probes=PROBES):
            out=np.zeros((len(mid),len(probes)),dtype=np.int32)
            if len(probes)>len(PROBES): out[mid==0,-1]=1
            return out
        self.assertEqual(len(self.run_split(misses_sparse,edge=.4)[1]),8)
