"""Read-only Windows host sample. Requires the existing HIVE runtime and D17(d) OBS stats grant."""
from datetime import datetime, timezone
import hashlib
from http.client import HTTPConnection
import ipaddress
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
BASE = Path("D:/Plans/hexGenieOS")
PYTHON = BASE / "runtime/python-no-build-s0-02-fix/Scripts/python.exe"
TS = Path("C:/Program Files/Tailscale/tailscale.exe")
EXE = Path(os.environ["LOCALAPPDATA"]) / "Programs/t3code/T3 Code (Beta).exe"


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def check_runtime():
    if (os.name != "nt" or not sys.flags.isolated or not sys.dont_write_bytecode
        or Path(sys.executable).resolve() != PYTHON or
        hashlib.sha256(PYTHON.read_bytes()).hexdigest() != "21bb438c0d4a6f1f164b9a646f6ee000340185e5871180aec06db8d3f07c0082"):
        raise SystemExit("Use the approved Windows runtime with -IB.")
    import psutil
    return psutil


def cli(*args):
    return json.loads(subprocess.check_output([str(TS), *args], timeout=12, stderr=subprocess.DEVNULL))


def authorized_android(info, connections):
    # Only the named, authorized second device. Never persist addresses, names, owners or keys.
    match=[p for p in (info.get("Peer") or {}).values() if p.get("OS","").lower()=="android" and
           any("pixel" in n.lower() for n in (p.get("HostName",""),p.get("DNSName","").split(".")[0]))]
    if len(match)!=1:
        return {"matched":len(match)}
    peer=match[0]
    addrs=set(peer.get("TailscaleIPs") or [])
    owned=[c for c in connections if c.status=="ESTABLISHED" and c.laddr.port==3773 and
           c.raddr and c.raddr.ip in addrs]
    return {"matched":1, "online":bool(peer.get("Online")), "active":bool(peer.get("Active")),
            "established_to_t3_tcp":len(owned)}


def status(connections=()):
    info = cli("status", "--json")
    own = next((ip for ip in info.get("TailscaleIPs", [])
                if ipaddress.ip_address(ip) in ipaddress.ip_network("100.64.0.0/10")), None)
    peers = list((info.get("Peer") or {}).values())
    web = (cli("serve", "status", "--json") or {}).get("Web") or {}
    matches = 0
    for endpoint in web.values():
        for handler in (endpoint.get("Handlers") or {}).values():
            proxy = handler.get("Proxy", "").rstrip("/")
            matches += proxy in ("http://localhost:3773", "http://127.0.0.1:3773")
    return own, {"state": info.get("BackendState"), "online": info["Self"].get("Online"),
                 "version": info.get("Version", "").split("-")[0], "peers": len(peers),
                 "online_peers": sum(bool(p.get("Online")) for p in peers),
                 "serve_rules_to_default_http": matches,
                 "authorized_pixel":authorized_android(info,connections)}


def local_html(addr):
    if not addr:
        return {"result": "NOT_RUN"}
    c = HTTPConnection(addr, 3773, timeout=4)
    try:
        c.request("GET", "/")
        r = c.getresponse()
        data = r.read(524288)
        return {"http": r.status, "html": b"<html" in data.lower(), "t3": b"t3 code" in data.lower()}
    except (OSError, TimeoutError) as ex:
        return {"error": type(ex).__name__}
    finally:
        c.close()


def sample(root):
    ps = check_runtime()
    record = dict(utc=utc(), kind="Windows host only")
    live=[c for c in ps.net_connections(kind="tcp4") if c.laddr.port==3773]
    listeners=[c for c in live if c.status=="LISTEN"]
    t3_pid=(listeners[0].pid if len(listeners)==1 and listeners[0].pid
            and Path(ps.Process(listeners[0].pid).exe()).resolve()==EXE.resolve() else None)
    try:
        own, record["tailscale"] = status([c for c in live if t3_pid and c.pid==t3_pid])
    except (KeyError, ValueError, OSError, subprocess.SubprocessError) as ex:
        own, record["tailscale"] = None, {"error": type(ex).__name__}
    if t3_pid:
        record["t3"] = {"owner": EXE.name, "wildcard_v4": listeners[0].laddr.ip == "0.0.0.0",
                        "loopback": local_html("127.0.0.1"), "own_tail_address": local_html(own)}
    else:
        record["t3"] = {"result": "BLOCKED", "reason": "Cannot confirm local T3 owner"}
    # Reuse the checked D17 helper. This only asks for GetStats, never record, capture or stream.
    sys.path.insert(0, str(root / "scaffold/runner"))
    try:
        import resource_window as rw
        with tempfile.TemporaryDirectory(dir=Path.cwd(), prefix="stats-") as tmp:
            owner, counts = rw._stats(Path(tmp))
            record["obs"] = dict(counts, process_started=owner[1], path=str(rw.APP))
    except Exception as ex:
        record["obs"] = {"result": "BLOCKED", "error": type(ex).__name__}
    record["end_utc"] = utc()
    return record


if __name__ == "__main__":
    print(json.dumps(sample(HERE.parents[1]), sort_keys=True))
