"""Local Hephaestus workbench. No server, network, model or desktop automation."""
import base64
import io
import json
import os
from pathlib import Path
import sys
import tkinter as tk
from tkinter import filedialog, ttk

from PIL import Image, ImageTk

sys.path.insert(0, str(Path(__file__).resolve().parent))
from poseidon import Forge, HOME, ROOT, PROVIDER, available, digest, recipe, require

INK = "#101926"
SEA = "#93eee0"
TEXT = "#e2eafa"
PANEL = "#1e2c40"


class Desk:
    def __init__(self, root, home=HOME):
        self.root = root
        self.app = Forge(home)
        self.notes = None
        self.job = self.app.store.get("poseidon/latest")
        self.running = False
        self.timer = None
        self.paths = []
        self.selecting = False
        self.portraits = json.JSONDecoder().raw_decode(
            (ROOT / "scaffold/interface/poses.mts").read_text().split("=", 1)[1])[0]
        root.title("HexGenieOS   /   Forge")
        root.configure(bg=INK)
        root.minsize(760, 540)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Escape>", lambda _: self.guard(self.stop))
        root.bind("<Control-s>", lambda _: self.guard(self.save))
        root.bind("<Control-Return>", lambda _: self.guard(self.run))
        root.columnconfigure(1, weight=1)
        root.rowconfigure(1, weight=1)
        def label(parent, text, size=11, fg=TEXT):
            return tk.Label(parent, text=text, font=("Segoe UI", size), fg=fg, bg=INK, anchor="w")
        def button(parent, text, callback):
            b = ttk.Button(parent, text=text, command=lambda: self.guard(callback))
            b.pack(side="left", padx=(0, 6), pady=5)
            return b
        def line(parent):
            box = tk.Frame(parent, bg=INK)
            box.pack(fill="x")
            return box
        label(root, "  PANTHEON     /     FORGE                                      LOCAL   ·   CPU   ·   MODELS OFF", 11, SEA
              ).grid(row=0, columnspan=2, sticky="ew", padx=14, pady=(16, 4))
        left = tk.Frame(root, bg=INK)
        left.grid(row=1, column=0, sticky="nsw", padx=22)
        right = tk.Frame(root, bg=INK)
        right.grid(row=1, column=1, sticky="nsew", padx=(0, 22))
        self.face = label(left, "", 10, SEA)
        self.face.configure(font=("Consolas", 10), justify="left", height=6)
        self.face.pack(anchor="w")
        self.name = label(left, "", 18)
        self.name.pack(anchor="w")
        self.orb("craft")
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
        label(left, PROVIDER if available() else "Pillow pin unavailable", 9).pack(anchor="w")
        label(left, "Decode → fit → encode → reopen", 10).pack(anchor="w")
        self.heading = label(right, "Review", 16)
        self.heading.pack(anchor="w", pady=10)
        self.preview = tk.Label(right, bg=PANEL, fg=SEA, text="Select a still or folder", font=("Segoe UI", 13))
        self.preview.pack(fill="both", expand=True)
        self.results = tk.Listbox(right, height=8, width=45, bg=PANEL, fg=TEXT, relief="flat",
                                  font=("Consolas", 10), exportselection=False, selectbackground="#28556c")
        self.results.pack(fill="x", pady=(10, 0))
        self.results.bind("<<ListboxSelect>>", lambda _: self.guard(self.inspect))
        bar = line(right)
        button(bar, "Export checked files", self.export)
        button(bar, "Open review folder", lambda: os.startfile(self.app.home))
        self.status = label(root, "Ready   /   Ctrl+Enter runs the tile   ·   Esc stops after the current image", 10, SEA)
        self.status.grid(row=2, columnspan=2, sticky="ew", padx=22, pady=14)
        if self.job:
            self.show(self.app.replay(self.job))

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
            self.app.save(self.spec)
            self.load(recipe(int(w), int(h), fmt, self.spec))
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
        self.job = self.app.start(self.paths, self.spec)
        self.continue_job()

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
            row = self.app.step(self.job)
            self.running = row["state"] == "RUNNING"
            self.show(row)
            if self.running:
                self.timer = self.root.after(20, self.tick)
        except Exception as exc:
            self.running = False
            self.status.configure(text=str(exc)[:100])

    def stop(self, revoke=False):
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
        self.heading.configure(text=f"{row['state']}    {row['cursor']} / {len(row['inputs'])}")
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

    def history(self):
        require(self.job, "No history yet")
        window = tk.Toplevel(self.root)
        window.title("Replay   /   read only")
        view = tk.Text(window, width=86, height=28, bg=INK, fg=TEXT, wrap="word")
        view.pack(fill="both", expand=True)
        job = self.job
        visited = set()
        while job:
            require(job not in visited, "History cycle")
            visited.add(job)
            row = self.app.replay(job)
            view.insert("end", json.dumps(row, indent=2, ensure_ascii=False) + "\n")
            job = row["parent"]
        view.configure(state="disabled")

    def export(self):
        self.idle()
        require(self.job and not self.selecting, "Run the selected inputs first")
        row = self.app.replay(self.job)
        paths = [self.app.export(self.job, i) for i, r in enumerate(row["results"]) if r["ok"]]
        self.status.configure(text=f"{len(paths)} checked files in review folder   /   {row['state']}")

    def open_notes(self):
        from notes_panel import NotesPanel
        if self.notes and self.notes.window.winfo_exists():
            self.notes.window.lift()
        else:
            self.notes = NotesPanel(self.root)

    def close(self):
        if self.notes and self.notes.window.winfo_exists():
            self.notes.close()
            if self.notes.pending:
                return
        self.stop()
        self.app.close()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    Desk(root)
    root.mainloop()
