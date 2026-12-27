"""Closed requests for selected logs and local device simulations.

No real commands, discovery or device path can be supplied. The final approval
is separate from the explicit snapshot or simulation statement in the request.
"""
from __future__ import annotations

import re

from .knowledge_language import _ID, _NUM, _STAMP, _time
from .knowledge_language_data import _CAMERA, _SIMULATED, selection
from .office_language import _Q, _Request, _Unrecognized, _bounded, _check, _match

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

_NAMES = rf"{_ID}(?:, ?{_ID}){{0,31}}"
_ACTIONS = {
    "review the alarm test events in this json": 466,
    "review these masked frames": 467,
    "detect colored markers in these frames": 468,
    "find scene changes in these frames": 469,
    "simulate a robot route on this grid": 473,
    "map this simulated room from the recorded steps": 474,
    "simulate the robot arm poses in this json": 475,
    "build a snapshot dashboard from these readings and frames": 477,
    "combine the sensor observations with these weights": 478,
}


def _ids(group):
    values = re.split(r", ?", group)
    _check(len(set(values)) == len(values))
    return values


def parse(text: str, names: list[str]) -> tuple[int, dict] | None:
    try:
        request = _Request(text, names)
        match = _match(r"(.+?)[,.]? i approve this (local simulation|offline snapshot)"
                       r"([,.]? i have permission to use (?:these non-sensitive images|this non-sensitive image))?", request.words)
        if not match:
            return None
        w = match[1]
        simulation = match[2].casefold() == "local simulation"
        capture = bool(match[3])

        def bind(n, **options):
            _check((n in _SIMULATED) == simulation and (n in _CAMERA or n == 470) == capture)
            options.update(environment="simulation" if simulation else "snapshot", approved=True)
            if capture:
                _check(match[3].lower().endswith("this non-sensitive image") == (n == 470))
                options.update(capture_consent=True, non_sensitive=True)
            if n in {470, 471, 472}:
                return n, options
            return selection(n, names, **options)

        if n := _ACTIONS.get(w.casefold()):
            return bind(n)
        if m := _match(rf"check temperature and humidity for ({_NAMES}) every (\d{{1,5}}) seconds as of ({_STAMP})", w):
            return bind(461, selected=_ids(m[1]), interval_s=_bounded(m[2], 1, 86400), as_of=_time(m[3]))
        if m := _match(rf"simulate (?:the )?(cross-brand )?lamps? ({_NAMES}) at (\d{{1,3}}) percent", w):
            targets = _ids(m[2])
            _check(not m[1] or len(targets) >= 2)
            return bind(480 if m[1] else 462, allowed=targets, targets=targets, brightness=_bounded(m[3], 0, 100))
        if m := _match(rf"check the simulated schedule for virtual plug ({_ID})", w):
            return bind(463, allowed=[m[1]])
        if m := _match(rf"check meter ({_ID}) readings every (\d{{1,5}}) seconds with calibration ({_NUM})", w):
            return bind(464, meter=m[1], interval_s=_bounded(m[2], 1, 86400), calibration=float(m[3]))
        if m := _match(rf"find (celsius|humidity) crossings above ({_NUM}) for ({_NAMES}) every (\d{{1,5}}) seconds "
                       rf"as of ({_STAMP})", w):
            return bind(465, field=m[1].lower(), above=float(m[2]), selected=_ids(m[3]),
                        interval_s=_bounded(m[4], 1, 86400), as_of=_time(m[5]), seen=[])
        if _match(r"(?:read|decode) the ean[- ]?13 (?:barcode|code) in this png", w):
            return bind(470, source=request.one("this PNG", ".png"))
        if m := _match(rf"test status and byte echo (\d{{1,3}}) on virtual serial device ({_ID})", w):
            _check(not names)
            return bind(471, device=m[2], allowed=[m[2]],
                        requests=[{"op": "status"}, {"op": "echo", "value": _bounded(m[1], 0, 255)}])
        if m := _match(r"check this arduino hex image for (\d{1,7}) bytes with sha[- ]?256 ([0-9a-f]{64})", w):
            return bind(472, board_family="arduino", image=request.one("this file", ".hex"),
                        declared_bytes=_bounded(m[1], 1, 4194304), sha256=m[2].lower())
        if m := _match(rf"test the virtual lamp request ({_Q}) for ({_NAMES})", w):
            value = request.value(m[1], 100)
            lamp = _match(r"(?:turn (?:on|off) (?:the )?[a-z ]+|turn (?:the )?[a-z ]+ (?:on|off)|"
                          r"set (?:the )?[a-z ]+ to (\d{1,3}) (?:percent|per cent))\.?", value)
            _check(lamp and not re.search(r"\b(?:and|or|then|after|before|also)\b", value, re.I))
            if lamp[1]:
                _bounded(lamp[1], 0, 100)
            return bind(476, request=value, allowed=_ids(m[2]))
        if m := _match(r"test the virtual robot route with a pause after (\d{1,4}) steps", w):
            return bind(479, stop_after=_bounded(m[1], 1, 4000))
    except (_Unrecognized, ValueError):
        return None
