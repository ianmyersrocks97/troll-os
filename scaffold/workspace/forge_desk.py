"""Local Hephaestus workbench. No server, network, model or desktop automation."""
import base64
from concurrent.futures import ThreadPoolExecutor
from threading import Event
import io
import json
import math
import re
import os
from pathlib import Path
import sys
import tkinter as tk
from tkinter import filedialog, ttk

from PIL import Image, ImageTk

sys.path.insert(0, str(Path(__file__).resolve().parent))
import seat_sheet
from poseidon import Forge, HOME, ROOT, PROVIDER, available, digest, plain, recipe, require

INK = "#101926"
SEA = "#93eee0"
TEXT = "#e2eafa"
PANEL = "#1e2c40"


def request_tile(text):
    """Closed local grammar. Only dimensions and a format reach the draft."""
    clean = " ".join(text.lower().split()).rstrip(".")
    if clean in ("make a resize-and-export tool", "make a resize and export tool"):
        return 800, 800, "PNG"
    match = re.fullmatch(
        r"(?:fit|resize)(?: a proportional)? (png|jpeg|jpg)(?: inside| to)? "
        r"([0-9]{1,4}) *(?:x|\u00d7) *([0-9]{1,4})(?: without upscaling)?", clean)
    require(match, "Try Fit PNG inside 800 x 800 or Resize JPEG to 640 x 480")
    fmt, w, h = match.groups()
    recipe(int(w), int(h), fmt.upper().replace("JPG", "JPEG"))
    return int(w), int(h), fmt.upper().replace("JPG", "JPEG")


def style_controls(root):
    theme = ttk.Style(root)
    theme.theme_use("clam")
    theme.configure(".", font=("Segoe UI", 10), background=INK, foreground=TEXT)
    theme.configure("TButton", background=PANEL, foreground=TEXT, bordercolor="#38506a",
                    lightcolor=PANEL, darkcolor=PANEL, focuscolor=SEA, padding=(7, 4), width=-6)
    theme.map("TButton", background=[("pressed", "#18576a"), ("active", "#275068")],
              foreground=[("disabled", "#8b9eb5")], bordercolor=[("focus", SEA), ("active", SEA)])
    theme.configure("Primary.TButton", background=SEA, foreground=INK, lightcolor=SEA, darkcolor=SEA,
                    bordercolor=SEA, font=("Segoe UI Semibold", 10))
    theme.map("Primary.TButton", background=[("active", "#bcfff3"), ("pressed", "#61cabb")],
              foreground=[("disabled", "#355b60")], bordercolor=[("focus", TEXT)])
    for control in ("TEntry", "TCombobox"):
        theme.configure(control, fieldbackground=PANEL, foreground=TEXT, insertcolor=SEA,
                        background=PANEL, arrowcolor=SEA, bordercolor="#38506a", padding=(5, 4))
        theme.map(control, fieldbackground=[("readonly", PANEL)], foreground=[("readonly", TEXT)],
                  bordercolor=[("focus", SEA)], background=[("active", "#275068")])
    root.option_add("*TCombobox*Listbox.background", PANEL)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)


class Desk:
    def __init__(self, root, home=HOME):
        self.root = root
        style_controls(root)
        self.app = Forge(home)
        self.notes = self.meeting = None
        self.job = self.app.store.get("poseidon/latest")
        self.running = False
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.cancel_read = None
        self.pending = None
        self.timer = None
        self.delay = self.menu = None
        self.paths = []
        self.selecting = False
        self.portraits = json.JSONDecoder().raw_decode(
            (ROOT / "scaffold/interface/poses.mts").read_text().split("=", 1)[1])[0]
        root.title("HexGenieOS   /   Forge")
        root.configure(bg=INK)
        root.minsize(820, 640)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Escape>", lambda _: self.guard(self.escape))
        root.bind("<F2>", lambda _: self.open_menu(False))
        root.bind("<Control-s>", lambda _: self.guard(self.save))
        root.bind("<Control-Return>", lambda _: self.guard(self.run))
        root.columnconfigure(1, weight=1)
        root.rowconfigure(1, weight=1)
        def label(parent, text, size=11, fg=TEXT):
            return tk.Label(parent, text=text, font=("Segoe UI", size), fg=fg, bg=INK, anchor="w")
        def button(parent, text, callback):
            style = "Primary.TButton" if text in ("Apply", "Run", "Export checked files") else "TButton"
            b = ttk.Button(parent, text=text, style=style, command=lambda: self.guard(callback))
            b.pack(side="left", padx=(0, 6), pady=4, expand=parent.master == left, fill="x")
            return b
        def line(parent):
            box = tk.Frame(parent, bg=INK)
            box.pack(fill="x")
            return box
        label(root, "  PANTHEON     /     FORGE                                     LOCAL   ·   CPU   ·   NO INFERENCE", 11, SEA
              ).grid(row=0, columnspan=2, sticky="ew", padx=14, pady=(16, 4))
        left = tk.Frame(root, bg=INK)
        left.grid(row=1, column=0, sticky="nsw", padx=22)
        right = tk.Frame(root, bg=INK)
        right.grid(row=1, column=1, sticky="nsew", padx=(0, 22))
        self.face = label(left, "", 10, SEA)
        self.face.configure(font=("Consolas", 10), justify="left", height=6)
        self.face.pack(anchor="w")
        self.face.configure(cursor="hand2", takefocus=True, highlightcolor=SEA, highlightthickness=1,
                            highlightbackground=INK)
        self.face.bind("<ButtonPress-1>", self.begin_hold)
        self.face.bind("<ButtonRelease-1>", self.release)
        self.face.bind("<Return>", lambda _: self.open_menu(False))
        self.name = label(left, "", 18)
        self.name.pack(anchor="w")
        self.orb("craft")
        self.name.configure(cursor="hand2")
        self.name.bind("<Button-1>", lambda _:self.guard(self.sheet))
        label(left, "Resize & export", 14, SEA).pack(anchor="w", pady=(12, 0))
        label(left, "Fit inside  ·  never enlarge", 10).pack(anchor="w")
        params = line(left)
        self.fields = [tk.StringVar(root) for _ in range(3)]
        for i in range(2):
            ttk.Entry(params, textvariable=self.fields[i], width=7).pack(side="left", pady=8)
            label(params, " × " if not i else " px   ").pack(side="left")
        ttk.Combobox(params, values=["PNG", "JPEG"], state="readonly",
                     width=6, textvariable=self.fields[2]).pack(side="left")
        self.version = label(left, "", 10, SEA)
        self.version.pack(anchor="w")
        self.load(self.app.tile())
        bar = line(left)
        button(bar, "Save tile", self.save)
        button(bar, "Restore parent", self.restore)
        label(left, "Selected stills only  ·  local review", 10).pack(anchor="w", pady=(12, 0))
        bar = line(left)
        button(bar, "Choose files", lambda: self.choose(False))
        button(bar, "Folder", lambda: self.choose(True))
        bar = line(left)
        self.go = button(bar, "Run", self.run)
        self.halt = button(bar, "Stop", self.stop)
        self.resume = button(bar, "Resume", self.continue_job)
        bar = line(left)
        button(bar, "Revoke", self.revoke)
        button(bar, "History", self.history)
        button(bar, "Back", self.back)
        bar = line(left)
        button(bar, "Reuse inputs", self.reuse)
        button(bar, "W28 Notes", self.open_notes)
        button(bar, "Skills", self.sheet)
        label(left, PROVIDER if available() else "Pillow pin unavailable", 9).pack(anchor="w")
        label(left, "Decode → fit → encode → reopen", 10).pack(anchor="w")
        label(right, "Ask Hephaestus   /   edit the draft", 11, SEA).pack(anchor="w", pady=(8, 0))
        bar = line(right)
        self.request = tk.StringVar(root, value="Make a resize-and-export tool")
        entry = ttk.Entry(bar, textvariable=self.request)
        entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
        entry.bind("<Return>", lambda _: self.guard(self.compose))
        self.apply = button(bar, "Apply", self.compose)
        self.meeting_button = button(bar, "Meeting prep", self.open_meeting)
        self.heading = label(right, "Review", 16)
        self.heading.pack(anchor="w", pady=10)
        self.preview = tk.Label(right, bg=PANEL, fg=SEA, text="Select a still or folder", font=("Segoe UI", 13))
        self.preview.pack(fill="both", expand=True)
        self.results = tk.Listbox(right, height=7, width=45, bg=PANEL, fg=TEXT, relief="flat",
                                  highlightbackground=PANEL, highlightcolor=SEA,
                                  font=("Consolas", 10), exportselection=False, selectbackground="#28556c")
        self.results.pack(fill="x", pady=(10, 0))
        self.results.bind("<<ListboxSelect>>", lambda _: self.guard(self.inspect))
        bar = line(right)
        button(bar, "Export checked files", self.export)
        button(bar, "Open review folder", self.open_review)
        self.status = label(root, "Ready   /   F2 or hold the portrait for controls   ·   Esc stops after the current image", 10, SEA)
        self.status.grid(row=2, columnspan=2, sticky="ew", padx=22, pady=14)
        if self.job:
            self.show(self.app.replay(self.job))

    def compose(self):
        self.idle()
        for var, value in zip(self.fields, request_tile(self.request.get())):
            var.set(value)
        self.orb("image")
        self.status.configure(text="Draft ready   /   Choose inputs, then Run to save and check the result")

    def escape(self):
        if self.menu or self.delay:
            self.dismiss()
        else:
            self.stop()

    def begin_hold(self, event):
        self.dismiss()
        self.anchor = event.x_root, event.y_root
        self.delay = self.root.after(1000, lambda: self.open_menu(True))

    def dismiss(self):
        if self.delay:
            self.root.after_cancel(self.delay)
            self.delay = None
        if self.menu:
            self.menu.destroy()
            self.menu = None
            self.face.focus_set()

    def open_menu(self, held):
        if self.menu:
            return
        self.delay = None
        self.shortcuts = [("Choose",lambda:self.choose(False)),("Save",self.save),("History",self.history),
                          ("Back",self.back),("Stop",self.stop),("Notes",self.open_notes)]
        if not held:
            self.anchor = (self.root.winfo_rootx()+self.root.winfo_width()//2,
                           self.root.winfo_rooty()+self.root.winfo_height()//2)
        x, y = self.anchor
        menu = self.menu = tk.Toplevel(self.root)
        menu.overrideredirect(True)
        menu.transient(self.root)
        menu.geometry(f"310x254+{x-155}+{y-127}")
        menu.configure(bg=PANEL)
        menu.bind("<Escape>", lambda _: self.dismiss())
        for i,(title,fn) in enumerate(self.shortcuts):
            angle = math.tau*i/len(self.shortcuts)
            b = ttk.Button(menu, text=title, width=9, command=lambda f=fn:self.pick(f))
            b.place(x=155+round(105*math.sin(angle)), y=127-round(96*math.cos(angle)), anchor="center")
            b.bind("<Return>",lambda _,f=fn:self.pick(f))
            if i==0 and not held:
                menu.after_idle(b.focus_set)
        ttk.Button(menu,text="Cancel",command=self.dismiss).place(relx=.5,rely=.5,anchor="center")

    def pick(self, callback):
        self.dismiss()
        self.guard(callback)

    def release(self, event):
        if self.menu:
            x, y = event.x_root-self.anchor[0], event.y_root-self.anchor[1]
            if 32 <= math.hypot(x,y) <= 155:
                index = round(math.atan2(x,-y)*len(self.shortcuts)/math.tau)%len(self.shortcuts)
                self.pick(self.shortcuts[index][1])
                return
        self.dismiss()

    def guard(self, fn):
        try:
            fn()
        except Exception as exc:
            self.status.configure(text=str(exc)[:105])

    def orb(self, seat):
        self.face.configure(text="\n".join(self.portraits[seat]))
        self.name.configure(text="Hephaestus" if seat == "craft" else "Poseidon")

    def load(self, spec):
        self.spec = spec
        for var, key in zip(self.fields, ("width", "height", "format")):
            var.set(spec[key])
        self.version.configure(text=f"v{spec['version']}   /   {digest(spec)[:12]}")

    def save(self):
        w, h, fmt = [v.get() for v in self.fields]
        if (int(w), int(h), fmt) != (self.spec["width"], self.spec["height"], self.spec["format"]):
            updated = seat_sheet.edit(self.spec, width=int(w), height=int(h), format=fmt)
            self.app.save(self.spec)
            self.load(updated)
        self.app.save(self.spec)
        self.status.configure(text="Saved locally   /   Existing jobs keep their original version")

    def restore(self):
        require(self.spec["parent"], "Already at the first version")
        self.load(self.app.store.read_artifact("artifacts/" + self.spec["parent"] + ".json"))
        self.save()

    def idle(self):
        require(not self.running, "Stop the current batch first")

    def choose(self, folder):
        self.idle()
        if folder:
            name = filedialog.askdirectory()
            if not name:
                return
            paths = sorted(p for p in Path(name).iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg"))
        else:
            paths = list(map(Path, filedialog.askopenfilenames(filetypes=[("Stills", "*.png *.jpg *.jpeg")])))
        if paths:
            self.selecting = True
            self.paths = paths
            self.results.delete(0, "end")
            for p in paths:
                self.results.insert("end", "INPUT   " + p.name)
            self.preview.configure(image="", text=f"{len(paths)} selected")
            self.heading.configure(text="New batch")
            self.status.configure(text="Run saves a local snapshot for restart. Originals stay in place.")

    def run(self):
        self.idle()
        require(self.paths, "Choose files or a folder first")
        if self.job:
            require(self.app.replay(self.job)["state"] not in ("RUNNING", "QUEUED", "HELD"),
                    "Resume or revoke the unfinished job first")
        self.save()
        require(available(), "Image provider unavailable")
        self.running = True
        self.orb("image")
        self.heading.configure(text="Checking local inputs")
        self.status.configure(text="Checking file sizes and decoding stills. Esc cancels import.")
        self.cancel_read = Event()
        self.pending = self.pool.submit(self.app.read_inputs, tuple(self.paths), self.cancel_read.is_set)
        self.timer = self.root.after(10, self.imported, self.spec, self.job)

    def imported(self, spec, parent):
        if not self.pending.done():
            self.timer = self.root.after(10, self.imported, spec, parent)
            return
        self.timer = self.cancel_read = None
        self.running = False
        future, self.pending = self.pending, None
        try:
            self.job = self.app.queue_inputs(future.result(), spec, parent)
            self.continue_job()
        except Exception as exc:
            self.heading.configure(text="Import stopped")
            self.status.configure(text=str(exc)[:105])

    def reuse(self):
        self.idle()
        require(self.job and not self.selecting, "Review the current batch first")
        self.save()
        self.job = self.app.reuse(self.job, self.spec)
        self.continue_job()

    def continue_job(self):
        self.idle()
        require(self.job, "No job to resume")
        row = self.app.claim(self.job)
        self.running = True
        self.orb("image")
        self.show(row)
        self.timer = self.root.after(1, self.tick)

    def tick(self):
        self.timer = None
        try:
            if self.pending is None:
                self.pending = self.pool.submit(self.app.prepare_step(self.job))
            if not self.pending.done():
                self.timer = self.root.after(10, self.tick)
                return
            future, self.pending = self.pending, None
            row = self.app.finish_step(*future.result())
            self.running = row["state"] == "RUNNING"
            self.show(row)
            if self.running:
                self.timer = self.root.after(20, self.tick)
        except Exception as exc:
            self.running = False
            self.status.configure(text=str(exc)[:100])

    def stop(self, revoke=False):
        if self.cancel_read:
            self.cancel_read.set()
            self.cancel_read = None
            self.heading.configure(text="Import cancelled")
            self.status.configure(text="No new batch saved")
        if self.pending:
            self.pending.cancel()
            self.pending = None
        if self.timer:
            self.root.after_cancel(self.timer)
            self.timer = None
        self.running = False
        if self.job and self.app.replay(self.job)["state"] in ("RUNNING", "QUEUED", "HELD"):
            self.show(self.app.stop(self.job, revoke))

    def revoke(self):
        self.stop(True)

    def back(self):
        self.stop()
        self.orb("craft")

    def show(self, row):
        self.selecting = False
        title = {"ACCEPTED":"Checked", "FAILED":"Needs review", "RUNNING":"Working",
                 "WITHDRAWN":"Revoked", "HELD":"Paused"}.get(row["state"], "Waiting")
        self.heading.configure(text=f"{title}    {row['cursor']} / {len(row['inputs'])}",
                               fg="#ffc494" if row["state"] == "FAILED" else TEXT)
        self.results.delete(0, "end")
        for r in row["results"]:
            detail = "%d × %d" % tuple(r["size"]) if r["ok"] else r["error"]
            self.results.insert("end", r["name"] + "   /   " + detail)
        if row["state"] == "WITHDRAWN":
            self.preview.configure(image="", text="Permission revoked")
        elif row["results"]:
            self.results.selection_set("end")
            self.results.see("end")
            self.inspect()
        else:
            self.preview.configure(image="", text="Waiting for first result")
        self.status.configure(text=f"Live   /   {row['job'][:10]}   ·   event {row['event_cursor']}   ·   "
                                   f"v{row['spec']['version']}   ·   {row['spec']['format']}   ·   {row['state']}")

    def inspect(self):
        if not self.job or not self.results.curselection():
            return
        i = self.results.curselection()[0]
        if self.selecting:
            return
        row = self.app.replay(self.job)
        require(row["state"] != "WITHDRAWN", "Permission revoked")
        r = row["results"][i]
        if not r["ok"]:
            self.preview.configure(image="", text=r["error"] + "\nChoose a repaired source and run again")
            return
        data = base64.b64decode(self.app.store.read_artifact(r["ref"]), validate=True)
        with Image.open(io.BytesIO(data)) as image:
            image.thumbnail((390, 240))
            self.photo = ImageTk.PhotoImage(image)
        self.preview.configure(image=self.photo, text="")

    def records(self):
        job = self.job
        visited = set()
        while job:
            require(job not in visited, "History cycle")
            visited.add(job)
            row = self.app.replay(job)
            yield row
            job = row["parent"]

    def sheet(self):
        window = tk.Toplevel(self.root)
        window.title("Pantheon   /   Skills")
        window.configure(bg=INK)
        view = tk.Text(window, width=72, height=22, bg=INK, fg=TEXT, relief="flat", wrap="word",
                       font=("Segoe UI", 11), padx=18, pady=14)
        view.pack(fill="both",expand=True)
        view.tag_configure("title", foreground=SEA, font=("Segoe UI", 15, "bold"))
        bar = tk.Frame(window, bg=INK)
        bar.pack(fill="x",padx=12,pady=10)
        key = "poseidon/preferences"

        def refresh():
            records = list(self.records())
            report = self.notes.last if self.notes and self.notes.window.winfo_exists() else None
            reports = [report] if isinstance(report, dict) and "passages" in report else []
            state = seat_sheet.project(forge_rows=records, notes_reports=reports, draft=self.spec,
                                      affinity=self.app.store.get(key, {}), ready=available(),
                                      revoked=bool(records and records[0]["state"] == "WITHDRAWN"))
            view.configure(state="normal")
            view.delete("1.0", "end")
            for name, title in (("forge","Poseidon   /   Images"), ("notes","W28   /   Notes")):
                row = state[name]
                view.insert("end", title+"\n", "title")
                ids = row["checked_ids"]
                view.insert("end", f"{len(ids)} of {row['total']} checked   /   Tree v{row['tree_version']}\n")
                view.insert("end", ", ".join(ids) if ids else "No checked skills in this view")
                for field in ("provider", "scope", "hardware_ceiling", "ready", "revoked",
                              "affinity", "learning_history"):
                    value = row[field]
                    if value is None:
                        value = "Unknown"
                    view.insert("end", "\n"+field.replace("_"," ").capitalize()+"    "+str(value))
                view.insert("end","\n\n")
            view.configure(state="disabled")

        def preference(action):
            self.app.check_stop()
            if action == "apply":
                prefs = self.app.store.get(key,{})
                require(prefs, "No saved preference")
                for field, name in zip(self.fields, ("width","height","format")):
                    field.set(prefs[name])
            else:
                prefs = seat_sheet.reset_affinity() if action == "reset" else {
                    name:self.spec[name] for name in ("width","height","format")}
                self.app.store.set(key, prefs)
            refresh()

        for title, action in [("Remember saved settings","save"), ("Use preference","apply"), ("Reset preference","reset")]:
            ttk.Button(bar, text=title, command=lambda a=action:self.guard(lambda: preference(a))).pack(
                side="left", padx=4)
        refresh()
        return window

    def history(self):
        require(self.job, "No history yet")
        window = tk.Toplevel(self.root)
        window.title("Replay   /   read only")
        view = tk.Text(window, width=86, height=28, bg=INK, fg=TEXT, wrap="word")
        view.pack(fill="both", expand=True)
        view.tag_configure("title", foreground=SEA, font=("Segoe UI", 13, "bold"))
        view.tag_configure("failure", foreground="#ffc494")
        records = list(self.records())
        for row in records:
            job = row["job"]
            spec = row["spec"]
            view.insert("end", f"  v{spec['version']}   {spec['width']} x {spec['height']}   "
                        f"{spec['format']}    /    {row['state']}\n", "title")
            view.insert("end", f"  {job}    event {row['event_cursor']}    attempt {row['generation']}\n")
            view.insert("end", "  " + spec["provider"] + "\n")
            for r in row["results"]:
                if r["ok"]:
                    view.insert("end", f"  {r['name']}   {r['original']} to {r['size']}   {r['ms']} ms\n")
                else:
                    view.insert("end", f"  {r['name']}   {r['error']}\n", "failure")
            view.insert("end", "\n")
        view.insert("end", "  Inspect job records and hashes\n", "title")
        view.insert("end", json.dumps(records, indent=2, ensure_ascii=False))
        view.configure(state="disabled")

    def export(self):
        self.idle()
        require(self.job and not self.selecting, "Run the selected inputs first")
        row = self.app.replay(self.job)
        paths = [self.app.export(self.job, i) for i, r in enumerate(row["results"]) if r["ok"]]
        self.status.configure(text=f"{len(paths)} checked files in review folder   /   {row['state']}")

    def open_review(self):
        plain(self.app.review)
        os.startfile(self.app.review)

    def open_meeting(self):
        from meeting_panel import MeetingPanel
        if self.meeting:
            self.meeting.window.lift()
        else:
            self.meeting = MeetingPanel(self)

    def open_notes(self):
        from notes_panel import NotesPanel
        if self.notes and self.notes.window.winfo_exists():
            self.notes.window.lift()
        else:
            self.notes = NotesPanel(self.root)

    def close(self):
        if self.meeting:
            self.meeting.close()
        if self.notes and self.notes.window.winfo_exists():
            self.notes.close()
            if self.notes.pending:
                return
        self.dismiss()
        self.stop()
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.app.close()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    Desk(root)
    root.mainloop()
