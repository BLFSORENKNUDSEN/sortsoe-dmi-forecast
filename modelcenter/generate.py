"""Generate compact regional GFS grid frames for Strandvejr Modelcenter."""
import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import time
from urllib.request import Request, urlopen
from urllib.parse import urlencode

import numpy as np

AWS = "https://noaa-gfs-bdp-pds.s3.amazonaws.com"
NOMADS = "https://nomads.ncep.noaa.gov/cgi-bin/filter_gfs_0p25.pl"
WEST, EAST, SOUTH, NORTH, DX = -12, 38, 35, 72, .25
NX, NY = 201, 149
STEPS = tuple(range(0, 121, 6)) + tuple(range(132, 385, 12))
FIELDS = {
    "temperature": ("TMP", "2 m above ground"),
    "u": ("UGRD", "10 m above ground"),
    "v": ("VGRD", "10 m above ground"),
    "gust": ("GUST", "surface"),
    "pressure": ("PRMSL", "mean sea level"),
    "rain": ("PRATE", "surface"),
    "temperature850": ("TMP", "850 mb"),
}
SCALES = dict(temperature=10, u=10, v=10, gust=10, pressure=10, rain=100, temperature850=10)
MISSING = -32768

def candidates(now):
    ready = now - timedelta(hours=5)
    first = ready.replace(hour=ready.hour // 6 * 6, minute=0, second=0, microsecond=0)
    return [first - timedelta(hours=6*i) for i in range(5)]

def aws_url(run, step):
    return f"{AWS}/gfs.{run:%Y%m%d}/{run:%H}/atmos/gfs.t{run:%H}z.pgrb2.0p25.f{step:03d}"

def fetch(url, byte_range=None, attempts=3):
    headers = {"User-Agent": "strandvejr.dk modelcenter/0.1"}
    if byte_range:
        headers["Range"] = f"bytes={byte_range[0]}-{byte_range[1] or ''}"
    for i in range(attempts):
        try:
            with urlopen(Request(url, headers=headers), timeout=70) as response:
                if byte_range and response.status != 206:
                    raise RuntimeError("Server ignored byte range")
                data = response.read(30_000_001)
                if len(data) > 30_000_000: raise RuntimeError("Unexpectedly large response")
                if byte_range and byte_range[1] is not None and len(data) != byte_range[1]-byte_range[0]+1:
                    raise RuntimeError("Truncated GRIB range")
                return data
        except (OSError, RuntimeError) as exc:
            if i+1 == attempts: raise RuntimeError(str(exc)) from exc
            time.sleep(2**i)

def parse_index(index):
    rows = []
    for line in index.splitlines():
        p = line.split(":")
        if len(p) >= 6 and p[1].isdigit():
            rows.append((int(p[1]), p[3], p[4], p[5]))
    if not rows or any(a[0]>=b[0] for a,b in zip(rows, rows[1:])):
        raise ValueError("Invalid GRIB index")
    result = {}
    for i, (start, name, lev, forecast) in enumerate(rows):
        if "ave" in forecast or "acc" in forecast or "max" in forecast:
            continue
        for key, pair in FIELDS.items():
            if pair == (name, lev):
                result.setdefault(key, (start, rows[i+1][0]-1 if i+1<len(rows) else None))
    return result

def subset_url(run, step):
    q = dict(file=f"gfs.t{run:%H}z.pgrb2.0p25.f{step:03d}", dir=f"/gfs.{run:%Y%m%d}/{run:%H}/atmos",
             subregion="", leftlon=WEST, rightlon=EAST, bottomlat=SOUTH, toplat=NORTH)
    for level in ("2_m_above_ground","10_m_above_ground","surface","mean_sea_level","850_mb"):
        q["lev_"+level]="on"
    for var, _ in FIELDS.values(): q["var_"+var]="on"
    return NOMADS+"?"+urlencode(q)

def grib_identity(e, gid):
    name=e.codes_get(gid,"shortName")
    lev=e.codes_get(gid,"typeOfLevel")
    height=e.codes_get(gid,"level")
    step=e.codes_get(gid,"stepType")
    if step != "instant": return None
    if name in ("2t","t2m","t") and lev=="heightAboveGround" and height==2: return "temperature"
    if name in ("10u","u10","u") and lev=="heightAboveGround" and height==10: return "u"
    if name in ("10v","v10","v") and lev=="heightAboveGround" and height==10: return "v"
    if name in ("gust","10fg","fg10") and lev in ("surface","heightAboveGround"): return "gust"
    if name in ("prmsl","msl") and lev=="meanSea": return "pressure"
    if name in ("prate","prr") and lev=="surface": return "rain"
    if name in ("t","tmp") and lev=="isobaricInhPa" and height==850: return "temperature850"
    return None

def pack_grid(key, lat, lon, values):
    lon = (lon+180)%360-180
    mask=(lat>=SOUTH-1e-5)&(lat<=NORTH+1e-5)&(lon>=WEST-1e-5)&(lon<=EAST+1e-5)
    x=np.rint((lon[mask]-WEST)/DX).astype(int)
    y=np.rint((NORTH-lat[mask])/DX).astype(int)
    if len(x)!=NX*NY or len(np.unique(y*NX+x))!=NX*NY:
        raise ValueError("Incomplete or unexpected GFS grid")
    v=values[mask]
    if key.startswith("temperature"): v=v-273.15
    if key=="pressure": v=v/100
    if key=="rain": v=np.maximum(v,0)*3600
    v=np.rint(v*SCALES[key])
    valid=np.isfinite(v)&(v>MISSING)&(v<=32767)
    out=np.full((NY,NX),MISSING,dtype="<i2")
    out[y,x]=np.where(valid,v,MISSING).astype("<i2")
    if not valid.any(): raise ValueError("Empty field "+key)
    return out

def decode(data, expected=None):
    import eccodes as e
    result={}
    with tempfile.TemporaryFile() as temp:
        temp.write(data); temp.seek(0)
        while True:
            gid=e.codes_grib_new_from_file(temp)
            if gid is None: break
            try:
                key=grib_identity(e,gid)
                if key is None or (expected and key!=expected): continue
                values=e.codes_get_values(gid)
                if e.codes_get(gid,"bitmapPresent"):
                    values=np.where(e.codes_get_array(gid,"bitmap")==1,values,np.nan)
                result[key]=pack_grid(key,e.codes_get_array(gid,"latitudes"),e.codes_get_array(gid,"longitudes"),values)
            finally: e.codes_release(gid)
    return result

def frame(run, step, source):
    if source=="aws":
        url=aws_url(run,step)
        ranges=parse_index(fetch(url+".idx",attempts=2).decode())
        result={}
        for key, bounds in ranges.items():
            result.update(decode(fetch(url,bounds),key))
    else:
        result=decode(fetch(subset_url(run,step)))
    required=set(FIELDS)-{"rain"}
    if not required<=result.keys():
        raise RuntimeError("Missing GFS fields: "+str(sorted(required-result.keys())))
    # Zero is not assumed for an unavailable precipitation field.
    result.setdefault("rain",np.full((NY,NX),MISSING,dtype="<i2"))
    return result

def write_frame(out, run, step, fields):
    name=f"f{step:03d}.bin"
    (out/name).write_bytes(b"".join(fields[k].astype("<i2").tobytes() for k in FIELDS))
    return dict(file=name,step_hours=step,valid_utc=(run+timedelta(hours=step)).isoformat())

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--out",type=Path,default=Path("modelcenter/output"))
    parser.add_argument("--steps",default=",".join(map(str,STEPS)))
    parser.add_argument("--source",choices=["auto","aws","nomads"],default="auto")
    parser.add_argument("--run",help="UTC cycle, e.g. 2026122006")
    args=parser.parse_args()
    steps=sorted(set(map(int,args.steps.split(","))))
    if not steps or min(steps)<0 or max(steps)>384 or any(s%3 for s in steps): parser.error("Invalid forecast steps")
    runs=[datetime.strptime(args.run,"%Y%m%d%H").replace(tzinfo=timezone.utc)] if args.run else candidates(datetime.now(timezone.utc))
    sources=["aws","nomads"] if args.source=="auto" else [args.source]
    selection=None
    for run in runs:
        for source in sources:
            try:
                first=frame(run,steps[0],source)
                selection=(run,source,first);break
            except (RuntimeError, ValueError, OSError) as exc: print(f"{run} {source}: {exc}",flush=True)
        if selection: break
    if not selection: raise RuntimeError("No complete initial frame. Existing data untouched.")
    run,source,first=selection
    # Unique generation folder makes manifest the only switch-over point.
    args.out.mkdir(parents=True,exist_ok=True)
    tag=run.strftime("%Y%m%d%H")+"_"+datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    out=args.out/tag; out.mkdir()
    entries=[]
    try:
        for step in steps:
            try: fields=first if step==steps[0] else frame(run,step,source)
            except (RuntimeError, ValueError, OSError) as exc:
                print(f"Stopped at +{step}: {exc}",flush=True);break
            entry=write_frame(out,run,step,fields)
            entry["file"]=tag+"/"+entry["file"]; entries.append(entry)
            print(f"Written +{step} h",flush=True)
        if not entries: raise RuntimeError("No data")
        manifest=dict(version=1,source="NOAA GFS 0.25°",download=source,run_utc=run.isoformat(),
                      generated_utc=datetime.now(timezone.utc).isoformat(),west=WEST,east=EAST,south=SOUTH,north=NORTH,
                      nx=NX,ny=NY,dx=DX,fields=list(FIELDS),scales=SCALES,missing=MISSING,
                      requested_horizon=max(steps),frames=entries)
        tmp=args.out/"manifest.tmp"
        tmp.write_text(json.dumps(manifest,ensure_ascii=False),encoding="utf-8")
        tmp.replace(args.out/"manifest.json")
    except Exception:
        import shutil
        shutil.rmtree(out)
        raise
if __name__=="__main__": main()
