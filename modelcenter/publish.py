"""Atomically publish a validated GFS generation to its dedicated Git branch."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import os

if __package__:
    from .generate import STEPS, FIELDS, NX, NY, SCALES, MISSING
else:
    from generate import STEPS, FIELDS, NX, NY, SCALES, MISSING

BRANCH = "refs/heads/modelcenter-data"
GEN = re.compile(r"\d{10}_\d{14}")
def validate(root, complete=True):
    m=json.loads((root/"manifest.json").read_text())
    frames=m["frames"]
    assert m["version"]==1 and m["nx"]==NX and m["ny"]==NY
    assert m["fields"]==list(FIELDS) and m["scales"]==SCALES and m["missing"]==MISSING
    assert frames and (not complete or [f["step_hours"] for f in frames]==list(STEPS)), "Incomplete forecast: preserving published data"
    tags=set()
    for f in frames:
        p=Path(f["file"])
        assert len(p.parts)==2 and GEN.fullmatch(p.parts[0]) and p.name==f"f{f['step_hours']:03d}.bin"
        assert (root/p).stat().st_size==NX*NY*len(FIELDS)*2
        tags.add(p.parts[0])
    assert len(tags)==1
    return m, tags.pop()

def git(*args, env=None, capture=True):
    return subprocess.run(["git",*args],check=True,text=True,capture_output=capture,env=env).stdout.strip() if capture else subprocess.run(["git",*args],check=True,env=env)
def main():
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("data",type=Path)
    parser.add_argument("--remote",default="origin")
    args=parser.parse_args()
    source=args.data.resolve()
    manifest,tag=validate(source)
    raw=git("ls-remote",args.remote,BRANCH)
    old=raw.split()[0] if raw else ""
    with tempfile.TemporaryDirectory(prefix="modelcenter-publish-") as tmp:
        tmp=Path(tmp); publish=tmp/"publish";publish.mkdir()
        shutil.copytree(source/tag,publish/tag);shutil.copy2(source/"manifest.json",publish/"manifest.json")
        if old:
            git("fetch","--depth=1",args.remote,BRANCH,capture=False)
            old_m=json.loads(git("show",old+":manifest.json"))
            if old_m["run_utc"]>=manifest["run_utc"]:
                print("Published cycle is already current or newer; retaining it.")
                return
            previous=Path(old_m["frames"][0]["file"]).parts[0]
            if GEN.fullmatch(previous) and previous!=tag:
                # Keep the immediately previous generation for users who opened the old manifest.
                archive=subprocess.Popen(["git","archive",old,previous],stdout=subprocess.PIPE)
                try: subprocess.run(["tar","-xf","-","-C",str(publish)],stdin=archive.stdout,check=True)
                finally: archive.stdout.close()
                if archive.wait()!=0: raise RuntimeError("Could not retain previous generation")
        env=dict(os.environ,GIT_INDEX_FILE=str(tmp/"index"))
        git("read-tree","--empty",env=env)
        git("--work-tree="+str(publish),"add","--all","--",".",env=env)
        tree=git("write-tree",env=env)
        env.update(GIT_AUTHOR_NAME="github-actions[bot]",GIT_AUTHOR_EMAIL="41898282+github-actions[bot]@users.noreply.github.com",GIT_COMMITTER_NAME="github-actions[bot]",GIT_COMMITTER_EMAIL="41898282+github-actions[bot]@users.noreply.github.com")
        commit=git("commit-tree",tree,"-m","Publish GFS modelcenter "+manifest["run_utc"],env=env)
        git("push","--force-with-lease="+BRANCH+":"+old,args.remote,commit+":"+BRANCH,capture=False)
        print("Published",manifest["run_utc"],"with",len(manifest["frames"]),"frames to",BRANCH)
if __name__=="__main__":main()
