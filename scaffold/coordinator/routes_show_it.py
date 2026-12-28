"""What Troll OS shows about improving itself: the Model Scout, the work map and the stage of each area. Every route only reads."""
from __future__ import annotations

from typing import Any, Callable

from fastapi import APIRouter, HTTPException, Request

from scaffold.capabilities import work_graph
from scaffold.capabilities.core import Blocked
from scaffold.learning.self_tune import CUTOFF, JOB_ORDER, _run_check

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
_ABILITIES = {tool.number: tool for tool in work_graph.TOOLS}


def _ask(number: int, name: str, **data: Any) -> dict:
    """One finished work-graph ability, with its own independent check."""
    tool = _ABILITIES[number]
    return _run_check(tool.run, tool.verify, data, name + ".json")


def work_map(tasks: list[dict], changed: str | None = None) -> dict[str, Any]:
    """HIVE-621 to 625 on the jobs of one project that are not done."""
    left = {t["id"]: t for t in tasks if t["status"] != "done"}
    out = {"done": len(tasks) - len(left), "next": [], "doing": [], "blocked": [], "order": [], "hidden": 0, "path": None,
           "path_note": "", "circle": "", "changed": None, "affected": None}
    if not left:
        return out
    graph = {"jobs": [{"id": i, "depends": [d for d in t["depends_on"] if d in left]} for i, t in left.items()]}

    def job(i):
        return {"id": i, "title": left[i]["title"]}

    start = _ask(621, "work-cycle", graph=graph)
    if start["cycle"]:
        out["circle"] = "These jobs wait on each other in a circle: " + ", ".join(left[e["first"]]["title"] for e in start["cycle"]) + "."
        return out
    arrows = _ask(625, "work-map", graph=graph)
    known = {t["id"] for t in tasks}   # a job that waits for one that is gone cannot be called ready
    waits = {i: ["a job that is no longer in this plan"] for i, t in left.items() if set(t["depends_on"]) - known}
    for before, after in arrows["shown"]:
        waits.setdefault(after, []).append(left[before]["title"])
    for i, t in left.items():
        if i in waits or t["status"] == "blocked":
            out["blocked"].append({**job(i), "waits_for": waits.get(i, []), "by_you": t["status"] == "blocked"})
        else:
            out["doing" if t["status"] == "doing" else "next"].append(job(i))
    out["order"] = [[job(i) for i in batch] for batch in _ask(622, "work-batches", graph=graph)["batches"]]
    out["hidden"] = len(arrows["hidden"])
    try:
        out["path"] = [left[i]["title"] for i in _ask(623, "work-critical-path", graph=graph)["chain"]]
    except Blocked:   # its own words list ids; the planner keeps no minutes, and none are guessed
        out["path_note"] = "The longest chain is not shown: your plan holds no measured minutes, and none are guessed."
    if changed is not None:
        if changed not in left:
            raise KeyError(changed)
        out["changed"] = job(changed)
        out["affected"] = [{**job(a["job"]), "because_of": left[a["because_of"]]["title"]}
                           for a in _ask(624, "work-impact", graph=graph, changed=[changed])["affected"]]
    return out


def build_router(scout: Any, tuner: Any, open_projects: Callable[[], list[dict]],
                 require_owner: Callable[[Request], None]) -> APIRouter:
    router = APIRouter(prefix="/api/show")

    @router.get("/scout")
    def show_scout(request: Request):
        require_owner(request)
        return {"ok": True, **scout.status()}

    @router.get("/work-map")
    def show_work(request: Request, project: str | None = None, changed: str | None = None):
        require_owner(request)
        found = open_projects()
        out = {"ok": True, "projects": [{"id": p["id"], "name": p["name"]} for p in found], "project": None}
        if not found:
            return out
        chosen = next((p for p in found if p["id"] == (project or found[0]["id"])), None)
        if chosen is None:
            raise HTTPException(404, "That project is no longer there.")
        try:
            return {**out, "project": chosen["id"], **work_map(chosen["tasks"], changed)}
        except KeyError:
            raise HTTPException(404, "That job is done or no longer there.") from None
        except Blocked as exc:
            raise HTTPException(409, str(exc)) from None

    @router.get("/stages")
    def show_stages(request: Request):
        """Only areas with something real to show. An area without data is left out, never guessed."""
        require_owner(request)
        stages = [("jobs", "Order of waiting jobs", tuner.stage(JOB_ORDER)),
                  ("router", "When to answer on this PC", tuner.stage(CUTOFF)),
                  ("scout", "Model Scout", scout.stage()),
                  ("code", "Tools that keep failing", "Suggest" if tuner.status()["proposals"] else None)]
        return {"ok": True, "stages": [{"area": a, "title": t, "stage": s} for a, t, s in stages if s]}

    return router
