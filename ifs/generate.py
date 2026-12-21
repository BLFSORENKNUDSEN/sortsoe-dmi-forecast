"""ECMWF IFS deterministic control forecast, cropped to the Modelcenter grid."""
import argparse
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import time
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from modelcenter import generate as g

# ECMWF Open Data 0.25 degree; operational control, not ensemble or AIFS.
ROOTS=("https://data.ecmwf.int/forecasts","https://ecmwf-forecasts.s3.amazonaws.com")
FIELDS=g.FIELDS
MATCH={"temperature":("2t","sfc",None),"u":("10u","sfc",None),"v":("10v","sfc",None),
       "gust":("10fg","sfc",None),"pressure":("msl","sfc",None),"rain":("tprate","sfc",None),
       "temperature850":("t","pl","850")}
def steps_for(run):
    return tuple(range(6, (360 if run.hour in (0,12) else 144)+1, 6))

def url(root,run,step):
    return f"{root}/{run:%Y%m%d}/{run:%H}z/ifs/0p25/oper/{run:%Y%m%d%H}0000-{step}h-oper-fc"

def fetch(url,range_=None,attempts=3):
    headers={"User-Agent":"strandvejr.dk IFS Modelcenter/1"}
    if range_:headers["Range"]=f"bytes={range_[0]}-{range_[0]+range_[1]-1}"
    for i in range(attempts):
        try:
            with urlopen(Request(url,headers=headers),timeout=45) as r:
                if range_:
                    expected=f"bytes {range_[0]}-{range_[0]+range_[1]-1}/"
                    if r.status!=206 or not r.headers.get("Content-Range","").startswith(expected):
                        raise RuntimeError("Server returned wrong GRIB range")
                limit=range_[1] if range_ else 2_000_000
                data=r.read(limit+1)
                if len(data)>limit or (range_ and len(data)!=limit):raise RuntimeError("Invalid response length")
                return data
        except (OSError,RuntimeError) as e:
            if isinstance(e,HTTPError) and e.code in (403,404):raise
            if i+1==attempts:raise
            delay=2**i*3
            if isinstance(e,HTTPError) and str(e.headers.get("Retry-After","")).isdigit():delay=max(delay,int(e.headers["Retry-After"]))
            time.sleep(delay)

def parse_index(data,run,step):
    found={}
    for line in data.decode().splitlines():
        if not line.strip():continue
        row=json.loads(line)
        if (row.get("date"),row.get("time"),row.get("step"),row.get("stream"),row.get("type"))!=(run.strftime("%Y%m%d"),run.strftime("%H")+"00",str(step),"oper","fc"):
            raise ValueError("Unexpected ECMWF index identity")
        for key,(param,lev,level) in MATCH.items():
            if row.get("param")==param and row.get("levtype")==lev and (level is None or str(row.get("levelist"))==level):
                if key in found:raise ValueError("Duplicate IFS parameter "+key)
                offset,length=int(row["_offset"]),int(row["_length"])
                if offset<0 or not 1<=length<=30_000_000:raise ValueError("Invalid GRIB range")
                found[key]=(offset,length)
    if set(found)!=set(MATCH):raise ValueError("Missing IFS parameters: "+str(set(MATCH)-set(found)))
    return found

def decode(key,data,run,step):
    import eccodes as e
    gid=e.codes_new_from_message(data)
    try:
        if e.codes_get(gid,"shortName")!=MATCH[key][0] or e.codes_get(gid,"endStep")!=step:raise ValueError("Wrong IFS GRIB message")
        if e.codes_get(gid,"dataDate")!=int(run.strftime("%Y%m%d")) or e.codes_get(gid,"dataTime")!=run.hour*100:raise ValueError("Wrong IFS cycle")
        if key=="temperature850" and (e.codes_get(gid,"typeOfLevel"),e.codes_get(gid,"level"))!=("isobaricInhPa",850):raise ValueError("Wrong pressure level")
        units={"temperature":"K","temperature850":"K","u":"m s**-1","v":"m s**-1","gust":"m s**-1","pressure":"Pa","rain":"kg m**-2 s**-1"}
        if e.codes_get(gid,"units")!=units[key]:raise ValueError("Unexpected units for "+key)
        if e.codes_get(gid,"stepType")!=("max" if key=="gust" else "instant"):raise ValueError("Unexpected statistical period")
        values=e.codes_get_values(gid)
        if e.codes_get(gid,"bitmapPresent"):values=np.where(e.codes_get_array(gid,"bitmap")==1,values,np.nan)
        out=g.pack_grid(key,e.codes_get_array(gid,"latitudes"),e.codes_get_array(gid,"longitudes"),values)
        if (out!=g.MISSING).mean()<.95:raise ValueError("Incomplete IFS field "+key)
        return out
    finally:e.codes_release(gid)

def frame(run,step,preferred):
    errors=[]
    for root in (preferred,*[r for r in ROOTS if r!=preferred]):
        try:
            base=url(root,run,step)
            ranges=parse_index(fetch(base+".index"),run,step)
            # Download seven selected messages only; do not download complete global files.
            with ThreadPoolExecutor(max_workers=3) as ex:
                futures={key:ex.submit(fetch,base+".grib2",bounds) for key,bounds in ranges.items()}
                data={key:f.result() for key,f in futures.items()}
            return {key:decode(key,b,run,step) for key,b in data.items()}
        except (OSError,RuntimeError,ValueError) as e:errors.append(str(e));print(f"IFS {root} +{step}: {e}",flush=True)
    raise RuntimeError("Could not retrieve IFS frame: "+"; ".join(errors))

def select_run(now):
    t=now-timedelta(hours=5)
    first=t.replace(hour=t.hour//6*6,minute=0,second=0,microsecond=0)
    for i in range(5):
        run=first-timedelta(hours=6*i)
        for root in ROOTS:
            try:
                for step in (6,steps_for(run)[-1]):parse_index(fetch(url(root,run,step)+".index",attempts=1),run,step)
                return run,root
            except (OSError,RuntimeError,ValueError) as e:print(f"IFS not ready {run} {root}: {e}",flush=True)
    raise RuntimeError("No complete IFS forecast available")

def generate(out,run,root,steps):
    import shutil
    out.mkdir(parents=True,exist_ok=True)
    tag=run.strftime("%Y%m%d%H")+"_"+datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    folder=out/tag;folder.mkdir()
    entries=[]
    try:
        for step in steps:
            entry=g.write_frame(folder,run,step,frame(run,step,root))
            entry["file"]=tag+"/"+entry["file"];entries.append(entry)
            print(f"Written IFS +{step} h",flush=True)
        m=dict(version=1,source="ECMWF IFS 0.25°",run_utc=run.isoformat(),generated_utc=datetime.now(timezone.utc).isoformat(),
               west=g.WEST,east=g.EAST,south=g.SOUTH,north=g.NORTH,nx=g.NX,ny=g.NY,dx=g.DX,
               fields=list(FIELDS),scales=g.SCALES,missing=g.MISSING,requested_horizon=steps_for(run)[-1],frames=entries,
               precipitation_note="Instantaneous total precipitation rate (water equivalent)",gust_note="Maximum in preceding model interval")
        tmp=out/"manifest.tmp";tmp.write_text(json.dumps(m,ensure_ascii=False));tmp.replace(out/"manifest.json")
    except Exception:
        shutil.rmtree(folder);raise

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--out",type=Path,required=True);p.add_argument("--run");p.add_argument("--steps")
    a=p.parse_args()
    run,root=(datetime.strptime(a.run,"%Y%m%d%H").replace(tzinfo=timezone.utc),ROOTS[0]) if a.run else select_run(datetime.now(timezone.utc))
    steps=sorted(set(map(int,a.steps.split(",")))) if a.steps else steps_for(run)
    if run.hour not in (0,6,12,18) or not steps or not set(steps)<=set(steps_for(run)):p.error("Invalid forecast steps")
    generate(a.out,run,root,steps)
if __name__=="__main__":main()
