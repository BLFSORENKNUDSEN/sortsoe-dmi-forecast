import unittest
import numpy as np
from harmonie import generate as g

class HarmonieTest(unittest.TestCase):
    def test_pack_and_missing(self):
        self.assertEqual(g.pack("pressure",np.array([1013.2,np.nan])).tolist(),[10132,g.MISSING])
        self.assertEqual(g.pack("rain",np.array([1.23])).tolist(),[123])
    def test_convert(self):
        # Synthetic source grid reduces to a single value at all output points.
        class Grid:
            def map(self,doc,k):
                return np.asarray(doc["ranges"][k]["values"],dtype=float)
        def doc(**vals):
            return {"domain":{"axes":{"x":{"start":0,"stop":1,"num":2},"y":{"start":0,"stop":1,"num":2}}},
                    "ranges":{k:{"axisNames":["t","y","x"],"shape":[1,2,2],"values":[v]*4} for k,v in vals.items()}}
        docs=[doc(**{"temperature-2m":280.15,"wind-dir-10m":270,"wind-speed-10m":10}),
              doc(**{"pressure-sealevel":101320,"gust-wind-speed-10m":16}),doc(**{"total-precipitation":7})]
        fields,total=g.convert(Grid(),docs,doc(**{g.PL:268.15}),np.ones(4),3)
        self.assertEqual([int(fields[k][0]) for k in g.FIELDS],[70,100,0,160,10132,200,-50])
        self.assertTrue(np.all(total==7))
    def test_grid_axis_signature(self):
        d={"domain":{"axes":{"x":{"start":0,"stop":2,"num":3},"y":{"start":1,"stop":2,"num":2}}},
           "ranges":{"a":{"axisNames":["t","y","x"],"shape":[1,2,3],"values":[1,2,3,None,5,6]}}}
        self.assertEqual(g.axis_signature(d),((1,2,2),(0,2,3)))
        self.assertTrue(np.isnan(g.array(d,"a")[3]))
if __name__=="__main__":unittest.main()
