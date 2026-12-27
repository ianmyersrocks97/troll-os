"""No server choice, service launch, remote fallback, or unreviewed input programs."""
from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

from . import big_model, vram_swap
from .creator_worker import Refusal, _roster, local_model
from .inference_host import BIG, EMBEDDER

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"


def _embed(data,root):
    from hive import roster
    from . import gwenv
    entry = roster.entry(EMBEDDER)
    if entry["endpoint"].rstrip("/") != "http://127.0.0.1:1234/v1":
        raise Refusal("approval")
    pin={"path":entry["file"],"size_bytes":entry["bytes"],"sha256":entry["sha256"]}
    try:
        big_model._verify_pack(pin,gwenv.GW/"checked"/"nomic.json")
    except (big_model.Refused,OSError):
        raise Refusal("pin") from None
    passages=["search_query: "+data["query"]] + ["search_document: "+s for s in data["documents"]]
    if not 3<=len(passages)<=9 or any(len(t)>1030 for t in passages):
        raise Refusal("input")
    # Load a distinct CPU-only identifier beside the user's normal language model.
    # Never evict, reload, or change TTL on an existing model.
    with vram_swap.tenant_lock():
        vram_swap._check_lanes()
        with local_model(EMBEDDER, context=2048, cpu=True) as identifier:
            vectors=[]
            for passage in passages:
                if (root/"cancel").exists():
                    raise Refusal("timeout")
                reply=big_model._http_json("http://127.0.0.1:1234/v1/embeddings",{"model":identifier,"input":passage},120)
                vector=reply["data"][0]["embedding"]
                if not (64<=len(vector)<=8192 and all(math.isfinite(v) for v in vector) and math.hypot(*vector)>0):
                    raise Refusal("invalid")
                vectors.append(vector)
    def cosine(a,b):
        return sum(x*y for x,y in zip(a,b))/(math.hypot(*a)*math.hypot(*b))
    scores=[cosine(vectors[0],row) for row in vectors[1:]]
    return {"model":EMBEDDER,"dimensions":len(vectors[0]),"vectors":vectors,
            "ranking":sorted(range(len(scores)),key=scores.__getitem__,reverse=True)}


def _large(data,swap):
    # A simple text grant cannot evict the desktop model or borrow another
    # process's allocated session. Accept only a healthy hand-started lane.
    tool,lane,pack=big_model.declaration()
    with vram_swap.tenant_lock():
        vram_swap._check_priority()
        if (not big_model._state_path(tool).is_file() or swap.running() or pack["status"]!=big_model.ADMITTED
                or not isinstance(data["prompt"],str) or not 0<len(data["prompt"])<=1400):
            raise Refusal("large")
        state=big_model.status()
        if not (state["started"] and state["healthy"] and state["pids"] and not state["owner"]):
            raise Refusal("large")
        big_model.preflight(tool,lane,pack)
        router=big_model.router()
        then=time.monotonic()
        reply = router._post_once(router.endpoint+"/chat/completions",
                                  router._build_local_body(data["prompt"],lane["model_id"],
                                                           {"max_tokens":128,"temperature":0}))
        answer=reply["choices"][0]["message"]["content"].strip()
        if not answer:
            raise Refusal("invalid")
        return {"model":BIG,"answer":answer,"elapsed_s":round(time.monotonic()-then,3),
                "context":lane["context_tokens"],"resident_processes":len(state["pids"])}


def main(root):
    try:
        doc=json.loads((root/"request.json").read_bytes())
        engine=doc["engine"]
        if engine not in (EMBEDDER,BIG):
            raise Refusal("approval")
        swap=_roster(engine)
        result=_embed(doc["input"],root) if engine==EMBEDDER else _large(doc["input"],swap)
        with (root/"result.json").open("x",encoding="utf-8") as out:
            json.dump(result,out,allow_nan=False)
        return 0
    except Refusal as e:
        reason=str(e)
    except vram_swap.GpuBusy:
        reason="busy"
    except (ImportError,FileNotFoundError):
        reason="unavailable"
    except Exception:
        reason="run"
    (root/"failure").write_text(reason,encoding="ascii")
    return 1


if __name__=="__main__":
    sys.exit(main(Path(sys.argv[1]).resolve(strict=True)))
