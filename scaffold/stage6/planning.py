"""Ranks 19-22: offline meal/pantry planner, honest MOM catalog adapter, .ics day planning, project DAG."""
from __future__ import annotations

import copy
import json
import os
import re
import secrets
import sqlite3
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from pathlib import Path

from . import check_path_text, confine, UnsafePathError, _is_link

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")

# ---------------------------------------------------------------- Rank 19
# Per-serving ingredient quantities and costs (USD). Offline, built in.
RECIPES = {
    "lentil-soup": {"name": "Lentil soup", "prep_min": 35, "tags": ["vegan", "vegetarian"], "allergens": [],
                    "ingredients": {"lentils_g": (90, 0.004), "carrot": (0.5, 0.30), "onion": (0.3, 0.40)}},
    "veg-stir-fry": {"name": "Veg stir fry", "prep_min": 20, "tags": ["vegan", "vegetarian"], "allergens": ["soy"],
                     "ingredients": {"rice_g": (80, 0.003), "tofu_g": (100, 0.008), "broccoli": (0.3, 0.90)}},
    "bean-tacos": {"name": "Bean tacos", "prep_min": 15, "tags": ["vegetarian"], "allergens": ["dairy", "gluten"],
                   "ingredients": {"tortilla": (2, 0.20), "beans_g": (120, 0.003), "cheese_g": (30, 0.012)}},
    "pasta-tomato": {"name": "Pasta pomodoro", "prep_min": 20, "tags": ["vegan", "vegetarian"], "allergens": ["gluten"],
                     "ingredients": {"pasta_g": (100, 0.003), "tomato_can": (0.5, 1.00), "onion": (0.2, 0.40)}},
    "chicken-rice": {"name": "Chicken and rice", "prep_min": 40, "tags": [], "allergens": [],
                     "ingredients": {"chicken_g": (150, 0.011), "rice_g": (80, 0.003), "carrot": (0.5, 0.30)}},
    "egg-fried-rice": {"name": "Egg fried rice", "prep_min": 15, "tags": ["vegetarian"], "allergens": ["egg", "soy"],
                       "ingredients": {"rice_g": (90, 0.003), "egg": (2, 0.30), "peas_g": (50, 0.004)}},
    "salmon-potato": {"name": "Salmon and potatoes", "prep_min": 30, "tags": [], "allergens": ["fish"],
                      "ingredients": {"salmon_g": (130, 0.025), "potato": (1.5, 0.35)}},
    "peanut-noodles": {"name": "Peanut noodles", "prep_min": 20, "tags": ["vegan", "vegetarian"],
                       "allergens": ["nuts", "gluten", "soy"],
                       "ingredients": {"noodles_g": (100, 0.004), "peanut_butter_g": (30, 0.010), "carrot": (0.5, 0.30)}},
    "chickpea-curry": {"name": "Chickpea curry", "prep_min": 30, "tags": ["vegan", "vegetarian"], "allergens": [],
                       "ingredients": {"chickpeas_g": (120, 0.004), "tomato_can": (0.3, 1.00), "rice_g": (80, 0.003)}},
    "potato-omelette": {"name": "Potato omelette", "prep_min": 25, "tags": ["vegetarian"], "allergens": ["egg"],
                        "ingredients": {"egg": (2, 0.30), "potato": (1, 0.35), "onion": (0.3, 0.40)}},
}


def _recipe_ok(rid, exclusions, max_prep):
    r = RECIPES[rid]
    ex = set(exclusions)
    if r["prep_min"] > max_prep or ex & set(r["allergens"]):
        return False
    for diet in ("vegan", "vegetarian"):
        if diet in ex and diet not in r["tags"]:
            return False
    return True


def _recipe_cost(rid, n):
    return sum(q * c for q, c in RECIPES[rid]["ingredients"].values()) * n


class MealPlanner:
    def __init__(self, state_dir):
        self.path = confine(state_dir, "meal_plans.json")
        self._plans = json.loads(self.path.read_text("utf-8")) if self.path.exists() else {}

    def _save(self):
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(self._plans, indent=1), "utf-8")
        os.replace(tmp, self.path)

    @staticmethod
    def catalog():
        return copy.deepcopy(RECIPES)

    @staticmethod
    def _derive(plan):
        """Recompute cost, shopping list (minus pantry) and prep schedule from plan['days']."""
        n = plan["household_size"]
        need = defaultdict(float)
        cost = 0.0
        for rid in plan["days"].values():
            for item, (q, c) in RECIPES[rid]["ingredients"].items():
                need[item] += q * n
            cost += _recipe_cost(rid, n)
        unit_cost = {i: c for r in RECIPES.values() for i, (q, c) in r["ingredients"].items()}
        shopping, buy_cost = {}, 0.0
        for item, qty in sorted(need.items()):
            left = round(qty - plan["pantry"].get(item, 0), 3)
            if left > 0:
                shopping[item] = left
                buy_cost += left * unit_cost[item]
        plan["total_cost_usd"] = round(cost, 2)
        plan["shopping_cost_usd"] = round(buy_cost, 2)
        plan["shopping_list"] = shopping
        plan["prep_schedule"] = [{"day": d, "recipe_id": plan["days"][d],
                                  "prep_min": RECIPES[plan["days"][d]]["prep_min"]} for d in DAYS]
        plan["prep_total_min"] = sum(b["prep_min"] for b in plan["prep_schedule"])
        if plan["shopping_cost_usd"] > plan["budget_usd"]:
            raise ValueError(f"over budget: ${plan['shopping_cost_usd']} > ${plan['budget_usd']}")
        return plan

    def plan_week(self, household_size, budget_usd, max_prep_min=60, pantry=None, dietary_exclusions=()):
        if not (isinstance(household_size, int) and 1 <= household_size <= 20):
            raise ValueError("household_size must be 1..20")
        if not (isinstance(budget_usd, (int, float)) and budget_usd > 0):
            raise ValueError("budget_usd must be positive")
        pantry = {k: float(v) for k, v in (pantry or {}).items()}
        ok = sorted((r for r in RECIPES if _recipe_ok(r, dietary_exclusions, max_prep_min)),
                    key=lambda r: (_recipe_cost(r, household_size), r))
        if not ok:
            raise ValueError("no recipe satisfies the constraints")
        # ponytail: greedy cheapest-first rotation; swap a solver in if budgets get tight.
        days = {d: ok[i % len(ok)] for i, d in enumerate(DAYS)}
        plan = {"id": "mp_" + secrets.token_hex(5), "household_size": household_size,
                "budget_usd": float(budget_usd), "max_prep_min": max_prep_min, "pantry": pantry,
                "dietary_exclusions": sorted(dietary_exclusions), "days": days}
        self._derive(plan)
        self._plans[plan["id"]] = plan
        self._save()
        return copy.deepcopy(plan)

    def get_plan(self, plan_id):
        return copy.deepcopy(self._plans[plan_id])

    def swap_meal(self, plan_id, day, new_recipe_id):
        """Atomic: the stored plan changes only if the full recalculation succeeds."""
        plan = copy.deepcopy(self._plans[plan_id])
        if day not in DAYS:
            raise ValueError(f"bad day {day!r}")
        if new_recipe_id not in RECIPES:
            raise KeyError(new_recipe_id)
        if not _recipe_ok(new_recipe_id, plan["dietary_exclusions"], plan["max_prep_min"]):
            raise ValueError(f"{new_recipe_id} violates the plan's diet/allergy/prep limits")
        plan["days"][day] = new_recipe_id
        self._derive(plan)
        self._plans[plan_id] = plan
        self._save()
        return copy.deepcopy(plan)


# ---------------------------------------------------------------- Rank 20
class MomResourceCatalog:
    BLOCKED = "BLOCKED: needs MOM Inc resource catalog (Sources E / E9)"
    END = "End of resources."
    MAX_BYTES = 2 * 1024 * 1024

    def __init__(self, catalog_path=None):
        self._items = None
        if catalog_path is None:
            return
        check_path_text(catalog_path)
        p = Path(catalog_path)
        if any(q.exists() and _is_link(q) for q in [p, *p.parents]):
            raise UnsafePathError(f"symlink refused: {p}")
        if p.suffix.lower() != ".json":
            raise UnsafePathError("catalog must be a local .json file")
        if not p.is_file():
            return  # absent: stay honestly unattached
        if p.stat().st_size > self.MAX_BYTES:
            raise ValueError("catalog too large")
        data = json.loads(p.read_text("utf-8"))
        rows = data.get("items") if isinstance(data, dict) else data
        if not isinstance(rows, list):
            raise ValueError("catalog must be a list or {items: [...]}")
        # Only keep entries that carry a real source and date; never invent them.
        self._items = [
            {k: r[k] for k in ("id", "title", "category", "summary", "source", "date") if k in r}
            for r in rows
            if isinstance(r, dict) and isinstance(r.get("title"), str)
            and isinstance(r.get("source"), str) and r["source"].strip()
            and isinstance(r.get("date"), str) and re.match(r"^\d{4}-\d{2}-\d{2}$", r["date"])
        ]

    @property
    def attached(self):
        return self._items is not None

    def browse(self, query="", category=None) -> dict:
        if self._items is None:
            return {"catalog_attached": False, "status": self.BLOCKED, "items": [], "end_marker": self.END}
        q = (query or "").lower()
        hits = [dict(r) for r in self._items
                if (not category or r.get("category") == category)
                and (not q or q in (r.get("title", "") + " " + r.get("summary", "")).lower())]
        return {"catalog_attached": True, "status": "OK", "items": hits, "end_marker": self.END}


# ---------------------------------------------------------------- Rank 21
_MAX_ICS = 1024 * 1024
_MAX_EVENTS = 5000


def _ics_unescape(s):
    return re.sub(r"\\([\\;,nN])", lambda m: "\n" if m.group(1) in "nN" else m.group(1), s)


def _ics_escape(s):
    return (
        str(s)
        .replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\r", "\\n")
        .replace("\n", "\\n")
    )


def _fold(line):
    b = line.encode("utf-8")
    if len(b) <= 75:
        return line
    out, cur = [], ""
    for ch in line:
        limit = 75 if not out else 74
        if len((cur + ch).encode("utf-8")) > limit:
            out.append(cur)
            cur = ch
        else:
            cur += ch
    out.append(cur)
    return "\r\n ".join(out)


def _parse_dt(value, params):
    if "VALUE=DATE" in params or re.fullmatch(r"\d{8}", value):
        return datetime.strptime(value, "%Y%m%d")
    m = re.fullmatch(r"(\d{8}T\d{6})(Z?)", value)
    if not m:
        raise ValueError(f"malformed date-time {value!r}")
    return datetime.strptime(m.group(1), "%Y%m%dT%H%M%S")  # floating/local; Z kept naive


def _hm(s):
    h, m = s.split(":")
    return time(int(h), int(m))


class DailyPlanner:
    END = "End of day plan."
    FOCUS_MIN = {"low": 25, "medium": 45, "high": 90}
    MAX_HIGH_EFFORT = {"low": 1, "medium": 2, "high": 4}

    @staticmethod
    def parse_ics(text: str) -> list:
        if not isinstance(text, str):
            raise ValueError("ics must be text")
        if len(text.encode("utf-8")) > _MAX_ICS:
            raise ValueError("ics too large")
        raw = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        lines = []
        for ln in raw:
            if ln[:1] in (" ", "\t") and lines:
                lines[-1] += ln[1:]
            elif ln:
                lines.append(ln)
        if not lines or lines[0].upper() != "BEGIN:VCALENDAR" or lines[-1].upper() != "END:VCALENDAR":
            raise ValueError("not a VCALENDAR")
        events, cur, depth, vevent_depth = [], None, 0, 0
        for ln in lines[1:-1]:
            if ":" not in ln:
                raise ValueError(f"malformed line {ln[:40]!r}")
            head, value = ln.split(":", 1)
            name, *params = head.upper().split(";")
            if name == "BEGIN":
                depth += 1
                if cur is not None:
                    if value.upper() == "VEVENT":
                        raise ValueError("nested VEVENT")
                    vevent_depth += 1
                elif value.upper() == "VEVENT":
                    cur = {}
                    vevent_depth = 1
                continue
            if name == "END":
                depth -= 1
                if depth < 0:
                    raise ValueError("unbalanced END")
                if cur is not None:
                    vevent_depth -= 1
                if value.upper() == "VEVENT":
                    if cur is None or vevent_depth != 0:
                        raise ValueError("unbalanced VEVENT")
                    if "start" not in cur:
                        raise ValueError("VEVENT missing DTSTART")
                    cur.setdefault("end", cur["start"] + timedelta(hours=1))
                    if cur["end"] < cur["start"]:
                        raise ValueError("DTEND before DTSTART")
                    cur.setdefault("summary", "")
                    events.append(cur)
                    if len(events) > _MAX_EVENTS:
                        raise ValueError("too many events")
                    cur = None
                continue
            if cur is None or vevent_depth != 1:
                continue
            if name == "DTSTART":
                cur["start"] = _parse_dt(value, params)
            elif name == "DTEND":
                cur["end"] = _parse_dt(value, params)
            elif name in ("SUMMARY", "DESCRIPTION", "LOCATION", "UID"):
                cur[name.lower()] = _ics_unescape(value)
        if depth != 0 or cur is not None or vevent_depth != 0:
            raise ValueError("unbalanced BEGIN/END")
        return events

    @staticmethod
    def export_ics(events) -> str:
        out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//hexGenieOS//stage6//EN"]
        stamp = "19700101T000000Z"
        for i, e in enumerate(events):
            out += ["BEGIN:VEVENT",
                    f"UID:{_ics_escape(e.get('uid') or f'stage6-{i}@hexgenie.local')}",
                    f"DTSTAMP:{stamp}",
                    f"DTSTART:{e['start']:%Y%m%dT%H%M%S}",
                    f"DTEND:{e['end']:%Y%m%dT%H%M%S}",
                    f"SUMMARY:{_ics_escape(e.get('summary', ''))}"]
            for k in ("description", "location"):
                if e.get(k):
                    out.append(f"{k.upper()}:{_ics_escape(e[k])}")
            out.append("END:VEVENT")
        out.append("END:VCALENDAR")
        return "\r\n".join(_fold(l) for l in out) + "\r\n"

    def build_daily_plan(self, events, reminders=(), energy_level="medium", boundaries=None, day=None) -> dict:
        if energy_level not in self.FOCUS_MIN:
            raise ValueError("energy_level must be low|medium|high")
        b = boundaries or {}
        day = day or (min(e["start"] for e in events).date() if events else date.today())
        ws = datetime.combine(day, _hm(b.get("work_start", "09:00")))
        we = datetime.combine(day, _hm(b.get("work_end", "17:00")))
        quiet = []
        if b.get("quiet_hours"):
            qs, qe = (_hm(x) for x in b["quiet_hours"].split("-"))
            s, e = datetime.combine(day, qs), datetime.combine(day, qe)
            quiet = [(s, e)] if s < e else [(datetime.combine(day, time(0)), e),
                                            (s, datetime.combine(day + timedelta(days=1), time(0)))]
        busy = sorted([(e["start"], e["end"]) for e in events if e["start"].date() == day] + quiet)
        blocks = [{"kind": "event", "title": e.get("summary", ""), "start": e["start"], "end": e["end"],
                   "in_quiet_hours": any(e["start"] < qe and e["end"] > qs for qs, qe in quiet)}
                  for e in events if e["start"].date() == day]
        # Free gaps inside the work window.
        gaps, cursor = [], ws
        for s, e in busy:
            if s > cursor:
                gaps.append([cursor, min(s, we)])
            cursor = max(cursor, e)
        if cursor < we:
            gaps.append([cursor, we])
        gaps = [g for g in gaps if g[1] > g[0]]
        focus = timedelta(minutes=self.FOCUS_MIN[energy_level])
        high_left = self.MAX_HIGH_EFFORT[energy_level]
        # High-effort first when energy is high, low-effort first when energy is low.
        order = sorted(reminders, key=lambda r: (r.get("effort") == "high") == (energy_level == "low"))
        unscheduled = []
        for r in order:
            need = min(timedelta(minutes=int(r.get("minutes", 15))), focus)
            if r.get("effort") == "high":
                if high_left == 0:
                    unscheduled.append({"title": r["title"], "reason": "energy budget"})
                    continue
            slot = next((g for g in gaps if g[1] - g[0] >= need), None)
            if slot is None:
                unscheduled.append({"title": r["title"], "reason": "no free time"})
                continue
            if r.get("effort") == "high":
                high_left -= 1
            blocks.append({"kind": "task", "title": r["title"], "start": slot[0], "end": slot[0] + need,
                           "in_quiet_hours": False})
            slot[0] += need + timedelta(minutes=5)  # breather
        for s, e in quiet:
            blocks.append({"kind": "quiet", "title": "Quiet hours", "start": s, "end": e, "in_quiet_hours": True})
        blocks.sort(key=lambda x: (x["start"], x["kind"]))
        return {"day": day.isoformat(), "energy_level": energy_level, "blocks": blocks,
                "unscheduled": unscheduled, "end_marker": self.END}


# ---------------------------------------------------------------- Rank 22
class ProjectPlanner:
    STATUSES = ("todo", "doing", "done", "blocked")

    def __init__(self, state_dir):
        self._db = sqlite3.connect(confine(state_dir, "projects.sqlite"), check_same_thread=False)
        self._db.executescript(
            """
            CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY, name TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS milestones(id TEXT PRIMARY KEY, project_id TEXT NOT NULL, name TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, project_id TEXT NOT NULL, milestone_id TEXT,
              title TEXT NOT NULL, status TEXT NOT NULL, deliverables TEXT NOT NULL, seq INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS deps(task_id TEXT NOT NULL, depends_on TEXT NOT NULL,
              PRIMARY KEY(task_id, depends_on));
            """
        )
        self._db.commit()

    def close(self):
        self._db.close()

    def _new(self, prefix):
        return f"{prefix}_{secrets.token_hex(5)}"

    def create_project(self, name):
        pid = self._new("prj")
        self._db.execute("INSERT INTO projects VALUES(?,?)", (pid, name))
        self._db.commit()
        return pid

    def add_milestone(self, project_id, name):
        self._project(project_id)
        mid = self._new("ms")
        self._db.execute("INSERT INTO milestones VALUES(?,?,?)", (mid, project_id, name))
        self._db.commit()
        return mid

    def _project(self, pid):
        if not self._db.execute("SELECT 1 FROM projects WHERE id=?", (pid,)).fetchone():
            raise KeyError(pid)

    def _deps(self, project_id):
        g = defaultdict(set)
        for t, d in self._db.execute(
            "SELECT d.task_id, d.depends_on FROM deps d JOIN tasks t ON t.id=d.task_id WHERE t.project_id=?",
            (project_id,),
        ):
            g[t].add(d)
        return g

    def _reaches(self, g, start, target):
        stack, seen = [start], set()
        while stack:
            n = stack.pop()
            if n == target:
                return True
            if n not in seen:
                seen.add(n)
                stack.extend(g.get(n, ()))
        return False

    def add_task(self, project_id, title, milestone_id=None, depends_on=(), deliverables=()):
        self._project(project_id)
        if milestone_id and not self._db.execute(
            "SELECT 1 FROM milestones WHERE id=? AND project_id=?", (milestone_id, project_id)
        ).fetchone():
            raise KeyError(milestone_id)
        tid = self._new("t")
        seq = self._db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
        self._db.execute("INSERT INTO tasks VALUES(?,?,?,?,?,?,?)",
                         (tid, project_id, milestone_id, title, "todo", json.dumps(list(deliverables)), seq))
        try:
            for d in depends_on:
                self.add_dependency(tid, d, _commit=False)
        except Exception:
            self._db.rollback()
            raise
        self._db.commit()
        return tid

    def add_dependency(self, task_id, depends_on, _commit=True):
        pt = self._task(task_id)["project_id"]
        if self._task(depends_on)["project_id"] != pt:
            raise ValueError("dependencies must stay within one project")
        g = self._deps(pt)
        if task_id == depends_on or self._reaches(g, depends_on, task_id):
            if _commit:
                self._db.rollback()
            raise ValueError(f"cycle: {task_id} -> {depends_on}")
        self._db.execute("INSERT OR IGNORE INTO deps VALUES(?,?)", (task_id, depends_on))
        if _commit:
            self._db.commit()

    def _task(self, tid):
        r = self._db.execute(
            "SELECT id,project_id,milestone_id,title,status,deliverables FROM tasks WHERE id=?", (tid,)
        ).fetchone()
        if not r:
            raise KeyError(tid)
        return {"id": r[0], "project_id": r[1], "milestone_id": r[2], "title": r[3],
                "status": r[4], "deliverables": json.loads(r[5])}

    def set_status(self, task_id, status):
        if status not in self.STATUSES:
            raise ValueError(status)
        self._task(task_id)
        self._db.execute("UPDATE tasks SET status=? WHERE id=?", (status, task_id))
        self._db.commit()

    def topo_order(self, project_id):
        self._project(project_id)
        tasks = [r[0] for r in self._db.execute("SELECT id FROM tasks WHERE project_id=? ORDER BY seq", (project_id,))]
        return self.order_tasks(tasks, self._deps(project_id))

    @staticmethod
    def order_tasks(tasks, g):
        """Stable prerequisite order for both saved tasks and unsaved studio drafts."""
        if set(g).difference(tasks) or any(d not in tasks for ds in g.values() for d in ds):
            raise ValueError("unknown prerequisite")
        indeg = {t: len(g.get(t, ())) for t in tasks}
        dependents = defaultdict(list)
        for t, ds in g.items():
            for d in ds:
                dependents[d].append(t)
        ready = [t for t in tasks if indeg[t] == 0]
        order = []
        while ready:
            n = ready.pop(0)
            order.append(n)
            for m in dependents[n]:
                indeg[m] -= 1
                if indeg[m] == 0:
                    ready.append(m)
        if len(order) != len(tasks):
            raise ValueError("cycle detected")
        return order

    def next_actions(self, project_id):
        g = self._deps(project_id)
        out = []
        for tid in self.topo_order(project_id):
            t = self._task(tid)
            if t["status"] in ("todo", "doing") and all(self._task(d)["status"] == "done" for d in g.get(tid, ())):
                out.append({"id": tid, "title": t["title"], "status": t["status"]})
        return out

    def zoom_deliverable(self, project_id, task_id):
        t = self._task(task_id)
        if t["project_id"] != project_id:
            raise KeyError(task_id)
        g = self._deps(project_id)
        ancestors, stack = [], list(g.get(task_id, ()))
        while stack:
            n = stack.pop()
            if n not in ancestors:
                ancestors.append(n)
                stack.extend(g.get(n, ()))
        topo = self.topo_order(project_id)
        ancestors.sort(key=topo.index)
        ms = None
        if t["milestone_id"]:
            r = self._db.execute("SELECT id,name FROM milestones WHERE id=?", (t["milestone_id"],)).fetchone()
            ms = {"id": r[0], "name": r[1]}
        return {"task": {"id": t["id"], "title": t["title"]}, "status": t["status"], "milestone": ms,
                "deliverables": t["deliverables"],
                "ancestors": [{"id": a, "title": self._task(a)["title"], "status": self._task(a)["status"]}
                              for a in ancestors],
                "blocked_by": [a for a in ancestors if self._task(a)["status"] != "done"]}
