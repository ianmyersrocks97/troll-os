#!/usr/bin/python3 -IB
"""The STOP keys, below the desktop: Super+Escape, or the Stop key on keyboards that have one.

Reads the keyboards directly, so it works when Trollie, GNOME or the AI core hangs. It could never be used to read what
someone types: the kernel itself is told to hand over four keys and nothing else, and a keyboard that does not accept that
is not opened. It has its own account and no network, and can say one word to one service: stop. Before that it makes a mark in
memory, its only file. It takes it away again only when that service has said that everything is done."""
import array
import ctypes
import errno
import fcntl
import json
import os
import select
import socket
import struct
import sys
import time
from pathlib import Path

SOCK = "/run/troll-stop/sock"
MARK = Path("/run/troll-stop-keys/STOP")  # safe.KEYS_NOW
EV_KEY, ESC, META, STOP = 1, 1, (125, 126), 128
WANTED = (ESC, *META, STOP)
BTN_TL, BTN_TR = 310, 311
PAD_P1 = (708, 148)                      # BTN_TRIGGER_HAPPY5, KEY_PROG1
PAD_P4 = (711, 203)                      # BTN_TRIGGER_HAPPY8, KEY_PROG4
GAMEPAD_STOP = (BTN_TL, BTN_TR, *PAD_P1, *PAD_P4)
ALL_WANTED = (*WANTED, *GAMEPAD_STOP)
GP_NAMES = {BTN_TL: "LB", BTN_TR: "RB", 708: "P1", 148: "P1", 711: "P4", 203: "P4"}
GAMEPAD_HOLD_S = 1.2
_US = 1_000_000
_EPOCH_US = 1_000_000_000 * _US
CLOCK_MONOTONIC = 1
EVIOCSCLOCKID = 0x400445A0               # _IOW('E', 0xA0, int)
EVENT = struct.Struct("llHHi")           # struct input_event on 64-bit
EVIOCSMASK = 0x40104593                  # _IOW('E', 0x93, struct input_mask)
EVIOCGBIT_KEY = 0x80604521               # _IOR('E', 0x20 + EV_KEY, char[96])
LOOK_EVERY = 2                           # seconds until a keyboard that was just plugged in counts


def bits(numbers, size):
    row = bytearray(size)
    for n in numbers:
        row[n // 8] |= 1 << n % 8
    return row


def only_our_keys(fd):
    for kind, numbers, size in ((0, (EV_KEY,), 8), (EV_KEY, ALL_WANTED, 96)):   # kind 0 is the list of kinds
        codes = array.array("B", bits(numbers, size))
        fcntl.ioctl(fd, EVIOCSMASK, struct.pack("IIQ", kind, size, codes.buffer_info()[0]))
    try:
        fcntl.ioctl(fd, EVIOCSCLOCKID, struct.pack("i", CLOCK_MONOTONIC))
        return True
    except OSError:
        return False                     # older/virtual nodes may not accept clock selection


def has_our_keys(fd):
    have = fcntl.ioctl(fd, EVIOCGBIT_KEY, bytes(96))
    return any(have[n // 8] >> n % 8 & 1 for n in (ESC, STOP, *PAD_P4))


def _gp_chord(held):
    return {"LB", "RB", "P4"}.issubset(held) or {"P1", "P4"}.issubset(held)


def _node_id(path):
    try:
        st = os.stat(path)
        return (st.st_dev, st.st_ino, st.st_rdev)
    except OSError:
        return None


def _to_us(sec, usec, fallback_us):
    if sec or usec:
        return sec * _US + usec
    return fallback_us


class Keys:
    """Which Super keys and gamepad STOP buttons are down. feed() and tick() say when the person asked for STOP."""

    def __init__(self, hold_s=GAMEPAD_HOLD_S, *, clock=None):
        self._clock = clock
        self.held = set()
        self.hold_s = hold_s
        self.hold_us = int(round(hold_s * _US))
        self.gp_held = {}
        self.gp_since = {}
        self.gp_fired = set()
        self.gp_dropping = set()
        self.kb_dropping = set()
        self.last_us = {}
        self.monotonic_clock = {}
        self.clock_offset_us = {}
        self.last_raw_us = {}
        self.paired_offset_us = {}
        self.paired_sample_us = {}
        self.live_open_offset_us = {}
        self.live_open_sample_us = {}
        self.step_seen_us = {}

    def _sample_clock_us(self):
        if self._clock is not None:
            m, r = self._clock()
            return int(round(m * _US)), int(round(r * _US))
        return time.monotonic_ns() // 1000, time.time_ns() // 1000

    def _refresh_clock_samples(self, mono_us, rt_us):
        new_off = mono_us - rt_us
        for who, is_mono in list(self.monotonic_clock.items()):
            if is_mono:
                continue
            prev_off = self.paired_offset_us.get(who)
            if prev_off is None:
                prev_off = self.live_open_offset_us.get(who)
            # Only refresh sample time when offset is steady (<=10ms); preserve pre-step offset for unread events.
            if prev_off is None or abs(new_off - prev_off) <= 10_000:
                self.paired_offset_us[who] = new_off
                self.paired_sample_us[who] = mono_us
                self.step_seen_us.pop(who, None)
            elif who not in self.step_seen_us:
                self.step_seen_us[who] = mono_us

    def set_clock_monotonic(self, who, ok, *, now=None, realtime_now=None):
        self.monotonic_clock[who] = bool(ok)
        self.step_seen_us.pop(who, None)
        if not ok:
            if now is not None and realtime_now is not None:
                mono_us = int(round(now * _US))
                self.paired_offset_us[who] = mono_us - int(round(realtime_now * _US))
                self.paired_sample_us[who] = mono_us
            elif now is None and realtime_now is None:
                mono_us, rt_us = self._sample_clock_us()
                self.live_open_offset_us[who] = mono_us - rt_us
                self.live_open_sample_us[who] = mono_us

    def _normalize_batch_us(self, who, events, fallback_us, *, realtime_us=None, live_clock=False):
        raw_items = [(i, sec * _US + usec) for i, (sec, usec, _k, _c, _v) in enumerate(events) if sec or usec]
        is_mono = self.monotonic_clock.get(who, True)
        needs_norm = bool(raw_items) and ((not is_mono) or (max(ts for _, ts in raw_items) >= _EPOCH_US and fallback_us < _EPOCH_US))
        if not needs_norm:
            return [(sec * _US + usec) if (sec or usec) else fallback_us for sec, usec, _k, _c, _v in events]
        split_idx = None
        for k in range(1, len(raw_items)):
            if raw_items[k][1] < raw_items[k - 1][1]:
                split_idx = raw_items[k][0]
                break
        if realtime_us is not None:
            curr_off = fallback_us - realtime_us
            prev_off = self.paired_offset_us.get(who)
            prev_sample_us = self.paired_sample_us.get(who)
            step_seen_us = self.step_seen_us.get(who)
            if prev_off is None and live_clock:
                prev_off = self.live_open_offset_us.get(who)
                prev_sample_us = self.live_open_sample_us.get(who)
            fwd_idx = None
            if prev_off is not None and curr_off < prev_off:
                for idx, ts in raw_items:
                    if ts + prev_off > fallback_us:
                        fwd_idx = idx
                        break
            out = []
            for idx, (sec, usec, _k, _c, _v) in enumerate(events):
                if not (sec or usec):
                    out.append(fallback_us)
                    continue
                ts = sec * _US + usec
                if prev_off is not None and curr_off > prev_off:
                    if (split_idx is not None and idx < split_idx) or (ts + curr_off > fallback_us and ts + prev_off <= fallback_us):
                        use_off = prev_off
                    else:
                        use_off = curr_off
                elif prev_off is not None and curr_off < prev_off:
                    if fwd_idx is not None:
                        use_off = prev_off if idx < fwd_idx else curr_off
                    elif step_seen_us is not None and ts + curr_off >= step_seen_us:
                        use_off = curr_off
                    elif ts + prev_off <= fallback_us:
                        use_off = prev_off
                    else:
                        use_off = curr_off
                else:
                    use_off = curr_off
                out.append(min(ts + use_off, fallback_us))
            self.paired_offset_us[who] = curr_off
            self.paired_sample_us[who] = fallback_us
            self.step_seen_us.pop(who, None)
            self.last_raw_us[who] = raw_items[-1][1]
            return out
        if split_idx is not None:
            post_off = fallback_us - raw_items[-1][1]
            pre_off = self.clock_offset_us.get(who)
            if pre_off is None:
                pre_off = fallback_us - max(ts for i, ts in raw_items if i < split_idx)
            self.clock_offset_us[who] = post_off
            self.last_raw_us[who] = raw_items[-1][1]
            return [
                min(sec * _US + usec + (pre_off if idx < split_idx else post_off), fallback_us)
                if (sec or usec) else fallback_us
                for idx, (sec, usec, _k, _c, _v) in enumerate(events)
            ]
        raw_ts = [ts for _, ts in raw_items]
        min_raw, max_raw = min(raw_ts), max(raw_ts)
        off = self.clock_offset_us.get(who)
        last_raw = self.last_raw_us.get(who)
        hold_active = who in self.gp_since
        if off is None:
            off = fallback_us - max_raw
        else:
            mapped_max = max_raw + off
            if last_raw is not None and min_raw < last_raw:
                off = fallback_us - max_raw
            elif mapped_max > fallback_us + 500_000:
                off = fallback_us - max_raw
            elif not hold_active and (mapped_max < fallback_us - 100_000 or mapped_max > fallback_us):
                off = fallback_us - max_raw
        self.clock_offset_us[who] = off
        self.last_raw_us[who] = max_raw
        return [(sec * _US + usec + off) if (sec or usec) else fallback_us for sec, usec, _k, _c, _v in events]

    def _tick_us(self, now_us):
        pressed = False
        for who, since in list(self.gp_since.items()):
            if who not in self.gp_fired and (now_us - since) >= self.hold_us:
                self.gp_fired.add(who)
                pressed = True
        return pressed

    def feed(self, who, raw, now=None, *, realtime_now=None):
        if now is None and realtime_now is None:
            fallback_us, realtime_us = self._sample_clock_us()
            live_clock = True
        else:
            fallback_us = self._sample_clock_us()[0] if now is None else int(round(now * _US))
            realtime_us = None if realtime_now is None else int(round(realtime_now * _US))
            live_clock = False
        events = [EVENT.unpack_from(raw, at) for at in range(0, len(raw) - EVENT.size + 1, EVENT.size)]
        ev_times = self._normalize_batch_us(who, events, fallback_us, realtime_us=realtime_us, live_clock=live_clock)
        pressed = False
        for (_sec, _usec, kind, code, value), ev_us in zip(events, ev_times):
            prev_us = self.last_us.get(who)
            if prev_us is not None and ev_us < prev_us:
                ev_us = prev_us
            self.last_us[who] = ev_us
            if kind == 0 and code == 3:      # SYN_DROPPED: some events were lost, so forget what was held
                self._clear_state(who)
                self.gp_dropping.add(who)
                self.kb_dropping.add(who)
                continue
            if kind == 0 and code == 0:      # SYN_REPORT ends drop-recovery discard
                self.gp_dropping.discard(who)
                self.kb_dropping.discard(who)
                continue
            if kind != EV_KEY:
                continue
            if code in GP_NAMES:
                if who in self.gp_dropping or value == 2:
                    continue
                name = GP_NAMES[code]
                if not value and who in self.gp_since and who not in self.gp_fired and (ev_us - self.gp_since[who]) >= self.hold_us:
                    self.gp_fired.add(who)
                    pressed = True
                held = self.gp_held.setdefault(who, set())
                (held.add if value else held.discard)(name)
                if _gp_chord(held):
                    if who not in self.gp_since:
                        self.gp_since[who] = ev_us
                    elif who not in self.gp_fired and (ev_us - self.gp_since[who]) >= self.hold_us:
                        self.gp_fired.add(who)
                        pressed = True
                else:
                    self.gp_since.pop(who, None)
                    self.gp_fired.discard(who)
                continue
            # Dedicated hardware STOP key still fires immediately even during drop recovery.
            if code == STOP and value == 1:
                pressed = True
                continue
            if who in self.kb_dropping:
                continue
            if code in META:
                (self.held.add if value else self.held.discard)((who, code))
            elif value == 1 and code == ESC and self.held:
                pressed = True
        if self._tick_us(fallback_us):
            pressed = True
        return pressed

    def tick(self, now=None, *, realtime_now=None):
        if now is None and realtime_now is None:
            now_us, rt_us = self._sample_clock_us()
            self._refresh_clock_samples(now_us, rt_us)
        else:
            now_us = self._sample_clock_us()[0] if now is None else int(round(now * _US))
            if realtime_now is not None:
                self._refresh_clock_samples(now_us, int(round(realtime_now * _US)))
        return self._tick_us(now_us)

    def next_deadline(self, now=None):
        now_us = time.monotonic_ns() // 1000 if now is None else int(round(now * _US))
        remaining = [max(0, (since + self.hold_us) - now_us) / _US
                     for who, since in self.gp_since.items() if who not in self.gp_fired]
        return min(remaining) if remaining else None

    def _clear_state(self, who):
        self.held = {h for h in self.held if h[0] != who}
        self.gp_held.pop(who, None)
        self.gp_since.pop(who, None)
        self.gp_fired.discard(who)
        self.gp_dropping.discard(who)
        self.kb_dropping.discard(who)
        self.last_us.pop(who, None)
        self.clock_offset_us.pop(who, None)
        self.last_raw_us.pop(who, None)
        self.paired_offset_us.pop(who, None)
        self.paired_sample_us.pop(who, None)
        self.live_open_offset_us.pop(who, None)
        self.live_open_sample_us.pop(who, None)

    def forget(self, who):
        self._clear_state(who)
        self.monotonic_clock.pop(who, None)
        self.step_seen_us.pop(who, None)


def press(path=SOCK, tries=20, mark=MARK):
    """The mark comes first: from that moment nothing new begins in troll-ai.slice and a new AI core begins stopped, however long the
    drive takes to write STOP down. Then say stop and wait for the answer that it was done: everything ended, and written down so that a power
    cut does not undo it. The socket belongs to systemd, so a restart of the service loses nothing. Without both the mark stays, and
    troll-stop-fallback.py does the work, also when no drive answers."""
    for _ in range(tries):
        left = False
        try:
            mark.touch(); left = True
        except OSError:
            pass                             # tried again below
        try:
            with socket.socket(socket.AF_UNIX) as s:
                s.settimeout(3)
                s.connect(path)
                s.sendall(b"stop\n")
                row = json.loads(s.recv(4096))
                done = row.get("ended") is True and row.get("durable") is True
        except (OSError, ValueError, AttributeError):
            done = False
        if done:
            try:
                mark.unlink(missing_ok=True)
            except OSError:
                pass                         # troll-stop-fallback.py takes it away. It is no reason to press again
            return "done"
        if left:                             # never made twice: by now this press may be settled, and STOP cleared by its owner
            return "left for the fallback"
        time.sleep(0.25)
    return None


def watch(folder=Path("/dev/input"), prepare=(has_our_keys, only_our_keys), said=press):
    keys, open_, no, poll, due = Keys(), {}, {}, select.poll(), 0
    while True:
        if time.monotonic() >= due:
            due = time.monotonic() + LOOK_EVERY
            now = {p.name for p in folder.glob("event*")} if folder.is_dir() else set()
            for name in list(no):
                if name not in now or _node_id(folder / name) != no[name]:
                    no.pop(name, None)
            for name in now - set(open_.values()) - set(no):
                nid = _node_id(folder / name)
                if nid is None:
                    continue
                try:
                    fd = os.open(folder / name, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
                except OSError as exc:
                    if exc.errno not in (errno.EACCES, errno.ENOENT, errno.ENODEV, errno.ENXIO):   # its rights are set a moment later
                        no[name] = nid
                    continue
                try:
                    if not prepare[0](fd):
                        raise LookupError
                    mono_ok = prepare[1](fd)
                except (OSError, LookupError) as exc:
                    if isinstance(exc, OSError):
                        print(name, "does not accept the key filter, so it is not read", flush=True)
                    os.close(fd); no[name] = nid
                    continue
                keys.set_clock_monotonic(name, mono_ok is not False)
                open_[fd] = name
                poll.register(fd, select.POLLIN)
        rem = keys.next_deadline()
        wait_ms = LOOK_EVERY * 1000 if rem is None else min(LOOK_EVERY * 1000, max(10, int(rem * 1000) + 1))
        for fd, _ in poll.poll(wait_ms):
            try:
                raw = os.read(fd, EVENT.size * 64)
                if not raw:
                    raise OSError(errno.ENODEV, "gone")
            except BlockingIOError:
                continue
            except OSError:                  # unplugged, or the PC just woke up
                poll.unregister(fd); os.close(fd)
                keys.forget(open_.pop(fd))
                continue
            if keys.feed(open_[fd], raw):
                print("STOP keys pressed:", said() or "nobody took it", flush=True)
        if keys.tick():
            print("STOP keys pressed:", said() or "nobody took it", flush=True)


if __name__ == "__main__":
    ctypes.CDLL(None).mlockall(3)            # MCL_CURRENT | MCL_FUTURE: the first press may come when the drive is dead
    sys.exit(watch())
