import unittest,json,tempfile
from pathlib import Path
from datetime import datetime,timezone
import numpy as np
from ifs import generate as i
from modelcenter import generate as g
from ifs import publish

RUN=datetime(2026,12,21,tzinfo=timezone.utc)
class IFS(unittest.TestCase):
    def index(self):
        rows=[]
        for j,(param,lev,level) in enumerate(i.MATCH.values()):
            rows.append(dict(date="20261221",time="0000",step="6",stream="oper",type="fc",param=param,levtype=lev,levelist=level,_offset=j*100,_length=100))
        return rows
    def test_index(self):
        rows=self.index()
        data=lambda x:("\n".join(map(json.dumps,x))).encode()
        self.assertEqual(len(i.parse_index(data(rows),RUN,6)),7)
        with self.assertRaises(ValueError):i.parse_index(data(rows[:-1]),RUN,6)
        with self.assertRaises(ValueError):i.parse_index(data(rows+[rows[0]]),RUN,6)
    def test_schedule(self):
        self.assertEqual(len(i.steps_for(RUN)),60)
        self.assertEqual(i.steps_for(RUN.replace(hour=6))[-1],144)
        self.assertIn("/oper/20261221060000-144h-oper-fc",i.url(i.ROOTS[0],RUN.replace(hour=6),144))
    def test_publication_requires_full_horizon(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);tag="2026122100_20261221090000";folder=root/tag;folder.mkdir()
            fields={key:np.ones((g.NY,g.NX),dtype="<i2") for key in g.FIELDS}
            frame=g.write_frame(folder,RUN,6,fields);frame["file"]=tag+"/"+frame["file"]
            m=dict(version=1,source="ECMWF IFS 0.25°",run_utc=RUN.isoformat(),nx=g.NX,ny=g.NY,fields=list(g.FIELDS),scales=g.SCALES,missing=g.MISSING,requested_horizon=360,frames=[frame])
            (root/"manifest.json").write_text(json.dumps(m))
            with self.assertRaises(AssertionError):publish.validate(root)
            self.assertEqual(publish.validate(root,complete=False)[1],tag)
if __name__=="__main__":unittest.main()
