import unittest,json,tempfile
from unittest.mock import patch
from pathlib import Path
from datetime import datetime,timezone
import numpy as np
from ifs import generate as i
from modelcenter import generate as g
from ifs import publish

RUN=datetime(2026,12,21,tzinfo=timezone.utc)
class IFS(unittest.TestCase):
    def index(self,step=6,run=RUN):
        rows=[]
        for j,key in enumerate(i.MATCH):
            param,lev,level=i.match_for(key,step)
            rows.append(dict(date=run.strftime("%Y%m%d"),time=run.strftime("%H")+"00",step=str(step),stream="oper",type="fc",param=param,levtype=lev,levelist=level,_offset=j*100,_length=100))
        return rows
    def test_index(self):
        rows=self.index()
        data=lambda x:("\n".join(map(json.dumps,x))).encode()
        self.assertEqual(len(i.parse_index(data(rows),RUN,6)),7)
        with self.assertRaises(ValueError):i.parse_index(data(rows[:-1]),RUN,6)
        with self.assertRaises(ValueError):i.parse_index(data(rows+[rows[0]]),RUN,6)
    def test_gust_parameter_switch(self):
        for run in (RUN,RUN.replace(hour=6)):
            for step in (90,96,144,150,360):
                if step not in i.steps_for(run):continue
                with self.subTest(run=run,step=step):
                    rows=self.index(step,run)
                    gust=next(r for r in rows if r["param"].startswith("10fg"))
                    self.assertEqual(gust["param"],"10fg3" if 90<step<=144 else "10fg")
                    data=lambda rows:("\n".join(map(json.dumps,rows))).encode()
                    self.assertEqual(len(i.parse_index(data(rows),run,step)),7)
                    with self.assertRaises(ValueError):
                        i.parse_index(data([r for r in rows if r is not gust]),run,step)
                    gust["param"]="10fg" if gust["param"]=="10fg3" else "10fg3"
                    with self.assertRaises(ValueError):
                        i.parse_index(data(rows),run,step)
    def test_schedule(self):
        self.assertEqual(len(i.steps_for(RUN)),60)
        self.assertEqual(i.steps_for(RUN.replace(hour=6))[-1],144)
        self.assertIn("/oper/20261221060000-144h-oper-fc",i.url(i.ROOTS[0],RUN.replace(hour=6),144))
    def test_field_failover_keeps_successes(self):
        rows=self.index();data=("\n".join(map(json.dumps,rows))).encode()
        calls=[]
        failed_offset=rows[3]["_offset"]
        def fetch(url,bounds=None,attempts=2):
            if bounds is None:return data
            calls.append((url,bounds[0]))
            if url.startswith(i.ROOTS[0]) and bounds[0]==failed_offset:raise OSError("Temporary disconnect")
            return b"mock"
        fields={key:np.ones((g.NY,g.NX),dtype="<i2") for key in g.FIELDS}
        with patch.object(i,"fetch",side_effect=fetch),patch.object(i,"decode",side_effect=lambda key,*args:fields[key]):
            result=i.frame(RUN,6,i.ROOTS[0],rounds=1)
        self.assertEqual(set(result),set(fields));self.assertEqual(len(calls),8)
        self.assertEqual([x[1] for x in calls if x[0].startswith(i.ROOTS[1])],[failed_offset])
    def test_resume_and_corrupt_checkpoint(self):
        fields={key:np.ones((g.NY,g.NX),dtype="<i2") for key in g.FIELDS}
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);out=root/"out";cache=root/"cache";calls=[]
            def bad(run,step,preferred):
                calls.append(step)
                if step==12:raise OSError("503")
                return fields
            with patch.object(i,"frame",side_effect=bad),patch.object(i.time,"sleep"):
                with self.assertRaises(RuntimeError):i.generate(out,RUN,i.ROOTS[0],[6,12,18],cache)
            self.assertEqual(calls,[6,12,18,12])
            self.assertFalse((out/"manifest.json").exists())
            self.assertIsNotNone(i.cached_frame(cache,RUN,6))
            self.assertIsNotNone(i.cached_frame(cache,RUN,18))
            i.checkpoint_path(cache,RUN,18).write_bytes(b"bad")
            self.assertIsNone(i.cached_frame(cache,RUN,18))
            calls.clear()
            def good(run,step,preferred):calls.append(step);return fields
            with patch.object(i,"frame",side_effect=good):
                i.generate(out,RUN,i.ROOTS[0],[6,12,18],cache)
            self.assertEqual(calls,[12,18])
            self.assertEqual([f["step_hours"] for f in json.loads((out/"manifest.json").read_text())["frames"]],[6,12,18])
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
