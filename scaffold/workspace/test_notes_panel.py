"""Two Windows Tk widgets and real W28 subprocesses, synthetic documents only."""
import sys
import time
import tkinter as tk
from pathlib import Path
from concurrent.futures import Future
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from notes_panel import NotesPanel
from test_genie import profile


def exercise(home):
    root = tk.Tk()
    root.withdraw()
    from forge_desk import style_controls
    style_controls(root)
    started = time.monotonic()
    panel = NotesPanel(root, home.name)
    panel.window.withdraw()

    def wait(command):
        deadline = time.monotonic()+280
        while panel.pending and time.monotonic()<deadline:
            root.update()
            time.sleep(.02)
        if panel.last is None:
            raise AssertionError(panel.report.get("1.0", "end"))
        print(command, panel.state.get(), round(time.monotonic()-started, 3), flush=True)
        return panel.last

    def click(command):
        panel.buttons[command].invoke()
        return wait(command)

    assert wait("status") == []
    # Exercise both orderings of the hold/claim race, independent of machine speed.
    from notes_panel import hold_target
    probe = "wo-" + "1"*16
    stale = ValueError("GENIE FAILURE Fenced stale owner")
    held = {"job":probe, "state":"HELD", "action":"resume"}
    with patch("notes_panel.invoke", side_effect=[stale, [held]]) as invoke:
        assert hold_target(home.name,probe) == held and invoke.call_count == 2
    with patch("notes_panel.invoke", return_value=[held]):
        panel.pending, panel.interrupt = Future(), Future()
        panel.pending.set_exception(stale)
        panel.interrupt.set_result(held)
        panel.poll("restart", probe)
        assert wait("hold fixture") == [held]
    panel.jobs.set("")
    panel.jobs.configure(values=[])
    original = click("sample")["job"]
    job = click("correct")["job"]
    assert job != original
    panel.buttons["restart"].invoke()
    assert not panel.buttons["hold"].instate(["disabled"])
    panel.buttons["hold"].invoke()
    assert {r["job"]:r["state"] for r in wait("hold")}[job] == "HELD"
    panel.close()
    panel = NotesPanel(root, home.name)
    panel.window.withdraw()
    assert {r["job"]:r["state"] for r in wait("reopen")} == {original:"CANCELLED",job:"HELD"}
    panel.jobs.set(job)
    decoy = None
    if "--visible" in sys.argv:
        panel.window.deiconify()
        panel.window.update()
        panel.jobs.focus_set()
        root.update()
        initial = root.focus_get() == panel.jobs
        decoy = tk.Toplevel(root)
        decoy.title("Disposable focus check / no project data")
        decoy.geometry("390x90+50+70")
        marker = tk.Entry(decoy, width=45)
        marker.pack(padx=20, pady=25)
        marker.insert(0, "Untouched / " + original)
        decoy.update()
        marker.focus_set()
        root.update()
        moved = root.focus_get() == marker
        print("Visible windows", panel.window.winfo_viewable(), decoy.winfo_viewable(),
              "Notes focus", initial, "decoy focus", moved, flush=True)
    assert click("resume")["state"] == "QUEUED"
    assert {r["job"]:r["state"] for r in click("restart")} == {original:"CANCELLED",job:"ACCEPTED"}
    panel.buttons["open"].invoke()
    # Simulate a stale selection after dispatch. The submitted job identity stays fixed.
    panel.jobs.set(original)
    report = wait("open")
    assert report["job"] == job and len(report["passages"]) == 4 and report["selected"] == ["C1"]
    import seat_sheet
    sheet = seat_sheet.project(notes_reports=[report])["notes"]
    assert sheet["checked_ids"] and sheet["recipes"][0]["evidence"] == report["artifact"]
    shown = panel.report.get("1.0", "end")
    assert "[ ]" in shown and "Ambiguous date" in shown and shown.count("bytes ") == 4
    assert click("slides")["artifact"] == report["artifact"]
    assert "Slide 2" in panel.report.get("1.0", "end")
    panel.inspect.invoke()
    if decoy:
        assert marker.get() == "Untouched / " + original
        print("Decoy unchanged, final focus on decoy", root.focus_get() == marker, flush=True)
        decoy.destroy()
    click("withdraw")
    panel.close()
    root.destroy()
    print("PASS W28 controls, target capture, single corrected result, slides, withdrawal")


if __name__ == "__main__":
    with profile() as home:
        exercise(home)
