"""Meeting drafts for the local Forge desktop. Inputs are closed synthetic pairs."""
import sqlite3
import sys
import tkinter as tk
from tkinter import messagebox, ttk
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scaffold.workspace.meeting_sources import CHOICES, Library, manifest, notes


class MeetingPanel:
    def __init__(self, host):
        self.host = host
        self.library = Library(host.app)
        self.project = None
        try:
            self.pair, self.choice = self.library.selected()
            if self.library.allowed(self.pair, "project.read"):
                self.project = self.library.load(self.pair, self.choice)
        except Exception:
            self.library.index.close()
            raise
        w = self.window = tk.Toplevel(host.root, bg="#101926")
        w.title("Pantheon   /   Meeting prep")
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.bind("<Escape>", lambda _: self.close())
        self.title = ttk.Label(w, padding=12)
        self.title.pack(anchor="w")

        def button(parent, text, action):
            b = ttk.Button(parent, text=text, command=lambda: self.run(action))
            b.pack(side="left", padx=3)
            return b

        chooser = ttk.Frame(w)
        chooser.pack(fill="x", padx=12)
        self.source = ttk.Combobox(chooser, values=[p.title() for p in notes.PAIRS], state="readonly", width=10)
        self.source.current(notes.PAIRS.index(self.pair))
        self.source.pack(side="left")
        labels = {"C1":"date", "C2":"removed", "C3":"added"}
        options = ["   +   ".join(key + " " + labels[key] for key in keys) for keys in CHOICES]
        self.selection = ttk.Combobox(chooser, values=options, state="readonly", width=32)
        self.selection.current(self.choice)
        self.selection.pack(side="left", padx=6)
        self.load = button(chooser, "Open draft", self.choose)
        self.revoke = button(chooser, "Withdraw access", self.withdraw)
        bar = ttk.Frame(w)
        bar.pack(fill="x", padx=12, pady=(10,0))
        self.key = ttk.Combobox(bar, state="readonly", width=5)
        self.key.pack(side="left")
        self.entry = ttk.Entry(bar)
        self.entry.pack(side="left", fill="x", expand=True, padx=6)
        self.correct = button(bar, "Set date", lambda: self.edit("deadline"))
        self.revise = button(bar, "Revise source", lambda: self.edit("source"))
        self.task = button(bar, "Set task", lambda: self.edit("task"))
        ttk.Label(w, text="Use YYYY-MM-DD for dates. Revise source edits this draft's synthetic copy only."
                  ).pack(anchor="w", padx=12, pady=(5,0))
        viewport = ttk.Frame(w)
        viewport.pack(fill="both", expand=True, padx=12, pady=10)
        self.body = tk.Text(viewport, height=19, width=82, wrap="word", font=("Consolas", 10),
                            bg="#1e2c40", fg="#e2eafa", padx=12, pady=10)
        scroll = ttk.Scrollbar(viewport, command=self.body.yview)
        scroll.pack(side="right", fill="y")
        self.body.configure(yscrollcommand=scroll.set)
        self.body.pack(fill="both", expand=True)
        controls = ttk.Frame(w)
        controls.pack(fill="x", padx=10)
        self.deck = button(controls, "Build five slides", lambda: self.project.compose())
        self.layout = button(controls, "Switch layout", self.switch)
        self.undo = button(controls, "Undo", lambda: self.project.undo(self.current["revision"]))
        button(controls, "Refresh", lambda: None)
        self.status = ttk.Label(w, padding=12)
        self.status.pack(anchor="w")
        self.timer = None
        self.entry.focus_set()
        self.refresh()
        self.watch()

    def watch(self):
        if self.project and not self.library.allowed(self.pair, "project.read"):
            self.refresh()
        self.timer = self.window.after(100, self.watch)

    def choose(self):
        pair = self.source.get().lower()
        choice = self.selection.current()
        new = self.library.load(pair, choice)
        if self.project:
            self.project.db.close()
        self.project = new
        self.pair, self.choice = pair, choice
        self.entry.delete(0, "end")
        self.key.set("")

    def withdraw(self):
        if messagebox.askyesno("Withdraw " + self.pair.title(),
                f"Block all {self.pair.title()} drafts in this profile, including saved slides? "
                "This cannot be undone in Meeting prep.", parent=self.window):
            self.library.withdraw(self.pair)

    def edit(self, field):
        if field == "source":
            self.project.revise(self.current["revision"], self.key.get(), self.entry.get())
        else:
            self.project.edit(self.current["revision"], self.key.get(), **{field:self.entry.get()})
        self.entry.delete(0, "end")

    def switch(self):
        layout = ("checklist", "sources") if "slidePreview" in self.current["views"] else None
        self.project.save_layout(manifest(layout) if layout else manifest(), expected=self.current["app"])

    def run(self, action):
        try:
            if action != self.choose and (self.source.get().lower(), self.selection.current()) != (self.pair, self.choice):
                raise ValueError("Open the chosen draft before editing")
            action()
        except (ValueError, RuntimeError, PermissionError, sqlite3.Error, KeyError) as exc:
            self.refresh()
            self.status.configure(text="Could not apply change. " + str(exc)[:100])
        else:
            self.refresh()

    def refresh(self):
        self.body.configure(state="normal")
        self.body.delete("1.0", "end")
        keys = CHOICES[self.choice]
        self.title.configure(text=f"{self.pair.upper()}    /    {' + '.join(keys)}    /    Local synthetic draft")
        self.current = {"unavailable": True}
        if self.project and self.library.allowed(self.pair, "project.read"):
            try:
                self.current = self.project.open()
            except (ValueError, KeyError, sqlite3.Error):
                pass
        views = self.current.get("views", {})
        for control in (self.revoke, self.correct, self.task, self.revise, self.layout, self.undo):
            control.configure(state="normal" if views else "disabled")
        self.deck.configure(state="normal" if "slidePreview" in views else "disabled")
        self.key.configure(values=keys, state="readonly" if views else "disabled")
        self.entry.configure(state="normal")
        if not views:
            self.entry.delete(0, "end")
            self.entry.configure(state="disabled")
            self.key.set("")
            self.status.configure(text="Source unavailable")
        else:
            if self.key.get() not in keys:
                self.key.current(0)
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
        if self.project:
            self.project.db.close()
        self.library.index.close()
        self.window.destroy()
        self.host.meeting = None
