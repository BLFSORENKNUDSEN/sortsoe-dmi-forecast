"""Publish only a complete IFS forecast to an independent data branch."""
import json
from datetime import datetime
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from modelcenter import publish
from ifs import generate as g
publish.BRANCH="refs/heads/ifs-data"
original_validate=publish.validate
def validate(root,complete=True):
    m=json.loads((root/"manifest.json").read_text())
    if m["source"]!="ECMWF IFS 0.25°":raise ValueError("Wrong model")
    run=datetime.fromisoformat(m["run_utc"])
    publish.STEPS=g.steps_for(run)
    if m["requested_horizon"]!=publish.STEPS[-1]:raise ValueError("Wrong IFS forecast horizon")
    return original_validate(root,complete)
publish.validate=validate
if __name__=="__main__":publish.main()
