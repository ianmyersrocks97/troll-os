"""Local package preparation and offline detached signature verification. No release key access."""
from __future__ import annotations

import json
from pathlib import Path
import re
import tempfile

from .app_base import application_pack, bundle, checksum, cli_source, config, contents, emit, spec
from .app_native import check_cli
from .core import Blocked, confined
from .media_base import source
from .platform_base import approved, canonical, report

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
SPECS={
    212:(("prepare a signed app update","validate an offline update"),"Stage a signed scale utility update with version, previous-source and rollback checks. Detached approval and pinned public key required to assemble. No installed app changes."),
    220:(("package a reproducible release","make a signed release bundle"),"Build reproducible, documented Python scale archives. Assembly verifies an externally supplied Ed25519 signature. Tests use ephemeral synthetic keys. No credential access, publication or installation."),
}


def _version(raw):
    if not isinstance(raw,str) or not re.fullmatch(r"(?:0|[1-9][0-9]{0,4})(?:\.(?:0|[1-9][0-9]{0,4})){2}",raw):
        raise ValueError("Use a three-part numeric version.")
    return tuple(int(s) for s in raw.split("."))


def _files(n,d):
    cfg=config(d)
    release=_version(d["version"])
    if not re.fullmatch(r"[0-9a-f]{40}",d.get("revision","")):
        raise ValueError("Supply the 40-digit source revision.")
    documents={"scale.py":cli_source(cfg).encode()}
    release_info={"format":"hive-scale-v1","kind":"update" if n==212 else "release","version":d["version"],
                  "revision":d["revision"],"runtime":"Python 3.11+","formula":cfg}
    readme=("HIVE Scale "+d["version"]+"\n\n"
            "Requires Python 3.11 or newer. No additional packages are needed.\n"
            "Inspect the source before running it and check that the signing key is one you trust.\n"
            "Use python -I scale.py --value 17 to test your build. Expected result "+
            str(17*cfg["multiplier"]+cfg["offset"])+".\n"
            "Use python -I scale.py --help for the accepted input range.\n"
            "The detached signature covers manifest.json. The manifest covers every application file.\n")
    if n==212:
        installed=d["previous"]
        if _version(installed["version"])>=release:
            raise ValueError("The selected update must be newer than the previous utility.")
        previous=cli_source(config(installed)).encode()
        if installed.get("sha256")!=checksum(previous):
            raise ValueError("The previous source differs from the declared rollback digest.")
        documents["previous.py"]=previous
        release_info["replaces"]=installed["version"]
        readme+=("No installed files have changed. Review the new scale.py in a separate folder.\n"
                 "If you need the prior formula, keep using previous.py from version "+installed["version"]+".\n")
    documents["README.txt"]=readme.encode()
    release_info["files"]={name:checksum(blob) for name,blob in documents.items()}
    documents["manifest.json"]=canonical(release_info)
    return documents


def _verify_approval(d,root,manifest):
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    key=source(root,d.get("public_key"),(".pub",),32).read_bytes()
    signed=source(root,d.get("signature"),(".sig",),64).read_bytes()
    if len(key)!=32 or len(signed)!=64 or checksum(key)!=d.get("trusted_key_sha256"):
        raise ValueError("The public key, trust pin or signature length did not match.")
    try:
        Ed25519PublicKey.from_public_bytes(key).verify(signed,manifest)
    except InvalidSignature:
        raise ValueError("The approval does not cover this release manifest.") from None
    return {"signer.pub":key,"manifest.sig":signed}


def _stage_update(files,root):
    with tempfile.TemporaryDirectory(dir=root,prefix=".update-") as tmp:
        path=Path(tmp)/"scale.py"
        path.write_bytes(files["previous.py"])
        current=checksum(path.read_bytes())
        backup=Path(tmp)/"rollback.py"
        path.rename(backup)
        path.write_bytes(files["scale.py"])
        new=checksum(path.read_bytes())
        backup.replace(path)
        restored=checksum(path.read_bytes())
    return {"before":current,"staged":new,"restored":restored,"host_modified":False}


def run(n,d,root):
    approved(d)
    files=_files(n,d)
    if d.get("phase")=="prepare":
        return report(root,{"stage":"awaiting detached signature","signed":False,"published":False,
                            "manifest_sha256":checksum(files["manifest.json"])},
                       *(emit(root,key,raw) for key,raw in files.items()))
    if d.get("phase")!="assemble":
        raise Blocked("Prepare the local manifest or assemble it using a separately approved signature and public key.")
    approval=_verify_approval(d,root,files["manifest.json"])
    raw=bundle({**files,**approval})
    second=bundle({**approval,**_files(n,d)})
    if raw!=second:
        raise ValueError("The release did not reproduce byte for byte.")
    checks=check_cli(config(d),root)
    receipt={"stage":"verified","format":"Ed25519","signed":True,"published":False,"installed":False,
             "version":d["version"],"archive_sha256":checksum(raw),"signer_sha256":checksum(approval["signer.pub"]),
             "manifest_sha256":checksum(files["manifest.json"]),"reproduced":True,"checks":checks}
    if n==212:
        receipt["rollback"]=_stage_update(files,root)
    return report(root,receipt,emit(root,"update.zip" if n==212 else "release.zip",raw))


def example(n,root):
    d={**spec(),"version":"1.2.0","revision":"0123456789abcdef"*2+"01234567","phase":"prepare","authorized":True}
    if n==212:
        old={**spec(),"version":"1.1.0","offset":0}
        d["previous"]={**old,"sha256":checksum(cli_source(config(old)).encode())}
    return d


def verify(n,d,b,files,root):
    documents=_files(n,d)
    if d["phase"]=="prepare":
        return (set(files)==set(documents) and all(confined(root,key).read_bytes()==raw for key,raw in documents.items())
                and b=={"stage":"awaiting detached signature","signed":False,"published":False,
                        "manifest_sha256":checksum(documents["manifest.json"])})
    if files!=["update.zip" if n==212 else "release.zip"]:
        return False
    approval=_verify_approval(d,root,documents["manifest.json"])
    contents_on_disk=contents(root,files[0],[*documents,*approval])
    manifest=json.loads(contents_on_disk["manifest.json"])
    if contents_on_disk!={**documents,**approval} or any(checksum(contents_on_disk[k])!=v for k,v in manifest["files"].items()):
        return False
    raw=confined(root,files[0]).read_bytes()
    expected=[{"value":v,"result":d["multiplier"]*v+d["offset"]} for v in (-17,0,17)]
    if (raw!=bundle(contents_on_disk) or b["archive_sha256"]!=checksum(raw) or b["version"]!=d["version"] or b["checks"]!=expected
            or b["stage"]!="verified" or not b["signed"] or b["format"]!="Ed25519" or not b["reproduced"]
            or b["published"] or b["installed"] or b["signer_sha256"]!=d["trusted_key_sha256"]
            or b["manifest_sha256"]!=checksum(documents["manifest.json"])):
        return False
    if n==212:
        return b["rollback"]=={"before":d["previous"]["sha256"],"restored":d["previous"]["sha256"],
                               "staged":manifest["files"]["scale.py"],"host_modified":False}
    return n==220


TOOLS=application_pack(SPECS,run,example,verify)
