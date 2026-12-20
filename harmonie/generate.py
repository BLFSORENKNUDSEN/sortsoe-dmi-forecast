"""DMI HARMONIE DINI pilot: regional geographic grid from the EDR API."""
import argparse
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import numpy as np
from scipy.spatial import cKDTree

API = "https://opendataapi.dmi.dk/v1"
WEST,EAST,SOUTH,NORTH,DX=5,17,53,59,.025
NX,NY=481,241
STEPS=tuple(range(3,61,3))
FIELDS=("temperature","u","v","gust","pressure","rain","temperature850")
SCALES=dict(temperature=10,u=10,v=10,gust=10,pressure=10,rain=100,temperature850=10)
MISSING=-32768
BBOX="4.9,52.9,17.1,59.1"
GROUPS=(("temperature-2m","wind-dir-10m","wind-speed-10m"),
        ("pressure-sealevel","gust-wind-speed-10m"),("total-precipitation",))
PL="temperature-850hPa"

def iso(t): return t.strftime("%Y-%m-%dT%H:%M:%SZ")
def request_json(url, attempts=5):
    for i in range(attempts):
        try:
            with urlopen(Request(url,headers={"User-Agent":"strandvejr.dk HARMONIE pilot/1"}),timeout=90) as r:
                return json.loads(r.read(45_000_001))
        except (HTTPError,OSError) as exc:
            if isinstance(exc,HTTPError) and exc.code not in (429,500,502,503,504): raise
            if i==attempts-1: raise
            delay=max(10*2**i,int(exc.headers.get("Retry-After","0")) if isinstance(exc,HTTPError) and str(exc.headers.get("Retry-After","")).isdigit() else 0)
            print(f"EDR busy; retry in {delay}s",flush=True);time.sleep(delay)

def query(run,step,kind,params):
    q=urlencode({"bbox":BBOX,"parameter-name":",".join(params),"crs":"crs84","f":"CoverageJSON",
                 "datetime":iso(run+timedelta(hours=step))})
    url=f"{API}/forecastedr/collections/harmonie_dini_{kind}/instances/{run:%Y-%m-%dT%H%M%SZ}/bbox?{q}"
    doc=request_json(url)
    assert doc["type"]=="Coverage"
    assert datetime.fromisoformat(doc["domain"]["axes"]["t"]["values"][0].replace("Z","+00:00"))==run+timedelta(hours=step)
    return doc

def axis_signature(doc):
    a=doc["domain"]["axes"]
    return tuple((a[k]["start"],a[k]["stop"],a[k]["num"]) for k in ("y","x"))

def array(doc,key):
    r=doc["ranges"][key]
    assert r["axisNames"]==["t","y","x"] and r["shape"]==[1,*[a[2] for a in axis_signature(doc)]]
    return np.asarray(r["values"],dtype=float)

class Regrid:
    def __init__(self,doc):
        self.axes=axis_signature(doc)
        lat,lon=array(doc,"latitude"),array(doc,"longitude")
        good=np.isfinite(lat)&np.isfinite(lon)
        self.source=np.flatnonzero(good)
        # Local equirectangular distances, expressed in km.
        xfactor=111.2*np.cos(np.deg2rad(56))
        source=np.column_stack((lon[good]*xfactor,lat[good]*111.2))
        x,y=np.meshgrid(WEST+np.arange(NX)*DX,NORTH-np.arange(NY)*DX)
        dist,idx=cKDTree(source).query(np.column_stack((x.ravel()*xfactor,y.ravel()*111.2)),k=4)
        self.indices=self.source[idx]
        self.weight=1/np.maximum(dist,0.001)**2
        self.valid=dist[:,0]<3.5
    def map(self,doc,key):
        if axis_signature(doc)!=self.axes: raise ValueError("DMI grid changed")
        v=array(doc,key)[self.indices];w=self.weight*np.isfinite(v)
        denom=w.sum(axis=1)
        out=np.divide((np.nan_to_num(v)*w).sum(axis=1),denom,out=np.full(len(v),np.nan),where=denom>0)
        out[~self.valid]=np.nan
        return out.reshape(NY,NX)

def pack(key,v):
    a=np.rint(v*SCALES[key]);valid=np.isfinite(a)&(a>MISSING)&(a<=32767)
    return np.where(valid,a,MISSING).astype("<i2")

def convert(regrid,docs,pl,prior,delta):
    grouped={k:d for d in docs for k in d["ranges"]}
    def get(k): return regrid.map(grouped[k],k)
    # Convert true-north meteorological direction before regridding the vectors,
    # avoiding incorrect averages across north (359/1 degrees).
    winddoc=grouped["wind-dir-10m"]
    sp=array(winddoc,"wind-speed-10m");dr=np.deg2rad(array(winddoc,"wind-dir-10m"))
    def vector(v):
        d=dict(winddoc);d["ranges"]={"vector":dict(winddoc["ranges"]["wind-speed-10m"],values=v)}
        return regrid.map(d,"vector")
    total=get("total-precipitation")
    rain=np.full_like(total,np.nan) if prior is None else np.where(total-prior>=-.05,np.maximum(total-prior,0)/delta,np.nan)
    vals=dict(temperature=get("temperature-2m")-273.15,u=vector(-sp*np.sin(dr)),v=vector(-sp*np.cos(dr)),
              gust=get("gust-wind-speed-10m"),pressure=get("pressure-sealevel")/100,
              rain=rain,temperature850=regrid.map(pl,PL)-273.15)
    for k in FIELDS:
        if k=="rain" and prior is None:continue
        if np.isfinite(vals[k]).mean()<.95:raise ValueError("Incomplete "+k)
    return {k:pack(k,vals[k]) for k in FIELDS},total

def select_run():
    # STAC is authoritative for completeness in both collections.
    for offset in range(5):
        now=datetime.now(timezone.utc)-timedelta(hours=3+3*offset)
        run=now.replace(hour=now.hour//3*3,minute=0,second=0,microsecond=0)
        steps=[]
        for c in ("sf","pl"):
            q=urlencode({"modelRun":iso(run),"limit":100})
            doc=request_json(f"{API}/forecastdata/collections/harmonie_dini_{c}/items?{q}")
            steps.append({int((datetime.fromisoformat(f["properties"]["datetime"].replace("Z","+00:00"))-run).total_seconds()/3600) for f in doc["features"] if f["properties"]["modelRun"]==iso(run)})
        if set(STEPS)<=steps[0]&steps[1]:return run
    raise RuntimeError("No complete DMI cycle with 60 h data")

def generate(out,run,steps):
    import shutil
    out.mkdir(parents=True,exist_ok=True)
    tag=run.strftime("%Y%m%d%H")+"_"+datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    folder=out/tag;folder.mkdir()
    entries=[];previous=None;last=None;grid=None
    try:
        # Seed accumulation if the requested first step is not zero.
        seed=max(0,steps[0]-3)
        if steps[0]>0:
            seedpl=query(run,seed,"pl",(PL,"latitude","longitude"));grid=Regrid(seedpl)
            seeddoc=query(run,seed,"sf",("total-precipitation",))
            previous=grid.map(seeddoc,"total-precipitation");last=seed
        for step in steps:
            pl=query(run,step,"pl",(PL,"latitude","longitude") if grid is None else (PL,))
            if grid is None:grid=Regrid(pl)
            docs=[query(run,step,"sf",g) for g in GROUPS]
            fields,previous=convert(grid,docs,pl,previous,step-last if last is not None else 1);last=step
            name=f"f{step:03d}.bin";(folder/name).write_bytes(b"".join(fields[k].tobytes() for k in FIELDS))
            entries.append(dict(file=f"{tag}/{name}",step_hours=step,valid_utc=iso(run+timedelta(hours=step))))
            print(f"Written DMI +{step} h",flush=True)
        m=dict(version=1,source="DMI HARMONIE DINI",run_utc=iso(run),generated_utc=iso(datetime.now(timezone.utc)),
               west=WEST,east=EAST,south=SOUTH,north=NORTH,nx=NX,ny=NY,dx=DX,fields=list(FIELDS),
               scales=SCALES,missing=MISSING,requested_horizon=max(STEPS),frames=entries,
               precipitation_note="Gennemsnitlig nedbørsintensitet siden forrige prognosetidspunkt")
        tmp=out/"manifest.tmp";tmp.write_text(json.dumps(m,ensure_ascii=False));tmp.replace(out/"manifest.json")
    except Exception:
        shutil.rmtree(folder);raise

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--out",type=Path,required=True);p.add_argument("--run");p.add_argument("--steps",default=",".join(map(str,STEPS)))
    a=p.parse_args();steps=sorted(set(map(int,a.steps.split(","))))
    if not steps or not set(steps)<=set(STEPS):p.error("Invalid steps")
    run=datetime.strptime(a.run,"%Y%m%d%H").replace(tzinfo=timezone.utc) if a.run else select_run()
    generate(a.out,run,steps)
if __name__=="__main__":main()
