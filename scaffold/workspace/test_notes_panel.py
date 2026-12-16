"""Two Windows Tk widgets and real W28 subprocesses, synthetic documents only."""
import sys
import time
import tkinter as tk
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from notes_panel import NotesPanel
from test_genie import profile


def exercise(home):
    root = tk.Tk()
    root.withdraw()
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
    assert click("resume")["state"] == "QUEUED"
    assert {r["job"]:r["state"] for r in click("restart")} == {original:"CANCELLED",job:"ACCEPTED"}
    panel.buttons["open"].invoke()
    # Simulate a stale selection after dispatch. The submitted job identity stays fixed.
    panel.jobs.set(original)
    report = wait("open")
    assert report["job"] == job and len(report["passages"]) == 4 and report["selected"] == ["C1"]
    assert click("slides")["artifact"] == report["artifact"]
    click("withdraw")
    panel.close()
    root.destroy()
    print("PASS W28 controls, target capture, single corrected result, slides, withdrawal")


if __name__ == "__main__":
    with profile() as home:
        exercise(home)
