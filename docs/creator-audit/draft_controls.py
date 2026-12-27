"""Simulated keyboard, status and serial data. No live session or input device."""
import base64
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import draft_stop as drill
import draft_summary
import lab
import session_summary


class Fixture:
    def __init__(self, outcome):
        self.t, self.open, self.stopped = 0.0, False, False
        self.length, self.presses, self.events = 0, [], []
        self.outcome = outcome

    def safe_trial(self):
        return self.outcome != "real"

    def emit(self, event, **fields):
        self.events.append({**fields, "uptime":self.t, "event":event})

    def sleep(self, seconds):
        self.t += seconds

    def wait_for(self, fn, timeout):
        return fn()

    def snapshot(self):
        return dict(uds=True,windows=1,kiosk=[300],sway="active",coordinator="active",
                    sway_pid=201,coordinator_pid=204,status={"loaded":True})

    def snapshot_jobs_stop(self):
        return dict(http=200,task_ids=[],stop_file=self.stopped,
                    stop_latched=self.stopped and self.outcome!="split")

    def ping(self):
        intent = None
        if self.open:
            intent = dict(ready=True,editing=self.outcome!="unfocused",busy=False,review=False,
                          approve_focused=False,length=self.length,task_id=None)
        return {"ok":True,"live":True,"intent":intent}

    def WaylandKeys(self):
        return self

    def press(self, chord):
        self.presses.append(chord)
        self.sleep(0.25)
        if chord == ["super","space"]:
            self.open=True
        elif chord == ["super","esc"]:
            self.stopped=True
            if self.outcome=="closed":
                self.open=False
            elif self.outcome=="cleared":
                self.length=0
        else:
            assert self.open and not self.stopped and chord==["sample"[self.length]]
            self.length+=1

    def close(self):
        pass


def simulate(outcome):
    obj=Fixture(outcome)
    try:
        drill.measure(obj,obj,sorted(drill.HELPERS)[0],clock=lambda:obj.t,sleep=obj.sleep)
    except ValueError:
        assert outcome in ("real","split","unfocused")
        assert len(obj.presses) <= {"real":0,"split":8,"unfocused":1}[outcome]
        return None
    assert obj.presses == [["super","space"]]+[[c] for c in "sample"]+[["super","esc"]]
    return obj.events


def encoded(seq):
    raw=session_summary.transcript(seq)
    checks=("root_ro","state_rw","no_inject_flag","coordinator_uds","apparmor_coordinator_enforce",
            "apparmor_sway_enforce","tcp_listeners_zero","sway_stop_bound")
    names=("guest_check.py","draft_stop.py","lab.py")
    rows=[dict(event="checking",commit="c"*40,raw="a"*64,slot="mock"),
          dict(event="launch",format="qcow2",mode="draft_stop",
               scripts={n:sha256((HERE/n).read_bytes()).hexdigest() for n in names}),
          *(dict(event="guest",row=r) for r in seq),
          dict(event="vm_end",event_bytes=len(raw),events_sha256=sha256(raw).hexdigest(),rc=0,
               health=True,completed=True,mark_good_rc=0,checks=dict.fromkeys(checks,True),stderr="",lab_messages=[]),
          dict(event="backing",unchanged=True,sha256="a"*64)]
    return ("\n".join(map(json.dumps,rows))+"\n").encode()


def run():
    args=lab.trial_parameters(draft=True)
    files={k:base64.b64decode(s,validate=True) for a in args if a.startswith("type=11,")
           for k,s in [a.split("binary:",1)[1].split("=",1)]}
    assert {k for k in files if k.startswith("hx.")} == {"hx.guest","hx.recovery"}
    assert files["hx.recovery"]==(HERE/"draft_stop.py").read_bytes()
    assert b"ExecStart=/usr/bin/python3 -IB %d/hx.recovery" in files["systemd.extra-unit.hx-creator-audit.service"]
    for settings in (dict(recovery=True),dict(session=True)):
        try:
            lab.trial_parameters(draft=True,**settings)
            raise AssertionError("mixed test profiles")
        except SystemExit as exc:
            assert "profile" in str(exc)
    for mode in ("real","split","unfocused"):
        assert simulate(mode) is None
    def verdict(seq):
        return draft_summary.summarize(encoded(seq),"c"*40,"a"*64,"mock")
    for mode in ("retained","closed","cleared"):
        result=verdict(simulate(mode))
        assert result["clear_from_four_seconds"] is (mode!="retained")
        assert result["retained_at_last_sample"] is (mode=="retained")
    sample=simulate("closed")
    changes=[(0,{"latched":True}),(0,{"helper":"0"*64}),(1,{"field":{"open":False}}),
             (2,{"marker":False}),(3,{"latched":False}),(4,{"same_tasks":False}),
             (5,{"field":{"open":None}}),(6,{"elapsed":-1}),(7,{"target":15}),
             (8,{"same_services":False}),(8,{"kiosk":[18]}),(9,{"event":"missing"})]
    for idx,update in changes:
        bad=deepcopy(sample)
        bad[idx].update(update)
        try:
            verdict(bad)
        except (ValueError,KeyError):
            continue
        raise AssertionError("altered transcript accepted")
    print("Simulated STOP test. Fixed input only. Three refusal and three outcome cases,",
          len(changes),"damaged copies rejected. No hardware.")


if __name__=="__main__":
    if not (sys.flags.isolated and sys.dont_write_bytecode and __debug__):
        raise SystemExit("Run using -IB, without optimization")
    run()
