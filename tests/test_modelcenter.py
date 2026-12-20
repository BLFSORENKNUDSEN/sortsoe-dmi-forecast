import unittest
import json
from datetime import datetime, timezone
from pathlib import Path
import tempfile
import numpy as np
from modelcenter import generate as g
from modelcenter import publish

class ModelcenterTest(unittest.TestCase):
    def test_index(self):
        text = "1:0:d=x:TMP:2 m above ground:6 hour fcst:\n2:100:d=x:PRATE:surface:0-6 hour ave fcst:\n3:200:d=x:PRATE:surface:6 hour fcst:\n4:300:d=x:TMP:850 mb:6 hour fcst:"
        self.assertEqual(g.parse_index(text),{"temperature":(0,99),"rain":(200,299),"temperature850":(300,None)})
    def test_grid_sort_and_units(self):
        x,y=np.meshgrid(np.arange(g.WEST,g.EAST+.1,g.DX),np.arange(g.SOUTH,g.NORTH+.1,g.DX))
        t=273.15+y/10
        a=g.pack_grid("temperature",y.ravel(),(x%360).ravel(),t.ravel())
        self.assertEqual(a.shape,(149,201))
        self.assertEqual(int(a[0,0]),72)
        self.assertEqual(int(a[-1,-1]),35)
        self.assertEqual(int(g.pack_grid("pressure",y.ravel(),x.ravel(),np.full(x.size,101325))[0,0]),10132)
        self.assertEqual(int(g.pack_grid("rain",y.ravel(),x.ravel(),np.full(x.size,1/3600))[0,0]),100)
        t[0,0]=np.nan
        self.assertEqual(g.pack_grid("temperature",y.ravel(),x.ravel(),t.ravel())[-1,0],g.MISSING)
        with self.assertRaises(ValueError):g.pack_grid("temperature",y.ravel()[:-1],x.ravel()[:-1],t.ravel()[:-1])
    def test_binary(self):
        fields={key:np.full((g.NY,g.NX),i,dtype="<i2") for i,key in enumerate(g.FIELDS)}
        with tempfile.TemporaryDirectory() as d:
            f=g.write_frame(Path(d),datetime(2026,1,1,tzinfo=timezone.utc),6,fields)
            a=np.fromfile(Path(d)/f["file"],dtype="<i2").reshape(len(g.FIELDS),g.NY,g.NX)
            self.assertEqual(a[:,0,0].tolist(),list(range(len(g.FIELDS))))
            self.assertEqual(f["valid_utc"],"2026-01-01T06:00:00+00:00")
    def test_eccodes_message(self):
        import eccodes as e
        gid=e.codes_grib_new_from_samples("regular_ll_sfc_grib2")
        try:
            for k,v in {"Ni":g.NX,"Nj":g.NY,"latitudeOfFirstGridPointInDegrees":g.NORTH,"latitudeOfLastGridPointInDegrees":g.SOUTH,"longitudeOfFirstGridPointInDegrees":g.WEST%360,"longitudeOfLastGridPointInDegrees":g.EAST,"iDirectionIncrementInDegrees":g.DX,"jDirectionIncrementInDegrees":g.DX,"shortName":"2t"}.items(): e.codes_set(gid,k,v)
            e.codes_set_values(gid,np.full(g.NX*g.NY,280.15))
            data=e.codes_get_message(gid)
            self.assertEqual(int(g.decode(data)["temperature"][0,0]),70)
        finally:e.codes_release(gid)
    def test_publication_requires_complete_generation(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);tag="2026122006_20261220120000";folder=root/tag;folder.mkdir()
            fields={key:np.full((g.NY,g.NX),1,dtype="<i2") for key in g.FIELDS}
            frame=g.write_frame(folder,datetime(2026,12,20,6,tzinfo=timezone.utc),0,fields)
            frame["file"]=tag+"/"+frame["file"]
            manifest=dict(version=1,nx=g.NX,ny=g.NY,fields=list(g.FIELDS),scales=g.SCALES,missing=g.MISSING,frames=[frame])
            (root/"manifest.json").write_text(json.dumps(manifest))
            with self.assertRaises(AssertionError):publish.validate(root)
            self.assertEqual(publish.validate(root,complete=False)[1],tag)
            (root/frame["file"]).write_bytes(b"bad")
            with self.assertRaises(AssertionError):publish.validate(root,complete=False)
if __name__=="__main__":unittest.main()
