"""Troll OS tunes a few of its own settings: measure, change one, measure again, keep it or put it back.

What may change is SETTINGS below and nothing else. The list, the ranges and the FORBIDDEN names are
code: no file, database row, tool, model or page can widen them, and a stored value outside its range
is ignored. Budgets, privacy, permissions, risk levels, the wake word, STOP and the sealed tests are
out of reach (Interface Charter M3).

Reused, not rewritten: the signed chain, sealed holdout, promotion and rollback of recursive_loop.py;
the flight recorder; run history (HIVE-684 and its reader); router checks (HIVE-712 and 714);
trial_comparator; SciPy's own significance tests.

A value under trial lives in memory only and the signed chain holds only proven values, so a crash, a
power cut or a locked database always leaves the last good value. STOP does no work for this file: a
trial is simply void once the stop counter has moved. Nothing here reads the wall clock to decide.
"""
from __future__ import annotations

import contextlib
import functools
import json
import logging
import math
import os
import sqlite3
import statistics
import tempfile
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Callable

from scaffold.learning import flight_recorder

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

JOB_ORDER, CUTOFF = "job-order", "router-cutoff"


@dataclass(frozen=True)
class Setting:
    title: str
    default: float | None = None
    steps: tuple[float, ...] = ()        # a fixed ladder, or
    low: float = 0.0                     # a range
    high: float = 0.0
    off: str = ""                        # why Troll OS does not tune this today
    lacks: str = ""                      # what it still has to be given before it can be measured

    def allows(self, value: Any) -> bool:
        if self.off or type(value) not in (int, float) or not math.isfinite(value):
            return False
        return value in self.steps if self.steps else self.low <= value <= self.high


SETTINGS = MappingProxyType({
    # Seconds a quick job may move ahead of its place in line. 0 is first come, first served.
    JOB_ORDER: Setting("Order of waiting background jobs", 0, steps=(0, 30, 120)),
    # The router's own default. A test keeps the two equal; importing it here would load the router at startup.
    CUTOFF: Setting("How sure Troll OS must be to answer on this PC", .6, low=.4, high=.9, lacks=(
        "It needs answers that say how sure they were, and your word on whether they were right. Today no answer says that.")),
    "model-excerpts": Setting("Text excerpts given to a local model", off=(
        "Nothing in Troll OS hands excerpts to a local model yet, so there is no amount to change or measure.")),
    "speech-threads": Setting("CPU threads for speech recognition", off=(
        "The installed speech recognizer has no thread setting, and nothing measures word accuracy on real speech.")),
    "local-model": Setting("Choice among approved local models", off=(
        "Troll OS always uses the model that is already loaded. Another choice would mean swapping the graphics card.")),
})
FORBIDDEN = frozenset("budgets privacy permissions risk-levels wake-word stop sealed-tests tuning-list".split())

MIN_JOBS = 20            # jobs that really waited, before and after
MIN_PER_KIND = 3
MIN_ANSWERS, NEW_ANSWERS = 45, 10
MIN_WATCHED_ANSWERS = 20
MIN_GAIN = .10           # and at least this much better
NOISE_P = .01            # one-sided: how often luck alone may look like a win
LATE_SECONDS = 120.0
WORKERS = 2              # jobs that run side by side; IntentJobs uses this number too
TRIAL_TICKS = 14 * 24 * 60
MAX_INTERRUPTIONS = 3
KEEP_RECORDS, KEEP_ANSWERS = 200, 500
PROBLEM_RUNS, PROBLEM_SHARE = 10, .3
FRESH = {"paused": False, "next_epoch": 1, "epochs": {}, "trial": None, "fails": {}, "tried": {}, "watch": {},
         "changes": [], "resume": {}, "answers_seen": 0, "answer_seq": 0, "proposals": []}
_log = logging.getLogger(__name__)


def check_request(name: Any) -> str:
    """A setting key that may be tuned, or a plain refusal."""
    key = name.strip().lower().replace(" ", "-").replace("_", "-") if isinstance(name, str) else ""
    if key not in SETTINGS:
        raise PermissionError("Troll OS may only tune the settings on its fixed list. That is not one of them."
                              if key not in FORBIDDEN else "That is never tuned automatically. Only you can change it.")
    if SETTINGS[key].off:
        raise PermissionError(SETTINGS[key].off)
    return key


def words(key: str, value: float) -> str:
    if key == JOB_ORDER:
        return f"quick jobs may go ahead by up to {value:g} seconds" if value else "first come, first served"
    return f"answer on this PC when at least {value * 100:.0f}% sure"


# ---- the existing sealed test and signed rollback, holding a setting instead of a text recipe -----
@functools.cache
def _learning():
    from scaffold.learning import recursive_loop as rl   # brings Optuna; never imported at startup

    @dataclass(frozen=True)
    class SettingRecipe:
        setting: str
        value: float

        def __post_init__(self):
            if self.setting not in SETTINGS or not SETTINGS[self.setting].allows(self.value):
                raise ValueError("That setting or value is not on the fixed list.")

        def apply(self, text: str) -> str:   # a cutoff, asked about one recorded answer
            return "here" if float(text.partition("#")[0]) >= self.value else "hand off"

        def to_json(self) -> str:
            return json.dumps({"setting": self.setting, "value": self.value}, sort_keys=True)

        @classmethod
        def from_json(cls, text: str):
            raw = json.loads(text)
            return cls(raw["setting"], raw["value"])

        sha256 = rl.Recipe.sha256

    class MeasuredHoldout(rl.SealedHoldout):
        """Sealed measurements, one per value. Shorter is better, turned into a score from 0 to 1."""

        def __init__(self, domain, seconds):
            super().__init__(domain, [rl.Correction(domain, repr(float(v)), repr(float(s))) for v, s in seconds.items()])

        def score(self, recipe):
            if self._digest() != self.seal:
                raise PermissionError("M3: sealed measurements failed their seal check; refusing to score")
            return 1 / (1 + float(dict(self._cases)[repr(float(recipe.value))]))

    class SettingLearner(rl.RecursiveLearner):
        recipe_type = SettingRecipe

        def baseline(self, domain):
            return SettingRecipe(domain, SETTINGS[domain].default)

        def _record_ok(self, domain, rec):
            try:
                return self.recipe_type.from_json(rec["recipe"]).setting == domain and super()._record_ok(domain, rec)
            except (ValueError, KeyError, TypeError):
                return False   # outside the range in this file, whoever signed it

    return rl, SettingRecipe, MeasuredHoldout, SettingLearner


# ---- measuring ------------------------------------------------------------------------------------
def _waited(rows, arm):
    """Jobs that ran under one arm and had to wait: {(kind, jobs ahead): [(seconds, failed or late)]}."""
    from scaffold.capabilities.run_history import FAILED

    mark, found = flight_recorder.fingerprint(arm), {}
    for r in rows:
        kind, _, ahead = r["tool"].removeprefix("job:").rpartition(":")
        if r["fingerprint"] == mark and r["result"] != "stopped" and ahead.isdigit() and int(ahead) >= WORKERS:
            seconds = r["wait_ms"] / 1000
            found.setdefault((kind, int(ahead)), []).append((seconds, r["result"] in FAILED or seconds > LATE_SECONDS))
    return found


def compare_jobs(rows, old_arm, new_arm):
    """The same kind of job, with as many jobs ahead of it, under both arms. Averages weigh each kind equally."""
    from scipy.stats import ttest_ind

    old, new = _waited(rows, old_arm), _waited(rows, new_arm)
    same = [k for k in old if k in new and min(len(old[k]), len(new[k])) >= MIN_PER_KIND]
    out = {"seen": sum(map(len, new.values())),
           "jobs": min(sum(len(side[k]) for k in same) for side in (old, new)) if same else 0}
    if not same:
        return out
    weight = {k: min(len(old[k]), len(new[k])) for k in same}

    def average(side, column):
        return sum(weight[k] * statistics.fmean(float(x[column]) for x in side[k]) for k in same) / sum(weight.values())

    usual = {k: statistics.fmean(s for s, _ in old[k]) for k in same}
    spread = [[s - usual[k] for k in same for s, _ in side[k]] for side in (old, new)]
    before, after = average(old, 0), average(new, 0)
    with contextlib.suppress(RuntimeWarning):
        out["p_better"], out["p_worse"] = (float(ttest_ind(spread[1], spread[0], equal_var=False, alternative=a).pvalue)
                                           for a in ("less", "greater"))
    out.update(before=before, after=after, bad_before=average(old, 1), bad_after=average(new, 1),
               better=after <= before * (1 - MIN_GAIN) and out["p_better"] < NOISE_P,
               worse=after >= before * (1 + MIN_GAIN) and out["p_worse"] < NOISE_P)
    return out


def _run_check(function, check, data, name):
    """One finished ability with its own independent check, in a folder that is deleted afterwards."""
    with tempfile.TemporaryDirectory(prefix="hx-tune-") as folder:
        root = Path(folder)
        result = function(data, root)
        if not check(data, result, root):
            raise ValueError("The measurement did not pass its own check.")
        return json.loads((root / name).read_text(encoding="utf-8"))


def _scored(answers):
    return [{"score": a["score"], "correct": a["correct"]} for a in answers]


def suggest_cutoff(answers):
    """HIVE-712 splits the answers forward in time and HIVE-714 picks a cutoff on the older ones. Returns (cutoff, newer answers)."""
    from scaffold.capabilities import router_checks as rc

    plan = _run_check(rc.replay_forward, rc._check_replay,
                      {"splits": 2, "outcomes": [{"id": str(a["n"]), "at": a["n"]} for a in answers]}, "replay.json")
    last, by_id = plan["periods"][-1], {str(a["n"]): a for a in answers}
    older, newer = ([by_id[i] for i in last[side]] for side in ("train", "evaluate"))
    data = {"validation": _scored(older), "test": _scored(newer), "wrong_cost": 1, "escalate_cost": 1}
    found = _run_check(rc.choose_cutoff, rc._check_cutoff, data, "cutoff.json")
    return min(max(round(found["cutoff"], 6), SETTINGS[CUTOFF].low), SETTINGS[CUTOFF].high), newer


def compare_cutoffs(answers, old, new):
    from scipy.stats import binomtest

    from scaffold.learning.trial_comparator import compare_against_null_arm

    def side(cutoff):
        return [{"case_id": str(a["n"]), "passed": (a["score"] >= cutoff) == a["correct"]} for a in answers]

    def wrong(cutoff):
        return sum(a["score"] >= cutoff and not a["correct"] for a in answers)

    pairs = compare_against_null_arm(side(new), side(old), require_zero_regressions=False)
    fixed, broken = len(pairs["improvements"]), len(pairs["regressions"])

    def luck(wins):
        return binomtest(wins, fixed + broken, alternative="greater").pvalue if fixed + broken else 1.0

    return {"answers": len(answers), "right_before": round(pairs["null_pass_rate"] * len(answers)),
            "right_after": round(pairs["candidate_pass_rate"] * len(answers)),
            "wrong_before": wrong(old), "wrong_after": wrong(new),
            "better": luck(fixed) < NOISE_P, "worse": luck(broken) < NOISE_P}


def code_problems(rows=None):
    """Tools that keep failing on their own, with the counts. A proposal only: nothing here can change code."""
    from scaffold.capabilities import run_history as rh

    book = _run_check(rh.call_accounting, rh._check_calls, {"history": "recorder"}, "calls.json")
    broke = {}
    for r in book["recorder_rows"]:
        broke[r["tool"]] = broke.get(r["tool"], 0) + (r["result"] in ("error", "check_failed"))
    return [{"tool": tool, "runs": line["calls"], "failed": broke[tool],
             "proposal": f"{tool} failed {broke[tool]} of its last {line['calls']} runs. Its code needs a look. Nothing was changed."}
            for tool, line in sorted(book["tools"].items())
            if tool.startswith("HIVE-") and line["calls"] >= PROBLEM_RUNS and broke[tool] >= PROBLEM_SHARE * line["calls"]]


def why_wait(voice_state: str = "idle") -> str | None:
    """What this PC is busy with, or None. Unknown counts as busy. Names and window titles are never kept."""
    from scaffold.gateway.vram_swap import is_voice_priority_active
    from scaffold.v4_governance.vram_broker import foreground_fullscreen

    if is_voice_priority_active() or voice_state in ("listening", "thinking", "speaking", "acting"):
        return "you are talking to Troll OS"
    import psutil
    # ponytail: OBS being open counts as recording; ask obs-websocket for the real state if that waits too often.
    if any((p.info["name"] or "").lower() in ("obs64.exe", "obs32.exe", "obs") for p in psutil.process_iter(["name"])):
        return "OBS is open"
    full = foreground_fullscreen()
    if full is None:
        return "Troll OS cannot tell whether a game is running"
    if full:   # on Troll OS the desktop leaves its own Home Room out before it says yes
        from scaffold.harmonia_channels.approvals_and_uia import WindowFocusReader
        if not (WindowFocusReader().read()["title"] or "").startswith("Troll OS"):   # our own full-screen page
            return "a game or another full-screen app is running"
    return None


def shadow_router(episodes, verifier, signer):
    """(artifact or None, plain reason). Trained on this owner's own signed choices, for watching only."""
    from scaffold.learning.learned_router import train_and_evaluate_logo
    from scaffold.learning.router_dataset import DatasetValidationError, export_episodes_to_dataset

    try:
        artifact, _ = train_and_evaluate_logo(export_episodes_to_dataset(episodes, verifier=verifier),
                                              version="watch-only", require_real_user_provenance=True, signer=signer)
    except (DatasetValidationError, PermissionError):
        return None, "The learned router is not watching yet. It needs 100 of your own choices, 30 of them refusals, from 5 areas."
    return artifact, "The learned router is watching. It writes down what it would have chosen and changes nothing."


# ---- the loop -------------------------------------------------------------------------------------
class SelfTuner:
    def __init__(self, root: str | Path, signer: Callable[[], Any], *, stop_gen: Callable[[], int] = lambda: 0,
                 busy: Callable[[], str | None] = why_wait):
        self.root, self._signer, self._stop_gen, self._busy = Path(root), signer, stop_gen, busy
        self._lock = threading.RLock()    # the loop's own; no request handler, voice command or STOP waits for it
        self._file = None
        self._good = {k: (s.default, None) for k, s in SETTINGS.items() if not s.off}   # value, epoch
        self._trial: tuple | None = None  # key, value, epoch, stop counter when it began
        self._undo: list[tuple] = []      # key, value before, epoch of the change
        self._wanted: list[tuple] = []
        self._typical: dict[str, float] = {}
        self._recent: OrderedDict[str, tuple] = OrderedDict()
        self._loaded = self._recovered = False
        self._ticks = self._as_of = 0
        self._prefer: str | None = None
        self._status: dict[str, str] = {}
        self._records: list[dict] = []
        self._proposals: list[dict] = []
        self._seen: dict[str, int] = {}   # how much recorded work each setting has to look at
        self.paused = False
        self.message = "Self-tuning is starting."
        self.shadow_message = "The learned router is not watching yet."
        self.wake = threading.Event()

    # ---- read by the running system: memory only, never waits
    def _running(self):
        trial = self._trial
        return trial if trial and trial[3] == self._stop_gen() else None

    def value(self, key: str) -> float:
        trial = self._running()
        return trial[1] if trial and trial[0] == key else self._good[key][0]

    def arm(self, key: str):
        """What recorded work was measured under, or None while that is not certain."""
        trial = self._running()
        value, epoch = trial[1:3] if trial and trial[0] == key else self._good[key]
        return None if epoch is None else (key, value, epoch)

    def head_start(self, kind: str) -> float:
        """How much later than its place in line a job counts. Quick jobs count less, so they go first."""
        most = self.value(JOB_ORDER)
        return min(self._typical.get(kind, most), most)

    def job_done(self, kind: str, ahead: int, arm, result: str, wait_ms: float, run_ms: float) -> None:
        flight_recorder.record(f"job:{flight_recorder.safe_id(kind)}:{int(ahead)}", result,
                               wait_ms=wait_ms, run_ms=run_ms, settings=arm)

    def note_answer(self, why: dict) -> None:
        """The router's own log entry. Only a real, reported confidence counts; 1.0 is what callers send when they have none."""
        score = why.get("confidence")
        here = why.get("mode") == "local-model"
        if type(score) is float and 0 <= score < 1 and (here or why.get("reason") == "below_confidence"):
            self._recent[str(why["action_id"])] = (score, here)
            while len(self._recent) > 100:
                self._recent.popitem(last=False)

    def judge(self, right: bool, action_id: str | None = None) -> str:
        """The owner says whether an answer was right, or whether handing it off was."""
        try:
            key = action_id or next(reversed(self._recent))
            score, here = self._recent.pop(key)
        except (KeyError, StopIteration):
            return "I have no recent answer with a confidence to learn that from. Nothing was saved."
        self._ask("answer", score, bool(right) if here else not right)
        return "Saved. I will use that when I check how sure I must be."

    # ---- the owner's controls: they take effect in memory at once and are written by the loop
    def _ask(self, *what):
        self._wanted.append(what)
        self.wake.set()

    def next_undo(self) -> dict[str, str] | None:
        """What roll_back would do now. The entry names exactly that change."""
        trial, undo = self._trial, self._undo
        if not self._loaded or not self._file:
            return None
        if trial:
            return {"entry": f"test:{trial[2]}", "says": f"End the test. {SETTINGS[trial[0]].title} stays: {words(trial[0], self._good[trial[0]][0])}."}
        if undo:
            key, before, epoch = undo[-1]
            return {"entry": f"kept:{epoch}", "says": f"{SETTINGS[key].title} goes back to: {words(key, before)}."}
        return None

    def roll_back(self, entry: str | None = None) -> str:
        """The last change, or only the one the owner was looking at when they name it."""
        if not self._loaded or not self._file:
            return "Self-tuning is not running here, so there is nothing I can roll back."
        if entry is not None and entry != (self.next_undo() or {}).get("entry"):
            raise LookupError("That is no longer the last change, so nothing was rolled back. Look again.")
        trial = self._trial
        if trial:
            self._trial = None
            self._ask("end", trial[2])
            return f"Rolled back. The test is over: {words(trial[0], self._good[trial[0]][0])}."
        if not self._undo:
            return "There is no tuning to roll back."
        key, before, epoch = self._undo.pop()
        self._good = {**self._good, key: (before, None)}
        self._ask("undo", key, epoch)
        return f"Rolled back. {SETTINGS[key].title}: {words(key, before)}."

    def pause(self) -> str:
        self.paused, self._trial = True, None
        self._ask("pause", True)
        return "Self-tuning is paused. It stays paused after a restart, until you say resume self tuning."

    def resume(self) -> str:
        self.paused = False
        self._ask("pause", False)
        return "Self-tuning is on again."

    def command(self, name: str) -> str | None:
        """The closed voice and menu commands."""
        action = {"tuning_undo": self.roll_back, "tuning_pause": self.pause, "tuning_resume": self.resume,
                  "tuning_status": self.spoken, "answer_wrong": lambda: self.judge(False),
                  "answer_right": lambda: self.judge(True)}.get(name)
        return action() if action else None

    def try_next(self, name: Any) -> str:
        key = check_request(name)
        self._prefer = key
        return f"I will test this one next: {SETTINGS[key].title}."

    def spoken(self) -> str:
        last = next((r for r in reversed(self._records) if r["outcome"] in ("kept", "put back", "rolled back")), None)
        return self.message + (f" Last: {last['summary']}" if last else " I have not changed anything yet.")

    def stage(self, key: str) -> str | None:
        """Watch, Try or Keep, from what is really so. None when there is nothing to show."""
        trial = self._running()
        if trial and trial[0] == key:
            return "Try"
        if any(u[0] == key for u in self._undo):
            return "Keep"
        return "Watch" if self._seen.get(key) and not self.paused else None

    def _state(self, key: str) -> str:
        if SETTINGS[key].off:
            return "off"
        return "waiting" if SETTINGS[key].lacks and self._seen.get(key, 0) < MIN_ANSWERS else "live"

    def status(self) -> dict[str, Any]:
        trial = self._running()
        return {"paused": self.paused, "message": "Self-tuning is paused." if self.paused else self.message, "can_roll_back": bool(self._trial or self._undo),
                "undo": self.next_undo(),
                "settings": [{"key": k, "title": s.title, "on": not s.off, "state": self._state(k), **({"why_off": s.off} if s.off else {
                    "now": words(k, self.value(k)), "testing": bool(trial and trial[0] == k),
                    "lacks": s.lacks if self._state(k) == "waiting" else "", "waiting_for": self._status.get(k, "")})} for k, s in SETTINGS.items()],
                "records": list(self._records), "proposals": list(self._proposals), "learned_router": self.shadow_message}

    # ---- storage
    def _own(self) -> bool:
        """One loop per folder, across threads and programs. The system frees the lock when a program dies."""
        if self._file:
            return True
        self.root.mkdir(parents=True, exist_ok=True)
        handle = (self.root / "owner.lock").open("a+b")
        try:
            handle.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            return False
        self._file = handle
        return True

    @contextlib.contextmanager
    def _open(self):
        rl, *_, learner = _learning()
        store = rl.Store(self.root)
        try:
            store.db.execute("PRAGMA busy_timeout=2000")
            yield store, learner(store, self._signer(), pass_threshold=0.0)
        finally:
            store.close()

    def _save(self, store, state, record=None):
        """State and its plain record together, or neither."""
        records = store.get("tune/records", [])
        if record:
            records = [*records, record][-KEEP_RECORDS:]
        store.db.execute("BEGIN IMMEDIATE")
        try:
            store.set("tune/state", state)
            if record:
                store.set("tune/records", records)
            store.db.execute("COMMIT")
        except BaseException:
            store.db.execute("ROLLBACK")
            raise
        self._records = records

    def _refresh(self, learner, state):
        """Memory follows the proven chain, never the other way round."""
        if any(w[0] == "undo" for w in self._wanted):   # the owner's word is already in memory; do not undo the undo
            return
        good = {}
        for key in self._good:
            try:
                value = learner.recipe(key).value if learner.chain(key) else SETTINGS[key].default
            except PermissionError:
                value = SETTINGS[key].default
            good[key] = (value, state["epochs"].get(key, 0))
        self._good = good
        self._undo = [(c["key"], c["before"], c["epoch"]) for c in state["changes"]]
        self._proposals = state["proposals"]

    def _new_epoch(self, state):
        state["next_epoch"] += 1
        return state["next_epoch"] - 1

    @staticmethod
    def _record(key, old, new, outcome, why, before=None, after=None):
        end = {"kept": "Kept", "put back": "Put back", "rolled back": "Rolled back"}.get(outcome, outcome)
        return {"at": time.time(), "setting": SETTINGS[key].title, "changed": f"{words(key, new)} (was: {words(key, old)})",
                "why": why, "before": before, "after": after, "outcome": outcome,
                "summary": f"{SETTINGS[key].title}: tried \"{words(key, new)}\". {end}. {why}"}

    # ---- ending a trial
    def _put_back(self, store, state, learner, why, *, before=None, after=None, resume=False):
        trial = state["trial"]
        key = trial["key"]
        state["trial"] = None
        cut = state["resume"].get(key, {}).get("cut", 0) + 1
        if resume and cut < MAX_INTERRUPTIONS:   # the next test may go on counting where this one was cut off
            state["resume"][key] = {"value": trial["value"], "epoch": trial["epoch"], "cut": cut}
        else:
            state["resume"].pop(key, None)
            state["epochs"][key] = self._new_epoch(state)
            state["fails"][key] = state["fails"].get(key, 0) + 1
        self._trial = None
        self._save(store, state, self._record(key, trial["from"], trial["value"], "put back", why, before, after))
        self._refresh(learner, state)

    def _kept(self, store, state, learner, why, before=None, after=None):
        trial = state["trial"]
        key = trial["key"]
        old_epoch = state["epochs"].get(key, 0)
        state["trial"] = None
        state["resume"].pop(key, None)
        state["epochs"][key] = self._new_epoch(state)
        state["fails"][key] = 0
        state["watch"][key] = {"value": trial["from"], "epoch": old_epoch, "answers": state["answer_seq"], "look": 0}
        state["changes"] = [*state["changes"], {"key": key, "before": trial["from"], "epoch": trial["epoch"],
                                                "genome": learner.incumbent(key)["genome"]}][-20:]
        self._save(store, state, self._record(key, trial["from"], trial["value"], "kept", why, before, after))
        self._trial = None
        self._refresh(learner, state)

    def _step_back(self, store, state, learner, key, why, before=None, after=None, *, by_owner=False):
        change = next((c for c in reversed(state["changes"]) if c["key"] == key), None)
        now = self._stored(learner, key)
        head = learner.incumbent(key)
        if change is None:
            return
        if head and head["genome"] == change["genome"]:   # already stepped back if a crash came in between
            if learner.step_back(key, "owner" if by_owner else "got worse") is None:
                raise PermissionError("The earlier value is not signed.")
        state["changes"].remove(change)
        state["watch"].pop(key, None)
        state["epochs"][key] = self._new_epoch(state)
        state["fails"][key] = state["fails"].get(key, 0) + 1
        self._save(store, state, self._record(key, self._stored(learner, key), now, "rolled back", why, before, after))
        self._refresh(learner, state)

    @staticmethod
    def _stored(learner, key):
        try:
            return learner.recipe(key).value
        except (KeyError, PermissionError):
            return SETTINGS[key].default

    # ---- one beat
    def _begin(self, store, learner):
        """Load, and after a crash close whatever test was running. The proven value was never replaced."""
        state = {**json.loads(json.dumps(FRESH)), **store.get("tune/state", {})}
        self._records = store.get("tune/records", [])
        if not self._recovered:
            wanted_pause = [w for w in self._wanted if w[0] == "pause"]
            self.paused = wanted_pause[-1][1] if wanted_pause else bool(state["paused"])
        trial = state["trial"]
        if trial and len(learner.chain(trial["key"])) > trial["chain"]:
            self._kept(store, state, learner, "It had already passed its test.")
        elif trial and not self._recovered:
            self._put_back(store, state, learner, "Troll OS stopped during the test, so the old value is back.", resume=True)
        self._recovered = True
        if not self._loaded:
            self._refresh(learner, state)
            self._loaded = True
        return state

    def _settle(self, store, state, learner):
        asked = bool(self._wanted)
        while self._wanted:
            what, *more = self._wanted[0]
            trial, changes = state["trial"], state["changes"]
            if what == "pause":
                state["paused"] = more[0]
                if trial and more[0]:
                    self._put_back(store, state, learner, "You paused self-tuning.", resume=True)
                self._save(store, state)
            elif what == "end":
                if trial and trial["epoch"] == more[0]:
                    self._put_back(store, state, learner, "You asked for it.")
                elif changes and changes[-1]["epoch"] == more[0]:   # it was kept in the same moment
                    self._step_back(store, state, learner, changes[-1]["key"], "You asked for it.", by_owner=True)
            elif what == "undo":
                if any(c["key"] == more[0] and c["epoch"] == more[1] for c in changes):
                    self._step_back(store, state, learner, more[0], "You asked for it.", by_owner=True)
            elif what == "answer":
                state["answer_seq"] += 1
                answers = [*store.get("tune/answers", []), {"n": state["answer_seq"], "score": more[0], "correct": more[1]}]
                store.set("tune/answers", answers[-KEEP_ANSWERS:])
                self._save(store, state)
            self._wanted.pop(0)
        if asked:
            self._refresh(learner, state)

    def settle(self) -> bool:
        """Write the owner's requests now. False when they are not saved yet; the loop keeps trying."""
        with self._lock:
            try:
                if not self._own():
                    return False
                with self._open() as (store, learner):
                    self._settle(store, self._begin(store, learner), learner)
                return True
            except (sqlite3.Error, OSError) as exc:
                self.message = "The tuning notes are busy, so nothing was changed. I will try again."
                _log.info("self-tuning notes unavailable: %s", type(exc).__name__)
                return False

    def tick(self) -> str:
        """One beat. Every failure ends in the last good value."""
        with self._lock:
            self.wake.clear()
            try:
                mine = self._own()
                with self._open() as (store, learner):
                    if mine:
                        self.message = self._beat(store, learner)
                    else:
                        self._refresh(learner, {**json.loads(json.dumps(FRESH)), **store.get("tune/state", {})})
                        self.message = "Another running Troll OS does the self-tuning. This one only uses the result."
            except (sqlite3.Error, OSError) as exc:
                self._trial = None
                self.message = "The tuning notes are busy, so nothing was changed. I will try again."
                _log.info("self-tuning notes unavailable: %s", type(exc).__name__)
            return self.message

    def _beat(self, store, learner):
        state = self._begin(store, learner)
        self._settle(store, state, learner)
        if state["trial"] and not self._running():
            self._put_back(store, state, learner, "You pressed Stop during the test." if self._trial else
                           "The test was cut short, so the old value is back.", resume=True)
        if self.paused:
            return "Self-tuning is paused."
        self._as_of = self._stop_gen()   # before looking, so a STOP pressed from here on ends whatever this beat starts
        if busy := self._busy():
            return f"Self-tuning is waiting because {busy}."
        self._ticks += 1
        from scaffold.capabilities.core import Blocked
        from scaffold.capabilities.run_history import recorder_rows
        try:
            rows = recorder_rows("job:*")
        except Blocked:
            rows = []
        self._learn_typical(rows)
        if self._ticks % 60 == 1:
            with contextlib.suppress(Blocked):
                state["proposals"] = self._proposals = code_problems()
                self._save(store, state)
        steps = {JOB_ORDER: lambda: self._jobs(store, state, learner, rows),
                 CUTOFF: lambda: self._cutoff(store, state, learner)}
        trial = state["trial"]
        order = [trial["key"]] if trial else sorted(steps, key=lambda k: k != self._prefer)
        for key in order:
            self._status[key] = steps[key]()
            if state["trial"]:   # one setting at a time
                break
        return "Self-tuning is testing one change." if state["trial"] else "Self-tuning is watching."

    def _learn_typical(self, rows):
        times: dict[str, list[float]] = {}
        for r in rows:
            if r["result"] == "ok":
                times.setdefault(r["tool"].removeprefix("job:").rpartition(":")[0], []).append(r["run_ms"] / 1000)
        self._typical = {k: statistics.median(v[-50:]) for k, v in times.items() if len(v) >= MIN_PER_KIND}

    def _start(self, store, state, learner, key, value):
        """Written down before it takes effect, so a crash can never leave an unknown test running."""
        earlier = state["resume"].get(key)
        if earlier and earlier["value"] == value:
            epoch = earlier["epoch"]
        else:
            state["resume"].pop(key, None)
            epoch = self._new_epoch(state)
        state["tried"].setdefault(key, {})[f"{value:g}"] = state["next_epoch"]
        state["trial"] = {"key": key, "value": value, "from": self._good[key][0], "epoch": epoch,
                          "chain": max(1, len(learner.chain(key))), "tick": self._ticks}
        self._save(store, state)
        if self._wanted or self.paused:   # a word from the owner in this very moment wins
            return
        self._trial = (key, value, epoch, self._as_of)
        self._prefer = None

    def _promote(self, store, state, learner, value, holdout, why, before, after):
        """The sealed gate has the last word, and only while nobody pressed STOP, undo or pause."""
        key = state["trial"]["key"]
        if self._wanted or not self._running():
            return "You stopped this test."
        decision = learner.consider(key, _learning()[1](key, value), holdout)
        if decision.status != "promoted":
            self._put_back(store, state, learner, "The sealed test did not agree that it was better.", before=before, after=after)
            return "The last test was put back."
        self._kept(store, state, learner, why, before, after)
        return "Kept the last change and watching it."

    def _look(self, store, state, watch, have, least):
        """Look again only when the evidence has doubled: many looks at the same noise would find something in the end."""
        if have < max(least, 2 * watch["look"]):
            return False
        watch["look"] = have
        self._save(store, state)
        return True

    # ---- setting 1: order of waiting background jobs
    def _jobs(self, store, state, learner, rows):
        key, trial = JOB_ORDER, state["trial"]
        self._seen[key] = len(rows)
        value, epoch = self._good[key]
        now, need = (key, value, epoch), MIN_JOBS * 2 ** min(state["fails"].get(key, 0), 4)
        measured = _learning()[2]

        def numbers(r, side):
            return {"average wait": f"{r[side]:.1f} seconds", "failed or late": f"{r['bad_' + side] * 100:.0f}%", "jobs": r["jobs"]}

        if trial:
            r = compare_jobs(rows, now, (key, trial["value"], trial["epoch"]))
            if r["jobs"] < need:
                if r["seen"] >= 4 * need or self._ticks - trial["tick"] >= TRIAL_TICKS:
                    self._put_back(store, state, learner, "There was too little matching work to compare, so nothing changed.")
                    return "Too little matching work in the last test."
                return f"Testing: {r['jobs']} of {need} matching jobs so far."
            before, after = numbers(r, "before"), numbers(r, "after")
            if r["bad_after"] > r["bad_before"]:
                why = "More jobs failed or came late."
            elif not r["better"]:
                why = "Waiting did not get clearly shorter than it varies anyway."
            else:
                return self._promote(store, state, learner, trial["value"],
                                     measured(key, {value: r["before"], trial["value"]: r["after"]}),
                                     "Jobs waited less, and no more of them failed or came late.", before, after)
            self._put_back(store, state, learner, why, before=before, after=after)
            return "The last test was put back."
        if watch := state["watch"].get(key):   # keep watching what was kept
            r = compare_jobs(rows, (key, watch["value"], watch["epoch"]), now)
            if self._look(store, state, watch, r["jobs"], MIN_JOBS) and (r["worse"] or r["bad_after"] > r["bad_before"] + .1):
                self._step_back(store, state, learner, key, "It got worse later.", numbers(r, "before"), numbers(r, "after"))
                return "A kept change got worse later, so it was rolled back."
        waited = sum(map(len, _waited(rows, now).values()))
        if waited < need:
            return f"Too little to measure: {waited} of {need} jobs had to wait. No change."
        steps = SETTINGS[key].steps
        at, tried = steps.index(value), state["tried"].get(key, {})
        options = [steps[i] for i in (at + 1, at - 1) if 0 <= i < len(steps)]
        self._start(store, state, learner, key, min(options, key=lambda v: tried.get(f"{v:g}", 0)))
        return "Testing a new order."

    # ---- setting 4: how sure the router must be
    def _cutoff(self, store, state, learner):
        from scaffold.capabilities.core import Blocked

        key, (value, _) = CUTOFF, self._good[CUTOFF]
        rl, *_ = _learning()
        answers = store.get("tune/answers", [])
        self._seen[key] = len(answers)

        def sealed(rows):
            return rl.SealedHoldout(key, [rl.Correction(key, f"{a['score']}#{a['n']}", "here" if a["correct"] else "hand off")
                                          for a in rows])

        def numbers(r, side):
            return {"right choices": f"{r['right_' + side]} of {r['answers']}", "wrong answers": r["wrong_" + side]}

        if watch := state["watch"].get(key):
            later = [a for a in answers if a["n"] > watch["answers"]]
            if self._look(store, state, watch, len(later), MIN_WATCHED_ANSWERS):
                r = compare_cutoffs(later, watch["value"], value)
                if r["worse"]:
                    self._step_back(store, state, learner, key, "It got worse later.", numbers(r, "before"), numbers(r, "after"))
                    return "A kept change got worse later, so it was rolled back."
        if len(answers) < MIN_ANSWERS:
            return (f"Too little to measure: {len(answers)} of {MIN_ANSWERS} answers judged by you, with a real confidence. No change.")
        if state["answer_seq"] - state["answers_seen"] < NEW_ANSWERS:
            return "Checked. Waiting for more answers you judged."
        state["answers_seen"] = state["answer_seq"]
        try:
            better, newer = suggest_cutoff(answers)
        except Blocked as exc:
            self._save(store, state)
            return str(exc)
        if better == value:
            self._save(store, state)
            return "The present value is already the best one. No change."
        self._start(store, state, learner, key, better)
        r = compare_cutoffs(newer, value, better)
        before, after = numbers(r, "before"), numbers(r, "after")
        if r["wrong_after"] > r["wrong_before"]:
            why = "It let more wrong answers through."
        elif not r["better"]:
            why = "The choices did not get clearly better than luck."
        else:
            return self._promote(store, state, learner, better, sealed(newer),
                                 "More right choices on answers it had not seen, and no more wrong ones.", before, after)
        self._put_back(store, state, learner, why, before=before, after=after)
        return "The last test was put back."

    # ---- the background thread
    def run(self, stop: threading.Event, extra: Callable[[int], Any] = lambda beat: None, *, every: float = 60.0,
            first: float = 20.0) -> None:
        """Beat until told to stop. `extra` is other quiet upkeep on the same clock."""
        beat, delay = 0, first
        while not stop.is_set():
            asked = self.wake.wait(delay)
            if stop.is_set():
                break
            delay = every
            try:
                if asked:
                    self.wake.clear()
                    if not self.settle():
                        stop.wait(5)
                        self.wake.set()
                    continue
                self.tick()
                beat += 1
                extra(beat)
            except Exception as exc:  # noqa: BLE001 - tuning may never take Troll OS down
                self._trial = None
                self.message = "Self-tuning hit a problem and changed nothing."
                _log.warning("self-tuning beat failed: %s", type(exc).__name__)

    def close(self) -> None:
        self._trial = None
        self.wake.set()
        with self._lock:
            if self._file:
                self._file.close()
                self._file = None
