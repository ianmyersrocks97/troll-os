"""Pantheon desktop client. All work, including review and save, goes through v1."""
from pathlib import Path
import sys
import threading

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Pango

HERE = Path("/usr/lib/hexgenie/scaffold/workspace")
if Path(__file__).resolve().parent != HERE or not sys.flags.isolated or not sys.dont_write_bytecode:
    sys.exit("Launch Pantheon from the installed desktop entry.")
sys.path.insert(0, str(HERE))
from linux_genie import QUESTIONS, approved_question, call, release

release()


class Desk(Gtk.Window):
    def __init__(self):
        super().__init__(title="Pantheon · Local notes")
        self.set_default_size(790, 650)
        self.set_border_width(20)
        self.connect("destroy", Gtk.main_quit)
        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.add(self.body)
        self.task = None
        self.health = self.label("HexGenieOS v1 candidate    ·    Offline    ·    Checking HIVE…")
        self.activity = self.label("Last task")
        row = self.row()
        self.resume = self.button(row, "_Resume", "resume")
        self.cancel = self.button(row, "_Cancel", "cancel")
        self.refresh = self.button(row, "Re_fresh", "health")
        self.label("Ask Genie    ·    Offline sources    v1.md    +    v2.md")
        self.question = Gtk.Entry()
        self.question.get_accessible().set_name("Ask Genie")
        self.question.set_max_length(200)
        self.question.set_text(QUESTIONS["compare"])
        self.body.pack_start(self.question, False, False, 0)
        row = self.row()
        self.recipe = Gtk.ComboBoxText()
        self.recipe.get_accessible().set_name("Recipe")
        self.recipe.append("compare", "Compare deadlines")
        self.recipe.append("checklist", "Make checklist")
        self.recipe.set_active(0)
        self.recipe.connect("changed", lambda box: self.question.set_text(QUESTIONS[box.get_active_id()]))
        row.pack_start(self.recipe, False, False, 0)
        self.pause = Gtk.CheckButton.new_with_mnemonic("_Pause after retrieval")
        self.pause.set_active(True)
        row.pack_start(self.pause, False, False, 0)
        self.start = self.button(row, "_Start offline", "start")
        self.review = self.button(self.row(), "Show _exact passages", "review")
        self.label("Markdown")
        scroll = Gtk.ScrolledWindow()
        self.editor = Gtk.TextView()
        self.editor.get_accessible().set_name("Editable Markdown")
        self.editor.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.editor.set_accepts_tab(False)
        self.editor.set_monospace(True)
        self.editor.set_left_margin(10)
        self.editor.set_top_margin(10)
        scroll.add(self.editor)
        self.body.pack_start(scroll, True, True, 0)
        row = self.row()
        self.save = self.button(row, "Sa_ve", "save")
        self.reopen = self.button(row, "Re_open", "reopen")
        self.hash = self.label("")
        self.hash.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        self.hash.set_selectable(True)
        self.status = self.label("")
        css = Gtk.CssProvider()
        css.load_from_data(b"*:focus {outline: 3px solid #006edb; outline-offset: -3px;}")
        Gtk.StyleContext.add_provider_for_screen(self.get_screen(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.show_all()
        self.send("health")

    def row(self):
        row = Gtk.Box(spacing=12)
        self.body.pack_start(row, False, False, 0)
        return row

    def label(self, text):
        item = Gtk.Label(label=text, xalign=0)
        item.set_line_wrap(True)
        self.body.pack_start(item, False, False, 0)
        return item

    def button(self, row, caption, action):
        b = Gtk.Button.new_with_mnemonic(caption)
        b.connect("clicked", lambda _: self.send(action))
        row.pack_start(b, False, False, 0)
        return b

    def send(self, op):
        if op not in ("health", "start") and not self.task:
            self.status.set_text("Start a local task or refresh HIVE.")
            return
        if op == "start" and not approved_question(self.recipe.get_active_id(), self.question.get_text()):
            self.question.set_text(QUESTIONS[self.recipe.get_active_id()])
            self.status.set_text("Only the restored offline question is available. Review it before starting.")
            self.question.grab_focus()
            return
        buf = self.editor.get_buffer()
        if buf.get_modified() and op in ("health", "start", "reopen"):
            prompt = Gtk.MessageDialog(transient_for=self, modal=True, buttons=Gtk.ButtonsType.YES_NO,
                                       text="Discard unsaved edits?")
            answer = prompt.run()
            prompt.destroy()
            if answer != Gtk.ResponseType.YES:
                return
        request = dict(v=1, op=op)
        if op == "start":
            request.update(recipe=self.recipe.get_active_id(), question=self.question.get_text(),
                           scope="offline-project-documents-v1",
                           sources=["v1.md", "v2.md"])
        elif op != "health":
            request.update(job=self.task["job"])
            if op == "save":
                request.update(markdown=buf.get_text(*buf.get_bounds(), True), revision=self.task["revision"])
        self.body.set_sensitive(False)
        self.status.set_text("Working locally…")

        def run():
            try:
                reply = call(request)
            except (OSError, ValueError):
                reply = dict(ok=False, reason="HIVE unavailable. Check the local user service and refresh.")
            GLib.idle_add(self.receive, op, reply)
        threading.Thread(target=run, daemon=True).start()

    def receive(self, op, reply):
        self.body.set_sensitive(True)
        ok = reply["ok"]
        self.health.set_text("HexGenieOS v1 candidate   ·   Offline   ·   HIVE " + ("ready" if ok else "needs attention")
                             + "   ·   Model unavailable   ·   Deterministic")
        if ok:
            self.task = reply.get("last") if op == "health" else reply["task"]
        task = self.task or {}
        held = task.get("state") == "HELD"
        ready = task.get("state") == "ACCEPTED"
        self.start.set_sensitive(ok)
        self.resume.set_sensitive(ok and held)
        self.cancel.set_sensitive(ok and held)
        self.review.set_sensitive(ok and bool(task.get("passages")))
        self.editor.set_editable(ready)
        self.save.set_sensitive(ready and (ok or op == "save"))
        self.reopen.set_sensitive(ready and (ok or op == "save"))
        if not ok:
            self.status.set_text(reply["reason"])
            self.refresh.grab_focus()
            return
        self.activity.set_text(
            f'{task["job"]} · {task["recipe"]} · {task["state"]} · Next {task["action"]}' if task else "No local work yet")
        self.status.set_text("1/3 retrieved · Review the sources or resume." if held else
                             "3/3 verified · Reopened from HIVE." if ready else "Ready for offline work.")
        if op == "review":
            details = "\n\n".join(f'{Path(r["path"]).name} · bytes {r["offset"]}–{r["offset"] + r["length"] - 1}'
                                  f'\n{r["text"]}' for r in task["passages"])
            dialog = Gtk.MessageDialog(transient_for=self, modal=True, buttons=Gtk.ButtonsType.CLOSE,
                                       text="Exact passages")
            dialog.format_secondary_text(details)
            dialog.run()
            dialog.destroy()
            self.review.grab_focus()
            return
        buf = self.editor.get_buffer()
        buf.set_text(task.get("markdown", ""))
        buf.set_modified(False)
        self.hash.set_text("SHA-256 " + task["sha256"] if ready else "")
        if held and op == "start" and not self.pause.get_active():
            self.send("resume")
        else:
            (self.resume if held else self.editor if ready else self.recipe).grab_focus()


if __name__ == "__main__":
    desk = Desk()
    Gtk.main()
