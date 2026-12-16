"""Private synthetic meeting draft for the Forge desktop."""
import sqlite3
import sys
import tkinter as tk
from tkinter import ttk
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scaffold.workspace.meeting_prep import Project, manifest
from poseidon import plain


class MeetingPanel:
    def __init__(self, host):
        self.host = host
        home = host.app.home
        path = home / "meeting.sqlite"
        if path.exists() or path.is_symlink():
            plain(path)
        self.db = sqlite3.connect(path, timeout=1)
        self.project = Project(self.db, self.allowed)
        try:
            if not self.db.execute("SELECT 1 FROM history").fetchone():
                self.project.start("harbor", ["C1", "C3"], manifest())
        except Exception:
            self.db.close()
            raise
        w = self.window = tk.Toplevel(host.root, bg="#101926")
        w.title("Pantheon   /   Meeting prep")
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.bind("<Escape>", lambda _: self.close())
        ttk.Label(w, text="HARBOR    /    Synthetic notes     +     Saved locally", padding=12).pack(anchor="w")
        bar = ttk.Frame(w)
        bar.pack(fill="x", padx=12)
        self.key = ttk.Combobox(bar, values=["C1","C3"], state="readonly", width=5)
        self.key.current(0)
        self.key.pack(side="left")
        self.entry = ttk.Entry(bar)
        self.entry.pack(side="left", fill="x", expand=True, padx=6)
        def button(parent, text, action):
            b = ttk.Button(parent, text=text, command=lambda: self.run(action))
            b.pack(side="left", padx=3)
            return b
        self.correct = button(bar, "Set date (YYYY-MM-DD)", lambda: self.edit("deadline"))
        self.task = button(bar, "Set task", lambda: self.edit("task"))
        viewport = ttk.Frame(w)
        viewport.pack(fill="both", expand=True, padx=12, pady=10)
        self.body = tk.Text(viewport, height=22, width=82, wrap="word", font=("Consolas", 10),
                            bg="#1e2c40", fg="#e2eafa", padx=12, pady=10)
        scroll = ttk.Scrollbar(viewport, command=self.body.yview)
        scroll.pack(side="right", fill="y")
        self.body.configure(yscrollcommand=scroll.set)
        self.body.pack(fill="both", expand=True)
        controls = ttk.Frame(w)
        controls.pack(fill="x", padx=10)
        self.deck = button(controls, "Build five slides", self.project.compose)
        self.layout = button(controls, "Switch layout", self.switch)
        self.undo = button(controls, "Undo", lambda: self.project.undo(self.current["revision"]))
        button(controls, "Refresh", lambda: None)
        self.status = ttk.Label(w, padding=12)
        self.status.pack(anchor="w")
        self.timer = None
        self.entry.focus_set()
        self.refresh()
        self.watch()

    def allowed(self, pair, scope):
        try:
            self.host.app.check_stop()
        except Exception:
            return False
        return pair == "harbor" and scope in ("project.read", "draft.write", "renderer.available")

    def watch(self):
        if not self.allowed("harbor", "project.read"):
            self.refresh()
        self.timer = self.window.after(350, self.watch)

    def edit(self, field):
        self.project.edit(self.current["revision"], self.key.get(), **{field:self.entry.get()})
        self.entry.delete(0, "end")

    def switch(self):
        layout = ("checklist", "sources") if "slidePreview" in self.current["views"] else None
        self.project.save_layout(manifest(layout) if layout else manifest(), expected=self.current["app"])

    def run(self, action):
        try:
            action()
        except (ValueError, RuntimeError, PermissionError, sqlite3.Error, KeyError) as exc:
            self.refresh()
            self.status.configure(text="Could not apply change. " + str(exc)[:100])
        else:
            self.refresh()

    def refresh(self):
        self.body.configure(state="normal")
        self.body.delete("1.0", "end")
        self.current = self.project.open()
        views = self.current.get("views", {})
        self.deck.configure(state="normal" if "slidePreview" in views else "disabled")
        if not views:
            self.entry.delete(0, "end")
            self.status.configure(text="Source unavailable")
        else:
            self.status.configure(text=f"Revision {self.current['revision']}   /   Saved   /   No model calls")
            for name, rows in views.items():
                if name == "slidePreview":
                    self.body.insert("end", rows["markdown"] if rows else "Build slides to preview this revision.")
                    continue
                self.body.insert("end", name.upper() + "\n")
                for row in rows:
                    text = row.get("fact", row.get("task"))
                    if row.get("conflict"):
                        text += "   [Review date change]"
                    self.body.insert("end", row["id"] + "   " + text + "\n")
                    if name == "sources":
                        self.body.insert("end", "\n".join(row["sources"]) + "\n")
                self.body.insert("end", "\n")
        self.body.configure(state="disabled")

    def close(self):
        if self.timer:
            self.window.after_cancel(self.timer)
        self.db.close()
        self.window.destroy()
        self.host.meeting = None
