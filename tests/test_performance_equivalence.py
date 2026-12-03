"""Regression tests for the optimized hot paths; no machine timing assertions."""
import unittest
from collections import Counter
import numpy as np
from modeltri import _topology
from modeltri.refine import PROBES, _GRID, _interpolate


class HotPathTests(unittest.TestCase):
    def test_interpolation_reference(self):
        rng=np.random.default_rng(42)
        for dtype in (np.float32,np.float64):
            for channels in (2,3):
                corners=rng.uniform(-2,3,(512,3,channels)).astype(dtype)
                for probes in (PROBES[:1],PROBES,_GRID):
                    expected=np.einsum("pc,ncd->npd",probes,corners)
                    np.testing.assert_array_equal(_interpolate(probes,corners),expected)

    def test_packed_edges_match_counting_and_high_indices(self):
        rng=np.random.default_rng(60)
        f=rng.integers(0,40,(200,3))+2**24
        pairs=[(int(a),int(b)) for row in f for a,b in zip(row,np.roll(row,-1))]
        counts=Counter(tuple(sorted(edge)) for edge in pairs)
        forward=Counter((a,b) for a,b in pairs if a<b)
        expected=(sum(x==1 for x in counts.values()),sum(x>2 for x in counts.values()),
                  sum(x==2 and forward[k]!=1 for k,x in counts.items()))
        self.assertEqual(_topology(f),expected)
