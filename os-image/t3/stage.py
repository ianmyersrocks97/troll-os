"""Stage pinned Linux binaries as inert files. Never launch the npm downloader."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import tarfile

HERE = Path(__file__).resolve().parent


def entries(cache):
    lock = json.loads((HERE / 'lock.json').read_bytes())
    for name, spec in lock['artifacts'].items():
        source = cache / name
        if source.resolve() != source or source.stat().st_nlink != 1:
            raise ValueError("indirect package")
        with source.open('rb') as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != spec["sha256"]:
                raise ValueError("wrong digest " + name)
            f.seek(0)
            root = name.rsplit('.tar.', 1)[0]
            kind = name.split('-')[0]
            with tarfile.open(fileobj=f, mode="r:*") as archive:
                for item in archive:
                    if item.isdir():
                        continue
                    path = PurePosixPath(item.name)
                    if not path.parts or path.parts[0] != root or '..' in path.parts or '\\' in item.name or ':' in item.name:
                        raise ValueError("unsafe archive member")
                    relative = path.relative_to(root)
                    if kind == 'node' and str(relative) not in ('LICENSE', 'bin/node'):
                        continue
                    if not item.isfile():
                        raise ValueError("unexpected link")
                    yield Path('usr/lib/hexgenie-t3', kind, relative), archive.extractfile(item).read(), bool(item.mode & 0o111)
    for name, dest in [('hexgenie-t3.service', 'usr/lib/systemd/user'), ('supervised.py', 'usr/lib/hexgenie-t3'),
                       ('LICENSE.t3', 'usr/share/licenses/t3'), ('lock.json', 'usr/share/licenses/t3')]:
        yield Path(dest, name), (HERE / name).read_bytes().replace(b'\r\n', b'\n'), False


def stage(cache, output=None):
    if output is not None:
        if output != output.resolve() or output.is_symlink():
            raise ValueError("invalid destination")
        output.mkdir()
    hashes = {}
    for path, data, executable in entries(cache):
        key = path.as_posix()
        if path.is_relative_to("usr/lib/hexgenie"):
            raise ValueError("reserved HIVE payload")
        if key in hashes:
            raise ValueError("duplicate entry")
        hashes[key] = [hashlib.sha256(data).hexdigest(), executable]
        if output is not None:
            dst = output / path
            dst.parent.mkdir(parents=True, exist_ok=True)
            with dst.open('xb') as f:
                f.write(data)
            dst.chmod(0o755 if executable else 0o644)
            if hashlib.sha256(dst.read_bytes()).hexdigest() != hashes[key][0]:
                raise ValueError("readback failed")
    for binary in ('t3/t3', 'node/bin/node'):
        if not hashes['usr/lib/hexgenie-t3/' + binary][1]:
            raise ValueError("not executable")
    return dict(files=len(hashes), staged=output is not None,
                sha256=hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument('cache', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    print(json.dumps(stage(args.cache.absolute(), args.output and args.output.absolute())))
