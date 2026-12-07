"""Print one line per environment/backend from run.py's summary.json files.

Usage: table.py <results dir>
"""
import json
import os
import sys

results = sys.argv[1]
for env in sorted(os.listdir(results)):
    path = os.path.join(results, env, "summary.json")
    if not os.path.isfile(path):
        continue
    with open(path) as fh:
        summary = json.load(fh)
    for backend, data in summary["backends"].items():
        shots = data.get("shots", {})
        ok = sum(1 for v in shots.values() if v["ok"])
        info = data["info"]
        print("{:15s} {:11s} start={} shots={}/{} fps={} | {} | {}".format(
            env, backend, data.get("first_frame_median_s"), ok, len(shots),
            data.get("fps"), info.get("renderer"), info.get("version")))
