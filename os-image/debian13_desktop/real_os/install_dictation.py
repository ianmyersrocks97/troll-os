"""Offline chroot install, private owner image only. Nothing fetched at boot."""
from pathlib import Path
import shutil
import stat
import zipfile

from scaffold.voice import private_dictation as pack


def install(source=Path("/mnt/debs/dictation")):
    if not (source.parent / "owner").is_file() or (source.parent / "proof").exists():
        raise ValueError("Private owner install required")
    for directory in (pack.PACK, pack.RUNTIME):
        if directory.resolve() != directory:
            raise ValueError("Unexpected speech directory")
        directory.mkdir(mode=0o755, parents=True, exist_ok=False)
    for name, pin in pack.FILES.items():
        dest = pack.PACK / name
        shutil.copyfile(source / name, dest)
        dest.chmod(0o444)
        pack.checked(dest, pin, installed=True)
    wheel = source / pack.WHEEL
    pack.checked(wheel, pack.WHEEL_PIN)
    with zipfile.ZipFile(wheel) as archive:
        for member in archive.infolist():
            dest = (pack.RUNTIME / member.filename).resolve()
            if pack.RUNTIME not in dest.parents or stat.S_ISLNK(member.external_attr >> 16):
                raise ValueError("Unexpected path in dictation wheel")
        archive.extractall(pack.RUNTIME)
    # Load the installed CPU extension and model before accepting this build.
    import sys
    sys.path.insert(0, str(pack.RUNTIME))
    import ctranslate2 as ct
    from tokenizers import Tokenizer
    if ct.__version__ != "4.8.1" or not Path(ct.__file__).is_relative_to(pack.RUNTIME):
        raise ValueError("Unexpected offline speech runtime")
    Tokenizer.from_file(str(pack.PACK / "tokenizer.json"))
    ct.models.Whisper(str(pack.PACK), device="cpu", compute_type="int8", intra_threads=1, inter_threads=1)
    optional = source.parent / "kokoro"
    if optional.is_dir():
        from scaffold.voice import kokoro_linux
        if kokoro_linux.PACK.resolve() != kokoro_linux.PACK:
            raise ValueError("Unexpected voice directory")
        kokoro_linux.PACK.mkdir(mode=0o755)
        for name in kokoro_linux.FILES:
            dest = kokoro_linux.PACK / name
            shutil.copyfile(optional / name, dest)
            dest.chmod(0o444)
        kokoro_linux.load()  # recheck both pins and the real CPU session


if __name__ == "__main__":
    install()
