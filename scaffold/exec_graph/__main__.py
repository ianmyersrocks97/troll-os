"""python -m scaffold.exec_graph run GRAPH.json --folder DIR [--set petal_count=9] [--pin-skill skill.daedalus.rose --name "3D Rose" --say "make a rose"]
python -m scaffold.exec_graph say "make a 3d rose" --folder DIR [--set petal_color=#2040C8]     (skill only, no model)
python -m scaffold.exec_graph run scaffold/exec_graph/examples/god.json --folder DIR    (a new god; stops until somebody has looked at the pictures,
then: run DIR/graph.json --folder DIR --set seen=CODE)"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from scaffold.exec_graph import god_driver
from scaffold.exec_graph.blender_driver import Blender
from scaffold.exec_graph.graph import Skills, receipt, run, set_param, write_json

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P1"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="exec_graph", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("action", choices=("run", "say"))
    p.add_argument("what")
    p.add_argument("--folder", required=True, type=Path)
    p.add_argument("--skills", type=Path, default=Path(".hive/skills"))
    p.add_argument("--set", action="append", default=[], metavar="NAME=VALUE")
    p.add_argument("--pin-skill")
    p.add_argument("--name")
    p.add_argument("--say", action="append", default=[])
    a = p.parse_args(argv)
    with Blender() as blender:
        drivers = {"blender-headless-mcp": blender.driver(), "pantheon-3d": god_driver.driver()}
        skills = Skills(a.skills, drivers)
        a.folder.mkdir(parents=True, exist_ok=True)
        saved = a.folder.resolve() / "graph.json"
        if a.action == "say":
            graph = skills.match(a.what)
            if graph is None:
                print("No skill matches; this one needs the model.")
                return 2
            graph = skills.start(graph, saved.parent, {})
        else:
            graph = json.loads(Path(a.what).read_text(encoding="utf-8"))
            graph["agent"]["sandbox_root"] = str(saved.parent)
        for item in a.set:
            key, _, text = item.partition("=")
            kind = graph["parameters"].get(key, {}).get("type")
            set_param(graph, key, json.loads(text) if kind in ("integer", "number", "boolean") else text)
        try:
            run(graph, drivers, save=lambda g: write_json(saved, g))
        finally:
            r = receipt(graph)
            print(r["summary"] if r["status"] in ("completed", "crystallized") else f"Not finished ({r['status']}).")
            for i, s in enumerate(r["steps"], 1):
                print(f"{i}. {s['text']}\n   {s['command']}  {s['status']}{': ' + s['error'] if s['error'] else ''}")
        if a.pin_skill:
            skills.crystallize(graph, a.pin_skill, a.name or a.pin_skill, a.say)
            print(f"Saved as {a.pin_skill}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, RuntimeError) as exc:
        sys.exit(f"{exc}")
