"""Drive the live offline City and text views with an actual disposable Forge failure."""
from pathlib import Path
import subprocess
import sys
import tempfile
sys.path.insert(0, str(Path(__file__).resolve().parent))
from poseidon import Forge, ROOT, recipe

with tempfile.TemporaryDirectory(dir=ROOT / "artifacts") as tmp:
    directory = Path(tmp).resolve()
    broken = directory / "never-publish.png"
    broken.write_bytes(b"corrupt")
    app = Forge(directory / "state")
    try:
        spec = recipe()
        app.save(spec)
        job = app.start([broken], spec)
        app.claim(job)
        assert app.step(job)["state"] == "FAILED"
    finally:
        app.close()
    module = ROOT / "scaffold/interface/grid05a"
    for mode in ([], ["--text"]):
        subprocess.run(["node", module / "forge-city.mjs", "--test", app.home, *mode], check=True, timeout=60)
    subprocess.run(["node", module / "test-text-reconnect.mjs", app.home], check=True, timeout=60)
