#!/usr/bin/python3 -IB
"""Tell the firewall which DNS servers this network uses. The Model Scout's download service may ask those and no others."""
import ipaddress
import subprocess
from pathlib import Path


def rules(text):
    found = {4: [], 6: []}
    for row in text.splitlines():
        word = row.split()
        if len(word) > 1 and word[0] == "nameserver":
            try:
                ip = ipaddress.ip_address(word[1].partition("%")[0])
            except ValueError:
                continue
            found[ip.version].append(str(ip))
    out = ""
    for version, ips in found.items():
        out += f"flush set inet troll_firewall dns{version}\n"
        if ips:
            out += f"add element inet troll_firewall dns{version} {{ {', '.join(dict.fromkeys(ips))} }}\n"
    return out


if __name__ == "__main__":
    conf = Path("/etc/resolv.conf")
    subprocess.run(["nft", "-f", "-"], input=rules(conf.read_text() if conf.exists() else ""), text=True, check=True)
