"""Run only inside the private build chroot: put Whisper's program, model and licence in place, then check them as the core will."""
import os
from pathlib import Path
import shutil

SOURCE = Path("/mnt/debs/private-whisper")


def install(source=SOURCE, root=Path("/"), owner=0):
    from scaffold.voice import whisper_local as whisper
    for name in (*whisper.FILES, "usr/share/doc/troll-listen/copyright"):
        dest = root / name
        for folder in reversed(dest.relative_to(root).parents):  # mkdir's mode would depend on the builder's umask
            if not (root / folder).exists():
                (root / folder).mkdir()
                (root / folder).chmod(0o755)
        shutil.copyfile(source / {"copyright": "LICENSE"}.get(dest.name, dest.name), dest)
        os.chown(dest, owner, owner)
        dest.chmod(0o555 if dest.name == "troll-listen" else 0o444)
    whisper._ROOT, whisper._OWNER_UID = root, owner
    if not whisper._intact(whisper._signature() or [("missing",)]):  # not problem(): the builder's processor is not the PC's
        raise ValueError("Whisper did not arrive intact")


if __name__ == "__main__":
    install()
