"""Start Troll OS when you sign in to Windows, and stop doing that.

  python tools/start_with_windows.py on [--with-trolly] | off | status

One small file in your own Startup folder. "off" deletes it, and so can you (Win+R, shell:startup).
Nothing in the registry, no service, no admin right, and Windows' own start-up is not changed.
"""
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
NAME = "Troll OS.cmd"
TROLLY_EXE = REPO / "scaffold" / "desktop-companion" / "src-tauri" / "target" / "release" / "trolly.exe"


def main(argv, folder=None, python=None):
    folder = Path(folder or Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Startup")
    entry = folder / NAME
    verb = argv[0] if len(argv) >= 1 else ""
    with_trolly = "--with-trolly" in argv[1:]
    if verb == "on" and len(argv) <= 2 and (len(argv) == 1 or with_trolly):
        python = Path(python or sys.executable)
        quiet = python.with_name("pythonw.exe")
        python = quiet if quiet.exists() else python
        folder.mkdir(parents=True, exist_ok=True)
        lines = [
            "@echo off",
            "rem Delete this file to stop Troll OS starting with Windows.",
            f'cd /d "{REPO}"',
            f'start "" "{python}" -m scaffold.launcher.desktop_launcher --open-browser',
        ]
        if with_trolly and TROLLY_EXE.is_file():
            lines.append(f'start "" "{TROLLY_EXE}"')
        entry.write_text("\n".join(lines) + "\n", "utf-8")
        return f"On. Troll OS starts when you sign in. {entry}"
    if verb == "off" and len(argv) == 1:
        entry.unlink(missing_ok=True)
        return "Off. Troll OS no longer starts with Windows."
    if verb == "status" and len(argv) == 1:
        return "On." if entry.exists() else "Off."
    raise SystemExit(__doc__)


if __name__ == "__main__":
    print(main(sys.argv[1:]))
