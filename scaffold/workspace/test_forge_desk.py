"""Exercise the actual Tk controls, re-open the desk, and test the City projection."""
import sys
import subprocess
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from forge_desk import Desk, Image, ROOT, tk


def verify():
    with tempfile.TemporaryDirectory() as folder:
        root = tk.Tk()
        root.withdraw()
        start = time.perf_counter()
        home = Path(folder).resolve()
        files = [home / "landscape.png", home / "broken.png"]
        Image.new("RGB", (1600, 900), "#237976").save(files[0])
        files[1].write_bytes(b"broken")
        desk = Desk(root, home / "store")
        root.update_idletasks()
        ready = time.perf_counter()
        desk.paths = files
        desk.go.invoke()
        assert desk.running, desk.status.cget("text")
        while not desk.results.size():
            root.update()
        desk.halt.invoke()
        assert desk.app.replay(desk.job)["state"] == "HELD"
        desk.close()
        root = tk.Tk()
        root.withdraw()
        desk = Desk(root, home / "store")
        desk.resume.invoke()
        while desk.running:
            root.update()
        assert desk.app.replay(desk.job)["state"] == "FAILED"
        desk.export()
        assert len(list(desk.app.home.glob("*.png"))) == 1
        desk.fields[0].set(640)
        desk.save()
        desk.restore()
        assert desk.spec["width"] == 800
        desk.history()
        root.update_idletasks()
        print("PASS Tk run, stop, reopen, resume, failure, checked export, edit, restore and history",
              round(1000*(ready-start), 2), "ms to controls")
        desk.close()
        subprocess.run(["node", ROOT / "scaffold/interface/grid05a/forge-city.mjs",
                        "--test", desk.app.home], check=True, timeout=90)


if __name__ == "__main__":
    verify()
