"""HIVE-367. Emulate the bundled, original Lumen Relay cartridge in an isolated CHIP-8 subset.

Only the cartridge below can supply instructions. User input is a bounded series of
directional key taps or one of our verified replay saves. No BIOS, external ROMs,
third-party emulator, device, downloads or native executable are involved.
"""
from __future__ import annotations

import hashlib
import json
import re

from .media_base import checkpoint, source, target


HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
CONFIG = {"game": "lumen-relay", "config": "chip-8"}
LIMITS = ("One original Lumen Relay CHIP-8 cartridge, 4 KiB RAM, 64×32 monochrome, 256 directional "
          "key taps. Returns an offline HTML player and a replay-checked JSON save. No external ROMs or BIOS.")
WIN = "2226668886666222"

# Original CHIP-8 program at 0x200. V0/V1 hold player coordinates, V2 is
# the keypad input, V3/V4 the scenery, V5/V6 the previous position, V7 a win.
# One move advances eight pixels. XOR collisions restore both wall and craft.
_PROGRAM = bytes.fromhex("""
    00e0 a300 6310 6408 d348 7408 d348 7408
    d348 6328 6400 d348 7408 d348 7408 d348
    6338 6400 a308 d348 6000 6118 a310 d018
    f20a 4701 1230 d018 8500 8610 3202 1244
    3100 71f8 3204 124c 3000 70f8 3206 1254
    3038 7008 3208 125c 3118 7108 3038 1266
    3100 1266 1274 d018 3f01 1230 d018 8050
    8160 122e 6701 00e0 631c 640c a318 d348
    1230
""")
_WALL = bytes.fromhex("7ea55aa55aa55a7e")
_BEACON = bytes.fromhex("187e425a5a427e18")
_CRAFT = bytes.fromhex("00103c7eff7e1818")
_CUP = bytes.fromhex("ff99423c18183c7e")
_CARTRIDGE = _PROGRAM.ljust(0x100, b"\0") + _WALL + _BEACON + _CRAFT + _CUP
_ROM_SHA = hashlib.sha256(_CARTRIDGE).hexdigest()


class _Chip8:
    """Fetch and execute the cartridge's instructions up to the next Fx0A wait."""

    def __init__(self):
        self.ram = bytearray(4096)
        self.ram[0x200:0x200 + len(_CARTRIDGE)] = _CARTRIDGE
        self.v = bytearray(16)
        self.screen = bytearray(256)
        self.pc, self.i, self.ticks = 0x200, 0, 0
        self._advance(None)

    def _draw(self, x, y, height):
        self.v[15] = 0
        for row in range(min(height, 32-y)):
            sprite = self.ram[self.i+row]
            for col in range(min(8, 64-x)):
                if sprite & (128 >> col):
                    offset = (y+row)*8 + (x+col)//8
                    mask = 128 >> ((x+col) % 8)
                    if self.screen[offset] & mask:
                        self.v[15] = 1
                    self.screen[offset] ^= mask

    def _advance(self, key):
        checkpoint()
        if key is not None and (self.v[7] or key not in (2, 4, 6, 8)):
            raise ValueError("End the key sequence when the beacon is reached.")
        v = self.v
        # Enough for the entire boot or a move with a collision. No unbounded jumps.
        for _ in range(64):
            if not 0x200 <= self.pc < 0x200 + len(_PROGRAM) or self.pc % 2:
                raise ValueError("The cartridge left its code segment.")
            op = self.ram[self.pc] << 8 | self.ram[self.pc+1]
            kind, x, y, k = op >> 12, op >> 8 & 15, op >> 4 & 15, op & 255
            if op & 0xf0ff == 0xf00a and key is None:
                return
            self.pc += 2
            self.ticks += 1
            if op == 0x00e0:
                self.screen[:] = bytes(256)
            elif kind == 1:
                self.pc = op & 0xfff
            elif kind == 3:
                self.pc += 2 * (v[x] == k)
            elif kind == 4:
                self.pc += 2 * (v[x] != k)
            elif kind == 6:
                v[x] = k
            elif kind == 7:
                v[x] = (v[x]+k) & 255
            elif op & 0xf00f == 0x8000:
                v[x] = v[y]
            elif kind == 10:
                self.i = op & 0xfff
            elif kind == 13:
                self._draw(v[x], v[y], op & 15)
            elif op & 0xf0ff == 0xf00a:
                v[x], key = key, None
            else:
                raise ValueError("Unsupported cartridge instruction.")
        raise ValueError("The cartridge exceeded its per-key instruction budget.")

    def tap(self, key):
        self._advance(int(key))

    def snapshot(self, keys):
        # The game never writes to memory. Its ROM fingerprint and the complete
        # changing CPU/display state are sufficient to reproduce any legal save.
        return {"version": 1, **CONFIG, "rom_sha256": _ROM_SHA, "keys": keys, "pc": self.pc, "i": self.i,
                "registers": self.v.hex(), "display": self.screen.hex(), "instructions": self.ticks}


def _keys(keys):
    if type(keys) is not str or not re.fullmatch(r"[2468]{0,256}", keys):
        raise ValueError("Use at most 256 keypad taps. Up is 2, left 4, right 6 and down 8.")
    return keys


def _replay(keys):
    machine = _Chip8()
    for key in _keys(keys):
        machine.tap(key)
    return machine


def _save(machine, keys):
    return json.dumps(machine.snapshot(keys), separators=(",", ":")).encode("ascii")


def _restore(raw):
    # Recompute from bounded controls. Never write a selected save into RAM or
    # trust its instruction pointer. Exact bytes also reject duplicate fields.
    try:
        doc = json.loads(raw)
    except (ValueError, RecursionError) as exc:
        raise ValueError("Choose an intact Lumen Relay JSON save.") from exc
    keys = _keys(doc.get("keys") if type(doc) is dict else None)
    machine = _replay(keys)
    if raw != _save(machine, keys):
        raise ValueError("The save differs from the cartridge's replay. Keep the original save intact.")
    return machine, keys


def _request(data, root):
    if data.keys() - {"game", "config", "keys", "save"} or any(data.get(k) != v for k, v in CONFIG.items()):
        raise ValueError("Only the built-in Lumen Relay game and CHIP-8 profile are supported.")
    controls = _keys(data.get("keys", ""))
    previous = ""
    machine = _Chip8()
    filename = "lumen-save.json"
    if "save" in data:
        path = source(root, data["save"], (".json",), 4096)
        machine, previous = _restore(path.read_bytes())
        if path.name.casefold() == filename:
            filename = "lumen-next.json"
    keys = _keys(previous + controls)
    for key in controls:
        machine.tap(key)
    return machine, keys, filename


def _expected(keys):
    """Independent tile and pixel oracle for the cartridge, without executing any instructions."""
    walls = {(2, 1), (2, 2), (2, 3), (5, 0), (5, 1), (5, 2)}
    x, y = 0, 3
    direction = {"2": (0, -1), "4": (-1, 0), "6": (1, 0), "8": (0, 1)}
    for key in keys:
        if (x, y) == (7, 0):
            raise ValueError("The game was already complete.")
        dx, dy = direction[key]
        a, b = x+dx, y+dy
        if 0 <= a < 8 and 0 <= b < 4 and (a, b) not in walls:
            x, y = a, b
    won = (x, y) == (7, 0)
    pixels = bytearray(256)
    if won:
        # The trophy is centered across a byte boundary at (28,12).
        for row, bits in enumerate(_CUP):
            offset = 8*(12+row)+3
            pixels[offset:offset+2] = (bits << 4).to_bytes(2, "big")
    else:
        for (col, row), sprite in {**dict.fromkeys(walls, _WALL), (7, 0): _BEACON, (x, y): _CRAFT}.items():
            pixels[row*64+col:row*64+col+64:8] = sprite
    return x*8, y*8, won, bytes(pixels)


def run(data, root):
    machine, keys, filename = _request(data, root)
    raw = _save(machine, keys)
    _restore(raw)
    target(root, "lumen-relay.html").write_bytes(_page(keys))
    target(root, filename).write_bytes(raw)
    return {"files": ["lumen-relay.html", filename], "taps": len(keys),
            "status": "won" if machine.v[7] else "playing", "cartridge_sha256": _ROM_SHA}


def verify(data, result, root):
    machine, keys, filename = _request(data, root)
    if result["files"] != ["lumen-relay.html", filename]:
        return False
    raw = source(root, filename, (".json",), 4096).read_bytes()
    restored, saved = _restore(raw)
    x, y, won, pixels = _expected(keys)
    return (saved == keys and machine.snapshot(keys) == restored.snapshot(saved)
            and restored.pc == 0x230 and restored.v[:2] == bytes((x, y))
            and restored.v[7] == int(won) and restored.screen == pixels
            and result["taps"] == len(keys) and result["status"] == ("won" if won else "playing")
            and result["cartridge_sha256"] == _ROM_SHA
            and source(root, "lumen-relay.html", (".html",), 65536).read_bytes() == _page(keys))


def _page(keys):
    from .interactive_chip8_player import PLAYER

    # All substitutions are trusted hexadecimal constants or checked keypad digits.
    return (PLAYER.replace("__ROM__", _CARTRIDGE.hex()).replace("__HASH__", _ROM_SHA)
            .replace("__CODE_END__", str(0x200+len(_PROGRAM))).replace("__START__", _keys(keys))).encode("utf-8")
