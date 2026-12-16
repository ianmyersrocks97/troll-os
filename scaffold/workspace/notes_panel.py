"""Windows W28 fixture controls. All effects stay in a dedicated synthetic Notes profile."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from tkinter import ttk

ROOT = Path(__file__).resolve().parents[2]
PYTHON = Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe")
# W28 only accepts the reviewed controller and its original working directory.
CONTROLLER = (Path("D:/hive-work/hexgenie-tasks/a2/integration")
              if ROOT == Path("D:/hive-work/pantheon-gates") else ROOT)
APP = CONTROLLER / "scaffold/workspace/genie.py"
CORRECT = "Only include changed deadlines and cite both documents."


def invoke(profile, action, job):
    if profile != "notes" and not re.fullmatch("trial-[a-z0-9_]{8}", profile):
        raise ValueError("Private Notes profile required")
    if action in ("sample", "status", "restart"):
        args = [action]
    elif action in ("correct", "hold", "resume", "open", "slides", "withdraw") and re.fullmatch(
            "wo-[0-9a-f]{16}", job):
        args = [action, job] + ([CORRECT] if action == "correct" else [])
    else:
        raise ValueError("Select the target job first")
    env = {k:v for k,v in os.environ.items() if k.upper() in ("SYSTEMROOT", "WINDIR", "SYSTEMDRIVE")}
    env.update(PATH=str(PYTHON.parent)+r";C:\Windows\System32", DBOS_DISABLE_TELEMETRY="true",
               OTEL_SDK_DISABLED="true", DO_NOT_TRACK="1")
    route = ["notes"] if profile == "notes" else ["_trial", profile]
    if CONTROLLER != ROOT:
        if (any(os.path.lexists(ROOT / stop) for stop in ("STOP", "ledger/overseer/STOP"))
                or APP.resolve() != APP or hashlib.sha256(APP.read_bytes()).hexdigest() !=
                "826137e7972e61c1f9f8fe7b44df061e7510a6417c3b1f2c6e183fef62ecaa5a"):
            raise ValueError("W28 controller unavailable")
    result = subprocess.run([PYTHON, "-IB", APP, *route, *args], cwd=CONTROLLER, env=env,
                            stdin=subprocess.DEVNULL, capture_output=True, timeout=270,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:
        errors = result.stderr.decode(errors="replace").splitlines()
        raise ValueError(next((line for line in errors if line.startswith("GENIE FAILURE")), "Command refused"))
    return json.loads(result.stdout)


def hold_target(profile, job):
    # A queued job can be claimed between the controller read and fenced write.
    # Reconcile the exact job once. Never retarget or revive a terminal job.
    try:
        return invoke(profile, "hold", job)
    except ValueError as exc:
        if "GENIE FAILURE Fenced" not in str(exc):
            raise
        rows = invoke(profile, "status", "")
        row, = (item for item in rows if item["job"] == job)
        if row["state"] == "HELD":
            return row
        if row["state"] not in ("QUEUED", "CLAIMED", "STAGED"):
            raise ValueError("Job already closed before hold") from exc
        return invoke(profile, "hold", job)


def describe(action, data):
    if isinstance(data, list):
        return "\n\n".join(f"{r['job']}    {r['state']}\nNext action    {r.get('action',r.get('problem', 'refresh'))}" for r in data) or (
            "Choose New comparison to create two local sample documents.")
    if action not in ("slides", "open"):
        return "Selected job    "+str(data.get("job", ""))+"\n\n"+{
            "sample":"Choose Changed deadlines + citations before running the comparison.",
            "correct":"The old job is cancelled. Hold this revision or run pending Notes.",
            "hold":"Resume this job when ready.", "resume":"Choose Run all pending Notes.",
            "withdraw":"The saved result is no longer available."
        }.get(action, "")
    lines = []
    if action == "slides":
        groups = [(f"Slide {n}    "+page["title"], page["citations"])
                  for n, page in enumerate(data["slides"], 1)]
    else:
        groups = []
        for change in data["changes"]:
            mark = "[ ]  " if change["id"] in data["selected"] else ""
            refs = [r for r in data["passages"] if r["section"].split()[0] == change["id"]]
            groups.append((mark+change["kind"], refs))
    for title, refs in groups:
        lines.append(title)
        for source in refs:
            role = source["section"].split()[-1].capitalize()
            lines.extend((f"  {role}    {source['text']}",
                          f"  {Path(source['path']).name}    bytes {source['offset']}-{source['offset']+source['length']-1}"))
        lines.append("")
    return "\n".join(lines)+"\nVerified artifact    "+data["artifact"][:20]


class NotesPanel:
    def __init__(self, parent, profile="notes"):
        self.profile = profile
        self.window = window = tk.Toplevel(parent)
        window.title("HexGenieOS   /   W28 Notes")
        window.configure(bg="#101926")
        self.pool = ThreadPoolExecutor(max_workers=2)
        self.interrupt = None
        self.target = None
        window.protocol("WM_DELETE_WINDOW", self.close)
        self.pending = None
        self.last = None
        tk.Label(window, text="W28   /   Deadline review", font=("Segoe UI", 18),
                 bg="#101926", fg="#93eee0").pack(anchor="w", padx=15, pady=8)
        tk.Label(window, text="Synthetic documents only    Â·    Local Notes queue    Â·    No model",
                 bg="#101926", fg="#e2eafa").pack(anchor="w", padx=15)
        self.jobs = ttk.Combobox(window, state="readonly", width=52)
        self.jobs.pack(anchor="w", padx=15, pady=8)
        self.buttons = {}
        for group in ((("status","Refresh"),("sample","New comparison"),("correct","Changed deadlines + citations"),
                       ("hold","Hold"),("resume","Resume")),
                      (("restart","Run all pending Notes"),("open","Checklist"),("slides","Slides"),("withdraw","Withdraw"))):
            bar = tk.Frame(window, bg="#101926")
            bar.pack(fill="x", padx=15)
            for command, label in group:
                b = ttk.Button(bar, text=label, command=lambda act=command:self.submit(act))
                self.buttons[command] = b
                b.pack(side="left", padx=(0, 5), pady=3)
        self.inspect = ttk.Button(bar, text="Inspect record", command=self.inspect_record)
        self.inspect.pack(side="left", padx=5, pady=3)
        self.state = tk.StringVar()
        tk.Label(window, textvariable=self.state, fg="#93eee0", bg="#101926").pack(anchor="w", padx=15)
        self.report = tk.Text(window, width=82, height=20, padx=14, pady=14, spacing1=3, bg="#1e2c40", fg="#e2eafa", wrap="word",
                              font=("Consolas", 10), state="disabled")
        self.report.pack(fill="both", expand=True, padx=15, pady=10)
        self.submit("status")

    def inspect_record(self):
        if self.pending or self.last is None:
            return
        viewer = tk.Toplevel(self.window)
        viewer.title("W28   /   Read-only receipt")
        text = tk.Text(viewer, bg="#101926", fg="#e2eafa", wrap="word")
        text.pack(fill="both", expand=True)
        text.insert("end",json.dumps(self.last, indent=2, ensure_ascii=False))
        text.configure(state="disabled")

    def submit(self, action):
        if self.pending:
            if action == "hold" and self.target and not self.interrupt:
                self.buttons["hold"].configure(state="disabled")
                self.state.set("Requesting hold   /   "+self.target)
                self.interrupt = self.pool.submit(hold_target, self.profile, self.target)
            return
        job = self.jobs.get().split(" ")[0]
        self.last = None
        self.state.set(f"Working   /   {action}   {job}")
        for widget in self.buttons.values():
            widget.configure(state="disabled")
        self.jobs.configure(state="disabled")
        self.target = job if action == "restart" else None
        if self.target:
            self.buttons["hold"].configure(state="normal")
        self.pending = self.pool.submit(invoke, self.profile, action, job)
        self.window.after(50, self.poll, action, job)

    def poll(self, action, job):
        if not self.pending.done() or (self.interrupt and not self.interrupt.done()):
            self.window.after(50, self.poll, action, job)
            return
        try:
            if self.interrupt:
                # A successful hold fences the running worker, which can surface as
                # a failed drain. Only a fresh typed status can confirm the hold.
                held = self.interrupt.result()
                drain_error = self.pending.exception()
                if drain_error and not str(drain_error).startswith("GENIE FAILURE Fenced "):
                    raise drain_error
                if held.get("state") != "HELD":
                    raise ValueError("Hold was not confirmed. Refresh to inspect the job.")
                # The drain report may have been computed before the control committed.
                self.interrupt = self.target = None
                self.pending = self.pool.submit(invoke, self.profile, "status", "")
                self.window.after(50, self.poll, "hold confirmation", job)
                return
            data = self.pending.result()
            if action == "hold confirmation" and not any(
                    r["job"] == job and r["state"] == "HELD" for r in data):
                raise ValueError("Hold changed. Refresh to inspect the current job.")
            if isinstance(data, list):
                values = [r["job"]+"   /   "+r["state"] for r in data]
                self.jobs.configure(values=values)
                self.jobs.set(next((v for v in values if v.startswith(job+" ")), values[-1] if values else ""))
            elif "job" in data:
                if action in ("open", "slides") and data["job"] != job:
                    raise ValueError("Target mismatch")
                self.jobs.set(data["job"])
            self.state.set("W28   /   "+action+"   /   "+self.jobs.get())
            text = describe(action, data)
            self.last = data
        except Exception as exc:
            self.state.set("Unavailable   /   "+action)
            text = str(exc)
        self.report.configure(state="normal")
        self.report.delete("1.0","end")
        self.report.insert("end", text)
        self.report.configure(state="disabled")
        self.pending = self.interrupt = self.target = None
        self.jobs.configure(state="readonly")
        for widget in self.buttons.values():
            widget.configure(state="normal")

    def close(self):
        if self.pending:
            self.state.set("Finishing the current W28 command")
            return
        self.pool.shutdown(wait=False)
        self.window.destroy()
