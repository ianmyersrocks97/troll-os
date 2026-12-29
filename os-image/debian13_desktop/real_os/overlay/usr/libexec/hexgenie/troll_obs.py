"""Bring OBS scene collections over from a Windows drive. Only on request. The Windows drive is only read.

Each file becomes a new collection ending "from Windows"; nothing already here is overwritten. File paths that are
found on a Windows drive are pointed there; the rest, and the sources Linux cannot take over, are listed.
"""
import json
import os
import re
from pathlib import Path, PureWindowsPath

# Windows-only source kinds. They stay in the scene, and the person picks the device or window again in OBS.
AGAIN = {"dshow_input": "camera", "wasapi_input_capture": "microphone", "wasapi_output_capture": "desktop sound",
         "wasapi_process_output_capture": "one app's sound", "monitor_capture": "screen capture",
         "window_capture": "window capture", "game_capture": "game capture"}
DRIVE_PATH = re.compile(r"[A-Za-z]:[\\/]")
MAX_BYTES = 20 << 20


def collections(mounts):
    return [p for m in mounts for p in sorted(Path(m).glob("Users/*/AppData/Roaming/obs-studio/basic/scenes/*.json"))
            if p.is_file() and not p.is_symlink() and p.stat().st_size <= MAX_BYTES]


def find(windows_path, mounts):
    """The same file on a mounted Windows drive, whatever its letter was. Windows ignores capitals, so this does too."""
    parts = PureWindowsPath(windows_path).parts[1:]
    if not parts or ".." in parts:
        return None
    for mount in mounts:
        here = Path(mount)
        for part in parts:
            try:
                here = next((c for c in here.iterdir() if c.name.casefold() == part.casefold() and not c.is_symlink()), None)
            except OSError:
                here = None
            if here is None:
                break
        if here is not None:
            return str(here)
    return None


def convert(data, mounts):
    """(the collection with found paths replaced, missing paths, sources to pick again)."""
    missing, again = set(), []

    def walk(node):
        if isinstance(node, dict):
            if node.get("id") in AGAIN:
                again.append(f"{node.get('name', '?')} ({AGAIN[node['id']]})")
            return {k: walk(v) for k, v in node.items()}
        if isinstance(node, list):
            return [walk(v) for v in node]
        if isinstance(node, str) and DRIVE_PATH.match(node):
            found = find(node, mounts)
            if found is None:
                missing.add(node)
            return found or node
        return node

    return walk(data), sorted(missing), again


def config_dir():
    """OBS from Flathub if it is here, else a system one."""
    flat = Path.home() / ".var/app/com.obsproject.Studio"
    base = flat / "config" if flat.exists() else Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "obs-studio/basic/scenes"


def bring(mounts, target=None):
    target = Path(target or config_dir())
    lines = []
    for source in collections(mounts):
        try:
            data = json.loads(source.read_text("utf-8-sig"))
            if not isinstance(data, dict) or "sources" not in data:
                continue
        except (OSError, ValueError):
            lines.append(f"{source.stem}: could not be read.")
            continue
        new, missing, again = convert(data, mounts)
        new["name"] = f"{data.get('name') or source.stem} from Windows"
        target.mkdir(parents=True, exist_ok=True)
        out = target / (re.sub(r"[^\w\- ]", "_", new["name"]) + ".json")
        try:
            with out.open("x", encoding="utf-8") as f:
                json.dump(new, f, ensure_ascii=False)
        except FileExistsError:
            lines.append(f"{new['name']}: already here, left as it is.")
            continue
        lines.append(f"{new['name']}: copied.")
        if missing:
            lines.append("  Files I could not find: " + "; ".join(missing[:8]) + (" …" if len(missing) > 8 else ""))
        if again:
            lines.append("  Pick again in OBS: " + ", ".join(again[:8]) + (" …" if len(again) > 8 else ""))
    return "\n".join(lines) or "I found no OBS scenes on a Windows drive. Open the drive first, then ask again."
