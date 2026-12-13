"""Unload then reload Nanbeige through the gateway while sampling VRAM (0.5 s). Own requests only."""
import json, subprocess, sys, time, urllib.request
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE)]
import gwenv, hive_wincred, measure_s003 as m  # noqa: E401

EV = gwenv.ROOT / "evidence" / "s0-03-builder"
stamp = time.time_ns()
csv = EV / f"vram-load-{stamp}.csv"
smi = subprocess.Popen(["nvidia-smi", "--query-gpu=timestamp,memory.used", "--format=csv,noheader,nounits", "-lms", "500"],
                       stdout=csv.open("xb"), stderr=subprocess.DEVNULL, env=m.host_env())
marks = []
try:
    time.sleep(2); marks.append(("baseline_both_resident", time.time()))
    urllib.request.urlopen("http://127.0.0.1:8080/unload", timeout=60).read()   # llama-swap: own child only
    marks.append(("unloaded_nanbeige", time.time())); time.sleep(4)
    r = m.chat("http://127.0.0.1:4000/v1", "local-second", hive_wincred.read(gwenv.CRED_TARGET))
    marks.append(("reloaded_and_answered", time.time())); time.sleep(3)
finally:
    smi.terminate()
rows = [l.split(", ") for l in csv.read_text().splitlines() if "," in l]
v = [int(x[1]) for x in rows]
out = EV / f"load-vram-{stamp}.json"
out.write_text(json.dumps({"csv": str(csv), "marks": marks, "min_mib": min(v), "max_mib": max(v), "final_mib": v[-1],
                           "reload_request": r}, indent=2))
print(out, min(v), max(v), v[-1])
