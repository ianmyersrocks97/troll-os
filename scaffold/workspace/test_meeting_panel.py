"""Exercise actual desktop controls using disposable synthetic storage."""
from pathlib import Path
import sys
import tempfile
sys.path.insert(0, str(Path(__file__).resolve().parent))
from forge_desk import Desk, ROOT, tk


def verify():
    with tempfile.TemporaryDirectory(dir=ROOT / "runtime") as folder:
        home = Path(folder)
        root = tk.Tk()
        root.withdraw()
        desk = Desk(root, home)
        try:
            desk.meeting_button.invoke()
            m = desk.meeting
            m.window.withdraw()
            m.entry.insert(0, "2027-02-10")
            m.correct.invoke()
            m.entry.insert(0, "Check booking")
            m.task.invoke()
            m.deck.invoke()
            saved = m.current
            assert saved["revision"] == 3 and "Check booking" in saved["views"]["slidePreview"]["markdown"]
            m.close()
            desk.meeting_button.invoke()
            m = desk.meeting
            m.window.withdraw()
            assert saved == m.current
            m.layout.invoke()
            assert "slidePreview" not in m.current["views"]
            m.undo.invoke()
            assert m.current["revision"] == 4
            (home / "STOP").touch()
            m.refresh()
            assert m.current == {"unavailable":True} and not m.body.get("1.0", "end").strip()
            (home / "STOP").unlink()
        finally:
            desk.close()
    print("Meeting controls, save, reopen, layout, undo and withdrawal passed")


if __name__ == "__main__":
    verify()
