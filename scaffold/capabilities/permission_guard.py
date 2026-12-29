"""Fixed camera/microphone permission transition test. No input code or device APIs.

The exported ES module and Node test share the exact guard and transition
loop with a child interpreter for the offline Debian 13 desktop. The latter
runs only the fixed test below, with a JSON string bound as data.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import stat
import sys


# A caller can connect real PermissionStatus records. The guard itself cannot ask for permission
# or obtain hardware. Any transition invalidates in-flight authorizations, even grant after revoke.
_GUARD='''export class MediaPermissionGuard {
  #current = new Map();
  #epoch = 0;
  #stop;
  #cleanup = [];
  constructor(records, onStop) {
    if (typeof onStop !== "function") throw new TypeError("Provide a stop callback");
    const entries = Object.entries(records);
    if (!entries.length || entries.some(([key]) => !["camera","microphone"].includes(key)))
      throw new Error("Choose camera or microphone status objects");
    this.#stop = onStop;
    for (const [key, status] of entries) {
      const update = () => {
        this.#epoch += 1;
        this.#current.set(key, status.state === "granted");
        if (!this.allowed) this.#stop();
      };
      this.#current.set(key, status.state === "granted");
      status.addEventListener("change", update);
      this.#cleanup.push(() => status.removeEventListener("change", update));
    }
    if (!this.allowed) this.#stop();
  }
  get allowed() {
    return this.#current.size > 0 && [...this.#current.values()].every(Boolean);
  }
  request() {
    return this.allowed ? this.#epoch : null;
  }
  valid(ticket) {
    return this.allowed && ticket !== null && ticket === this.#epoch;
  }
  close() {
    for (const detach of this.#cleanup.splice(0)) detach();
    this.#current.clear();
    this.#epoch += 1;
    this.#stop();
  }
}
'''

_STEPS='''const records=Object.fromEntries(input.targets.map(key=>[key,Object.assign(new EventTarget(),{state:"prompt"})]));
let stops=0;
const guard=new MediaPermissionGuard(records,()=>{stops++});
let lastTicket=null;
const trace=[];
for(const [key,state] of input.events){
  const status=records[key];
  status.state=state;
  status.dispatchEvent(new Event("change"));
  const oldValid=guard.valid(lastTicket);
  lastTicket=guard.request();
  trace.push({allowed:guard.allowed,old_valid:oldValid,new_valid:guard.valid(lastTicket),stops});
}
guard.close();
'''

_PERMISSION_TEST='''import {readFileSync} from "node:fs";
import {MediaPermissionGuard} from "./permission-guard.mjs";
const input=JSON.parse(readFileSync("permissions.json","utf8"));
''' + _STEPS + '''process.stdout.write(JSON.stringify({trace,closed:!guard.allowed&&!guard.valid(lastTicket),device_opened:false}));
'''


# JavaScriptCore has no browser DOM. Provide just the synchronous event
# source used by the simulated permission records in the Node test.
_SIMULATOR = """
class Event {
  constructor(type) { this.type = type; }
}
class EventTarget {
  #changes = new Set();
  addEventListener(type, fn) {
    if (type !== "change") throw new Error("Unexpected event");
    this.#changes.add(fn);
  }
  removeEventListener(type, fn) {
    if (type !== "change") throw new Error("Unexpected event");
    this.#changes.delete(fn);
  }
  dispatchEvent(event) {
    if (event.type !== "change") throw new Error("Unexpected event");
    for (const update of this.#changes) update();
  }
}
const input = JSON.parse(settings);
"""

_PROBE = (_SIMULATOR + _GUARD.removeprefix("export ") + _STEPS +
          "JSON.stringify({trace,closed:!guard.allowed&&!guard.valid(lastTicket),device_opened:false});")

# Libraries already in the signed desktop lock. The OS provides Python,
# PyGObject and its loader, as it does for the kiosk. Refuse other JSC builds.
_LIB = Path("/usr/lib/x86_64-linux-gnu")
_SONAME = "libjavascriptcoregtk-4.1.so.0"
_IMAGE = _SONAME + ".10.14"
_PINS = {
    _IMAGE: (32417936, "e1a28c0edccdec2c964154f7cac85770d37fc4c45112bbf40b4de394f305bd96"),
    "girepository-1.0/JavaScriptCore-4.1.typelib":
        (18720, "40edbb1fe71a964067e9bf607bace29c9ced456ac6c7c5dfb5c1c2de824b5428"),
}


# Debian 13 security update 2.54.5-1~deb13u1 in real-os.lock.json.
# Keep the two signed library/typelib sets paired.
_REAL_IMAGE = _SONAME + ".11.12"
_REAL_PINS = {
    _REAL_IMAGE: (33159312, "56e0ef8ff7940c2172ebc98c1c07b4a354fa2df94738f1c0a49c314b3d1f35ee"),
    "girepository-1.0/JavaScriptCore-4.1.typelib":
        (18720, "7b2f3aea840ad28252a388ca0c3ab78af7b007cf3dff029e9a2e1912ccee9ef0"),
}


def _owned(path, kind):
    info = path.lstat()
    if not kind(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
        raise ImportError
    return info


def _admit():
    for folder in (*_LIB.parents, _LIB, _LIB / "girepository-1.0"):
        _owned(folder, stat.S_ISDIR)
    alias = _LIB / _SONAME
    target = os.readlink(alias)
    if alias.lstat().st_uid != 0 or target not in (_IMAGE, _REAL_IMAGE):
        raise ImportError
    pins = _REAL_PINS if target == _REAL_IMAGE else _PINS
    for name, (size, digest) in pins.items():
        path = _LIB / name
        info = _owned(path, stat.S_ISREG)
        if info.st_size != size:
            raise ImportError
        with path.open("rb") as stream:
            if not os.path.samestat(info, os.fstat(stream.fileno())) or hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                raise ImportError


def main():
    # A fixed, short-lived process under process_lease with no site startup,
    # user module search path, inherited home, JIT, or graphics session.
    if not sys.flags.isolated or not sys.flags.no_site or os.environ.get("JSC_useJIT") != "false":
        return 69
    try:
        _admit()
        sys.path.append("/usr/lib/python3/dist-packages")
        import gi
        gi.require_version("JavaScriptCore", "4.1")
        from gi.repository import JavaScriptCore as jsc
    except (ImportError, ValueError, OSError):
        return 69
    raw = sys.stdin.buffer.read(8193)
    if not 0 < len(raw) <= 8192:
        return 1
    context = jsc.Context.new()
    context.set_value("settings", jsc.Value.new_string(context, raw.decode("ascii")))
    result = context.evaluate(_PROBE, -1)
    if context.get_exception() is not None or not result.is_string():
        return 1
    sys.stdout.write(result.to_string())
    return 0


if __name__ == "__main__":
    sys.exit(main())
