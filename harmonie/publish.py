"""Publish only a complete DMI pilot generation, using the existing isolated branch mechanism."""
import sys
import json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from modelcenter import publish
from harmonie import generate as g
publish.BRANCH="refs/heads/harmonie-data"
publish.STEPS=g.STEPS
publish.FIELDS=g.FIELDS
publish.NX=g.NX
publish.NY=g.NY
publish.SCALES=g.SCALES
publish.MISSING=g.MISSING
original_validate=publish.validate
def validate(root,complete=True):
    m,tag=original_validate(root,complete)
    if m["source"]!="DMI HARMONIE DINI":raise ValueError("Wrong model")
    return m,tag
publish.validate=validate
if __name__=="__main__":publish.main()
