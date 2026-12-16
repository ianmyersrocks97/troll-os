"""Exercise the actual Tk controls, re-open the desk, and test the City projection."""
import sys
import subprocess
import tempfile
from types import SimpleNamespace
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
        desk.request.set("Fit JPEG inside 640 x 480")
        desk.apply.invoke()
        assert [v.get() for v in desk.fields] == ["640","480","JPEG"]
        desk.request.set("Fit PNG inside 800 x 800 and publish")
        desk.apply.invoke()
        assert "Try Fit" in desk.status.cget("text")
        desk.request.set("Make a resize-and-export tool")
        desk.apply.invoke()
        assert [v.get() for v in desk.fields] == ["800","800","PNG"]
        assert desk.name.cget("text") == "Poseidon"
        event = SimpleNamespace(x_root=400, y_root=400)
        desk.begin_hold(event)
        root.update()
        assert desk.menu is None
        root.after(1020, root.quit)
        root.mainloop()
        assert desk.menu is not None
        desk.release(event)
        assert desk.menu is None and desk.job is None
        desk.open_menu(False)
        desk.escape()
        assert desk.menu is None
        desk.paths = files
        desk.go.invoke()
        desk.halt.invoke()
        assert not desk.running and not desk.app.store.get("poseidon/latest")
        desk.go.invoke()
        assert desk.running, desk.status.cget("text")
        while desk.running and not desk.results.size() and time.perf_counter()-start < 20:
            root.update()
        assert desk.results.size(), desk.status.cget("text")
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
        assert len(list(desk.app.review.glob("*.png"))) == 1
        desk.fields[0].set(640)
        desk.save()
        desk.restore()
        assert desk.spec["width"] == 800
        assert len(list(desk.records())) == 1
        desk.history()
        replay = next(w for w in root.winfo_children() if isinstance(w,tk.Toplevel))
        assert replay.winfo_children()[0].get("1.0","end").count("Inspect job records") == 1
        sheet = desk.sheet()
        root.update_idletasks()
        controls = sheet.winfo_children()[1].winfo_children()
        controls[0].invoke()
        desk.fields[0].set(55)
        controls[1].invoke()
        assert desk.fields[0].get() == "800"
        controls[2].invoke()
        assert desk.app.store.get("poseidon/preferences") == {}
        assert desk.app.tile()["width"] == 800
        sheet.destroy()
        root.update_idletasks()
        print("PASS Tk run, stop, reopen, resume, failure, checked export, edit, restore and history",
              round(1000*(ready-start), 2), "ms to controls")
        desk.close()
        subprocess.run(["node", ROOT / "scaffold/interface/grid05a/forge-city.mjs",
                        "--test", desk.app.home], check=True, timeout=90)


if __name__ == "__main__":
    verify()
