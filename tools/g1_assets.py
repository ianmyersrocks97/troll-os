"""Verify both exact local artifacts and compare parsed templates without executing Jinja."""
import hashlib
import json
import os
from pathlib import Path
import sys

import jinja2

sys.path.insert(0, str(Path(__file__).resolve().parent))
from g1_upstream import BASELINE, BASE_SHA, ROOT, get_bytes, read_metadata, require, sha, verify_header


def audit():
    raw = BASELINE.read_bytes()
    require(sha(raw) == BASE_SHA and jinja2.__version__ == "3.1.6", "unreviewed inputs")
    results = {}
    for key, model in json.loads(raw)["models"].items():
        path = Path(model["path"])
        require(path.is_file() and path.resolve() == path and path.stat().st_size == model["size_bytes"], "asset")
        with path.open("rb") as stream:
            kv, digest = read_metadata(stream)
            verify_header(kv, model)
            require(digest == model["tokenizer_metadata_sha256"], "metadata")
            stream.seek(0)
            full = hashlib.sha256()
            while block := stream.read(8 * 1024**2):
                require(not any(os.path.lexists(ROOT / stop) for stop in ("STOP", "ledger/overseer/STOP")), "stop")
                full.update(block)
            require(full.hexdigest() == model["sha256"], "full artifact drift")
        local = kv["tokenizer.chat_template"]
        require(sha(local) == model["template_sha256"], "template drift")
        repo = model["base_model"]
        official = (get_bytes(repo, "chat_template.jinja") if key == "incumbent" else
                    json.loads(get_bytes(repo, "tokenizer_config.json"))["chat_template"].encode())
        parsed = [jinja2.Environment().parse(text.decode()).body for text in (local, official)]
        left, right = parsed
        require(len(left) == len(right), "unexpected template structure")
        changes = [getattr(a, "name", type(a).__name__) + "@" + str(a.lineno)
                   for a, b in zip(left, right) if a != b]
        results[key] = dict(bytes=path.stat().st_size, full_sha256=full.hexdigest(),
                            local_template=sha(local), upstream_template=sha(official),
                            different_syntax_nodes=changes, byte_equal=local == official,
                            fits_raw_in_8g=path.stat().st_size < 8 * 1024**3, admission=False)
    return results


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2))
