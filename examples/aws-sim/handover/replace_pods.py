"""The valve: a pod for each one a short Deployment wants and has not got, each keyed by the Deployment's version as
seen, so a run on the same sight asks for the same pods (made once); then the Deployment is given back until news."""
import json, os, subprocess, sys

d = json.load(sys.stdin)["item"]["fields"]
for i in range(d["desired"] - d["live"]):
    key = f"{d['name']}@{d['version']}#{i}"
    subprocess.run(f'{os.environ["ERGOSTAT_CMD"]} act create-pod --arg deployment={d["name"]} --arg key={key} '
                   f'--key {key}', shell=True, check=True)
print(json.dumps({"event": "replicaset.synced", "data": {"wanted": d["desired"], "live": d["live"],
                                                         "asked": max(0, d["desired"] - d["live"])}}))
print(json.dumps({"nack": {"why": "waiting for the pod", "after": "3m", "count": False, "news": True}}))
