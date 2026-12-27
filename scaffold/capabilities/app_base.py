"""Evidence and bounded source templates for local application builders."""
from __future__ import annotations

from hashlib import sha256
from io import BytesIO
import zipfile

from .core import Blocked, confined
from .media_base import number, target
from .platform_base import pack

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"


def application_pack(specs, operation, example, verify):
    def restricted(n, data, root):
        for option in ("signing_key", "keystore", "executable", "package_url", "binary", "python", "source_code",
                       "source", "flags", "run_script", "device_serial", "emulator", "real_device", "privileged",
                       "install_on_host", "camera", "microphone", "notify", "send_notification"):
            if option in data and data[option] is not False:
                raise Blocked("Use only the supported local templates without credentials, external actions or device access.")
        return operation(n,data,root)
    return pack(specs,restricted,example,verify)


def config(data):
    if data.get("template")!="scale":
        raise ValueError("Use the HIVE scale utility template.")
    return {key:number(data.get(key),-100000,100000,integer=True) for key in ("multiplier","offset")}


def spec():
    return {"template":"scale","multiplier":3,"offset":2}


def emit(root, name, payload):
    if isinstance(payload,str):
        payload=payload.encode("utf-8")
    with target(root,name).open("xb") as f:
        f.write(payload)
    return name


def checksum(payload):
    return sha256(payload).hexdigest()


def bundle(entries):
    """Generate a reproducible ZIP of fixed, known application components."""
    stream=BytesIO()
    with zipfile.ZipFile(stream,"w",compression=zipfile.ZIP_STORED) as package:
        for name,blob in sorted(entries.items()):
            if not name or "\\" in name or "/" in name or ":" in name or name.startswith("."):
                raise ValueError("Package members must be fixed, ordinary file names.")
            info=zipfile.ZipInfo(name,date_time=(1980,1,1,0,0,0))
            info.create_system=3
            info.external_attr=0o100644<<16
            package.writestr(info,blob)
    return stream.getvalue()


def contents(root,name,expected):
    """Read only the expected members, without extracting or loading application code."""
    path=confined(root,name)
    with zipfile.ZipFile(path) as package:
        if set(package.namelist())!=set(expected) or len(package.namelist())!=len(expected):
            raise ValueError("Unexpected application components.")
        if any(info.file_size>8<<20 or info.compress_type!=zipfile.ZIP_STORED for info in package.infolist()):
            raise ValueError("Unexpected package size or compression.")
        return {key:package.read(key) for key in expected}


def scale_cases(cfg):
    return [{ "value":x,"expected":x*cfg["multiplier"]+cfg["offset"]} for x in (-17,0,17)]


def cli_source(cfg):
    """No user code is accepted. The only substitutions are two bounded integers."""
    m,b=config({"template":"scale",**cfg}).values()
    return '''"""HIVE local scale calculator. Run with --help for usage."""
import argparse


def calculate(value):
    if not -100000 <= value <= 100000:
        raise ValueError("Choose a whole number between -100000 and 100000.")
    return value * (%d) + (%d)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Scale a whole number and add a fixed offset.")
    parser.add_argument("--value", type=int, required=True, help="A whole number between -100000 and 100000")
    args = parser.parse_args()
    try:
        print(calculate(args.value))
    except ValueError as error:
        parser.error(str(error))
'''%(m,b)
