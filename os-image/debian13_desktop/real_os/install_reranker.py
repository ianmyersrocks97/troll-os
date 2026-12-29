"""Run only inside the private build chroot. Never invoke the model during packaging."""
import hashlib
import importlib
import os
from pathlib import Path
import shutil

from scaffold.gateway import local_reranker as pack


def install():
    # Exercise the actual packaged media entry and runtime imports. The guest
    # has neither the builder checkout nor its Python environment on sys.path.
    from scaffold.gateway import media_lane
    if not callable(media_lane.rerank_local):
        raise ValueError("missing local reranking entry")
    for name in pack.DEPENDENCIES:
        importlib.import_module(name)

    source = Path("/mnt/debs/private-reranker")
    if ((source.parent / "proof").is_file() == (source.parent / "owner").is_file()
            or pack.PACK.resolve() != pack.PACK):
        raise ValueError("private proof disk or owner disk required")
    pack.PACK.mkdir(parents=True, exist_ok=False)
    for name in pack.FILES:
        dest = pack.PACK / name
        shutil.copyfile(source / name, dest)
        os.chown(dest, 0, 0)
        dest.chmod(0o444)
    if why := pack.blocked_reason():
        raise ValueError(why)
    for name, (_, digest) in pack.FILES.items():
        with (pack.PACK / name).open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                raise ValueError("private reranker pin mismatch: " + name)


if __name__ == "__main__":
    install()
