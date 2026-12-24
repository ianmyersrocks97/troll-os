"""Set up the Pantheon 3D pipeline. Safe to re-run: finished steps are skipped, partial downloads resume.

  python setup_env.py            check + environment + models
  python setup_env.py --check    checks only, changes nothing

ComfyUI is a pinned copy beside the owner's install, which is never changed. Its Python borrows that install's
torch through a .pth file and adds only the two packages the newer ComfyUI needs, from a hash lock.
"""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PINS = json.loads((HERE / "pins.json").read_text(encoding="utf8"))
SOURCE, HOME = Path(PINS["comfyui"]["source"]), Path(PINS["comfyui"]["home"])
PYTHON = HOME / ".venv/Scripts/python.exe"
FLOOR = 8 * 2**30      # always leave this much free on the model drive
MIN_VRAM_MIB = 15500


def run(*command, **kw):
    return subprocess.run([str(c) for c in command], check=True, **kw)


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def target(model):
    return HOME / "models" / model["to"] / Path(model["file"]).name


def missing():
    return [m for m in PINS["models"] if not target(m).exists()]


def check():
    gpu = run("nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits", capture_output=True, text=True).stdout
    name, vram = gpu.strip().splitlines()[0].rsplit(",", 1)
    if int(vram) < MIN_VRAM_MIB:
        sys.exit(f"{name}: {vram} MiB VRAM, this pipeline needs a 16 GB card")
    part = lambda m: target(m).with_suffix(".part")
    need = sum(m["size"] - (part(m).stat().st_size if part(m).exists() else 0) for m in missing())
    free = shutil.disk_usage(HOME.anchor).free
    print(f"GPU {name}, {vram.strip()} MiB; to download {need / 1e9:.1f} GB; {HOME.anchor} free {free / 1e9:.1f} GB")
    if need and free - need < FLOOR:
        sys.exit("not enough disk space: free some first")


def environment():
    if not (HOME / "main.py").exists():
        commit = run("git", "-C", SOURCE, "rev-parse", PINS["comfyui"]["tag"] + "^{commit}", capture_output=True, text=True).stdout.strip()
        if commit != PINS["comfyui"]["commit"]:
            sys.exit(f"ComfyUI tag moved: {commit}")
        HOME.mkdir(parents=True, exist_ok=True)
        archive = HOME / "source.tar"
        run("git", "-C", SOURCE, "archive", "-o", archive, commit)
        shutil.unpack_archive(archive, HOME, filter="data")
        archive.unlink()
    if not PYTHON.exists():
        run("uv", "venv", "--python", SOURCE / ".venv/Scripts/python.exe", HOME / ".venv")
    run("uv", "pip", "install", "--python", PYTHON, "--require-hashes", "--no-build", "--no-deps", "-r", HERE / "requirements.lock")
    (HOME / ".venv/Lib/site-packages/zz_base_comfyui.pth").write_text(str(SOURCE / ".venv/Lib/site-packages"), encoding="utf8")
    run(PYTHON, "-c", "import torch, comfy_kitchen, comfy_aimdo; assert torch.cuda.is_available(); "
                      "from importlib.metadata import version as v; print('torch', torch.__version__, 'cuda ok; kitchen', v('comfy-kitchen'), 'aimdo', v('comfy-aimdo')); print(comfy_kitchen.__file__)")


def models():
    for m in missing():
        path = target(m)
        part = path.with_suffix(".part")
        path.parent.mkdir(parents=True, exist_ok=True)
        print("downloading", path.name, flush=True)
        if not part.exists() or part.stat().st_size < m["size"]:
            run("curl", "-fsSL", "--retry", "8", "--retry-all-errors", "-C", "-", "-o", part,
                f"https://huggingface.co/{m['repo']}/resolve/{m['revision']}/{m['file']}")
        if part.stat().st_size != m["size"] or sha256(part) != m["sha256"]:
            part.unlink()
            sys.exit(f"{path.name}: size or SHA-256 differs from the pin; deleted")
        part.rename(path)
        print("verified", path.name, flush=True)


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("--check", action="store_true")
    options = args.parse_args()
    check()
    if not options.check:
        environment()
        models()
        print("ready")
