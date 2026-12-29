"""Copy existing owner models to a new folder for the offline Troll OS picker."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys


def groups(pins):
    media = pins["media_models"]
    result = {"chat": [pins["models"]["nanbeige"]]}
    result["qwen"] = [r for r in media["files"] if r["path"].lower().endswith(".gguf")
                      and "Qwen3.5-4B" in r["path"]]
    if len(result["qwen"]) != 2:
        raise ValueError("Check the Qwen GGUF and projector pins.")
    for label, key in [("gemma4", "gemma-4-e4b-it-qat"), ("gemma26", "gemma-4-26b-a4b-it-qat"),
                       ("sdxl", "sdxl-base-1.0"), ("juggernaut", "juggernaut-xl")]:
        row = media["local"][key]
        result[label] = [row, *row.get("extra_files", [])]
    return result


def files(rows):
    for row in rows:
        src = Path(row.get("path") or row["file"])
        size = row.get("bytes") or row["size_bytes"]
        if not src.is_file() or src.stat().st_size != size:
            raise ValueError(f"Missing or changed model file: {src.name}")
        yield src, size, row["sha256"]


def copy_kit(items, destination):
    if destination.exists() or destination.is_symlink():
        raise ValueError("Choose a new folder on a private transfer drive.")
    if shutil.disk_usage(destination.parent).free < (2 << 30) + sum(n for _, n, _ in items):
        raise ValueError("Not enough room. Transfer fewer models together.")
    destination.mkdir()
    for src, size, digest in items:
        target = destination / src.name
        # Keep incomplete files out of the native model picker's filter.
        partial = target.with_suffix(target.suffix + ".partial")
        with src.open("rb") as inp, partial.open("xb") as out:
            shutil.copyfileobj(inp, out, 4 << 20)
        with partial.open("rb") as f:
            if partial.stat().st_size != size or hashlib.file_digest(f, "sha256").hexdigest() != digest:
                raise ValueError(f"Copy failed verification: {src.name}")
        if target.exists() or target.is_symlink():
            raise FileExistsError(target)
        partial.rename(target)


def main():
    pins = json.loads((Path(__file__).resolve().parents[1] / "pins.yaml").read_bytes())
    packs = groups(pins)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("models", nargs="+", choices=sorted(packs))
    parser.add_argument("--copy-to", type=Path, help="New folder on your private transfer drive. Omit to list only.")
    args = parser.parse_args()
    items = list(files(r for name in dict.fromkeys(args.models) for r in packs[name]))
    for path, size, digest in items:
        print(f"{path.name}   {size:,} bytes   expected SHA-256 {digest}")
    print(f"Total {sum(size for _, size, _ in items):,} bytes")
    if args.copy_to:
        copy_kit(items, args.copy_to)
        print("Verified. In Troll OS open Models, select the files together and review each copy.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))
