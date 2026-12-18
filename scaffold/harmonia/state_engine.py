"""Harmonia state engine (Charter Step H4, §6) and HV4-05 rotation view.

Enforces Charter 2A (circadian/ultradian adaptation: offline NOAA sun position, per-user focus cycle),
2B (interruption budget via membrane transitions, morning digest), 1B (fatigue score from window-switch
rate, session length, local time, voice error and undo rate; at most one wind-down offer, "not now"
defers a full cycle), 3A/3B (ActivityWatch read over 127.0.0.1 only; fails closed offline), M1 (the
fatigue offer is a Proposal through the membrane), M3 (HIVE actors refused) and HV4-05 (rotation
ACTIVE / CONSOLIDATING / DORMANT / OVERRIDE derived from biological_state).

Pure deterministic Python: no model imports, no cloud SDKs, no telemetry. The only network code is the
ActivityWatch loopback client, which refuses every non-127.0.0.1 URL and never follows redirects.
"""
from __future__ import annotations

import json
import math
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

HANDSFREE_LEVEL = "H3"  # fully automatic: needs no device contact and no network

Rotation = Literal["ACTIVE", "CONSOLIDATING", "DORMANT", "OVERRIDE"]
_ROTATION_BY_MODE: dict[str, Rotation] = {
    "deep_focus": "ACTIVE", "light_work": "ACTIVE", "transition": "ACTIVE",
    "fatigued": "CONSOLIDATING", "wind_down": "CONSOLIDATING",
    "rest": "DORMANT", "away": "DORMANT",
}
FATIGUE_RULE = "harmonia.fatigue_offer"
# Engine memory lives in reserved rule_weight rows (no schema migration on encrypted vaults).
_NEXT_OFFER_SETTING = "__setting__.fatigue_offer_next_epoch"


def rotation_for_state(mode: str, manual_lock: bool | int) -> Rotation:
    """HV4-05 mapping table. manual_lock always wins (M5)."""
    if manual_lock:
        return "OVERRIDE"
    try:
        return _ROTATION_BY_MODE[mode]
    except KeyError:
        raise ValueError(f"HV4-05: unknown biological mode {mode!r}") from None


@dataclass
class StateEngineConfig:
    """Charter §6 starting values. All per-user settings; none is a fixed law."""

    focus_cycle_minutes: int = 90
    transition_minutes: int = 15
    interruptions_per_cycle: int = 2
    fatigue_switch_threshold: int = 18  # app switches in 10 minutes that count as fragmented
    fatigue_offer_score: float = 0.6
    deep_focus_max_switches: int = 2
    deep_focus_min_streak_minutes: int = 20
    lat: float = 37.7749
    lon: float = -122.4194


# --- 2A: offline solar position (NOAA general solar position equations) ----------------------------
_PHASE_OUTPUT = {
    #           color_temp_k, brightness, speech_max_sentences, blob_energy, density
    "morning": (4500, 0.7, 2, 0.6, "normal"),
    "day": (5500, 1.0, 2, 0.8, "normal"),
    "evening": (3200, 0.5, 1, 0.4, "calm"),
    "night": (2700, 0.25, 1, 0.2, "calm"),
}


def compute_solar_phase(dt: datetime, lat: float = 37.7749, lon: float = -122.4194) -> dict[str, Any]:
    """Sun elevation from clock + lat/lon only (no API). Naive datetimes are read as local system time."""
    utc = (dt if dt.tzinfo else dt.astimezone()).astimezone(timezone.utc)
    hour = utc.hour + utc.minute / 60 + utc.second / 3600
    g = 2 * math.pi / 365 * (utc.timetuple().tm_yday - 1 + (hour - 12) / 24)
    eqtime = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                       - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
            + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    hour_angle = (hour * 60 + eqtime + 4 * lon) / 4 - 180  # degrees; negative before solar noon
    hour_angle = (hour_angle + 180) % 360 - 180
    la = math.radians(lat)
    cos_zen = math.sin(la) * math.sin(decl) + math.cos(la) * math.cos(decl) * math.cos(math.radians(hour_angle))
    elevation = 90 - math.degrees(math.acos(max(-1.0, min(1.0, cos_zen))))
    if elevation < -6:  # below civil twilight
        phase = "night"
    elif elevation < 10:
        phase = "morning" if hour_angle < 0 else "evening"
    else:
        phase = "day"
    temp, brightness, sentences, energy, density = _PHASE_OUTPUT[phase]
    return {
        "solar_phase": phase,
        "solar_elevation_deg": round(elevation, 2),
        "color_temp_k": temp,
        "brightness": brightness,
        "speech_max_sentences": sentences,
        "blob_energy": energy,
        "interface_density": density,
    }


# --- 1B: fatigue -------------------------------------------------------------------------------------
def compute_fatigue_score(
    switches_10m: float,
    session_minutes: float,
    local_hour: float,
    voice_error_rate: float = 0.0,
    undo_rate: float = 0.0,
    *,
    switch_threshold: int = 18,
) -> float:
    """Diminishing-returns score in [0, 1]. Weights: switching .40, session .20, late hour .25, voice .075, undo .075.

    ponytail: hand-set linear weights; tune per user from "too much" / "not now" history if offers misfire.
    """
    def unit(x: float) -> float:
        return 0.0 if not math.isfinite(x) else max(0.0, min(1.0, x))

    hour = float(local_hour) % 24
    late = 1.0 if (hour >= 21 or hour < 5) else 0.6 if hour >= 18 else 0.0
    score = (
        0.40 * unit(float(switches_10m) / max(1, switch_threshold))
        + 0.20 * unit(float(session_minutes) / 240)
        + 0.25 * late
        + 0.075 * unit(float(voice_error_rate))
        + 0.075 * unit(float(undo_rate))
    )
    return round(unit(score), 4)


# --- H4: ActivityWatch -------------------------------------------------------------------------------
def _ts(value: Any) -> datetime:
    return value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def signals_from_events(window_events: list[dict[str, Any]], afk_events: list[dict[str, Any]], at: datetime) -> dict[str, Any]:
    """Derive tick signals from ActivityWatch-shaped events ({timestamp, duration, data}) at time `at`."""
    win = sorted(((_ts(e["timestamp"]), e) for e in window_events), key=lambda p: p[0])
    afk = sorted(((_ts(e["timestamp"]), e) for e in afk_events), key=lambda p: p[0])
    is_afk = any(
        start <= at < start + timedelta(seconds=float(e.get("duration", 0))) and e.get("data", {}).get("status") == "afk"
        for start, e in afk
    )
    past = [(t, e["data"].get("app", "")) for t, e in win if t <= at]
    cutoff = at - timedelta(minutes=10)
    switches = sum(1 for i in range(1, len(past)) if past[i][0] > cutoff and past[i][1] != past[i - 1][1])
    streak_start = None
    for t, app in reversed(past):
        if app != past[-1][1]:
            break
        streak_start = t
    afk_ends = [start + timedelta(seconds=float(e.get("duration", 0))) for start, e in afk
                if e.get("data", {}).get("status") == "afk" and start + timedelta(seconds=float(e.get("duration", 0))) <= at]
    session_start = max(afk_ends) if afk_ends else (past[0][0] if past else at)
    if streak_start is not None:
        streak_start = max(streak_start, session_start)  # a focus streak never spans an afk break
    return {
        "ts": at,
        "available": True,
        "afk": is_afk,
        "active_app": past[-1][1] if past else None,
        "switches_10m": switches,
        "focus_streak_minutes": round((at - streak_start).total_seconds() / 60, 1) if streak_start else 0.0,
        "session_minutes": round(max(0.0, (at - session_start).total_seconds() / 60), 1),
    }


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:  # a redirect could leave loopback
        return None


class ActivityWatchAdapter:
    """Read-only ActivityWatch client, strictly 127.0.0.1 (Charter 3A). Offline means no signals, never a guess."""

    def __init__(self, base_url: str = "http://127.0.0.1:5600", *, timeout: float = 1.0):
        self.base_url = self._check_loopback(base_url.rstrip("/"))
        self.timeout = timeout
        # ProxyHandler({}) ignores HTTP(S)_PROXY env vars so no request is routed off-machine.
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())

    @staticmethod
    def _check_loopback(url: str) -> str:
        p = urllib.parse.urlsplit(url)
        if p.scheme != "http" or p.hostname != "127.0.0.1" or p.username or p.password:
            raise PermissionError(f"3A: ActivityWatch adapter only talks to http://127.0.0.1, refused {url!r}")
        return url

    def _get(self, path: str, **query: str) -> Any:
        url = self._check_loopback(self.base_url + path + (("?" + urllib.parse.urlencode(query)) if query else ""))
        with self._opener.open(url, timeout=self.timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def _events(self, buckets: dict[str, Any], bucket_type: str, start: datetime, end: datetime) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for bid, meta in buckets.items():
            if isinstance(meta, dict) and meta.get("type") == bucket_type:
                out += self._get(f"/api/0/buckets/{urllib.parse.quote(bid, safe='')}/events",
                                 start=start.isoformat(), end=end.isoformat())
        return out

    def snapshot(self, now: datetime | None = None, *, lookback_hours: int = 12) -> dict[str, Any]:
        at = now or datetime.now(timezone.utc).astimezone()
        try:
            buckets = self._get("/api/0/buckets/")
            start = at - timedelta(hours=lookback_hours)
            sig = signals_from_events(self._events(buckets, "currentwindow", start, at),
                                      self._events(buckets, "afkstatus", start, at), at)
            return {**sig, "source": "activitywatch"}
        except (urllib.error.URLError, OSError, ValueError, KeyError, TypeError):
            # 3B fail closed: no data means no fatigue inference and no nudges.
            return {"ts": at, "source": "offline", "available": False, "afk": None, "active_app": None,
                    "switches_10m": None, "focus_streak_minutes": None, "session_minutes": None}


# --- tick --------------------------------------------------------------------------------------------
def _derive_mode(cur_mode: str, sig: dict[str, Any], solar_phase: str, fatigue: float | None,
                 cycle_minute: int | None, cfg: StateEngineConfig) -> str:
    if sig.get("afk"):
        return "rest" if solar_phase == "night" else "away"
    if not sig.get("available", True) or sig.get("switches_10m") is None:
        return cur_mode  # fail closed: no data, no change
    if cur_mode == "wind_down":
        return "wind_down"  # stays until the user leaves or starts a new session
    if fatigue is not None and fatigue >= cfg.fatigue_offer_score:
        return "fatigued"
    if cycle_minute is not None and cycle_minute >= cfg.focus_cycle_minutes - cfg.transition_minutes:
        return "transition"
    if sig["switches_10m"] <= cfg.deep_focus_max_switches and (sig.get("focus_streak_minutes") or 0) >= cfg.deep_focus_min_streak_minutes:
        return "deep_focus"
    return "light_work"


def snooze_fatigue_offer(membrane: Any, now: datetime | None = None, config: StateEngineConfig | None = None,
                         *, actor: str = "user") -> float:
    """1B: no fatigue offer until one full focus cycle after `now`. Returns the epoch it is allowed again."""
    cfg = config or StateEngineConfig()
    at = now or datetime.now(timezone.utc).astimezone()
    until = at.timestamp() + cfg.focus_cycle_minutes * 60
    membrane.set_rule_weight(_NEXT_OFFER_SETTING, until, actor=actor)
    return until


def _clear_membrane_deferral(membrane: Any) -> None:
    with membrane.conn:
        membrane.conn.execute("DELETE FROM deferred_rule WHERE rule_id = ?", (FATIGUE_RULE,))


def evaluate_tick(membrane: Any, signals: dict[str, Any], config: StateEngineConfig | None = None,
                  *, actor: str = "harmonia") -> dict[str, Any]:
    """One state-engine step: solar + cycle + fatigue -> biological_state/control_state, plus at most one offer."""
    membrane._require_non_hive_actor(actor)  # M3
    cfg = config or StateEngineConfig()
    at = _ts(signals.get("ts") or datetime.now(timezone.utc).astimezone())
    if at.tzinfo is None:
        at = at.astimezone()
    solar = compute_solar_phase(at, cfg.lat, cfg.lon)
    bio = membrane.biological_state()
    session = signals.get("session_minutes")
    cycle_minute = int(session) % cfg.focus_cycle_minutes if session is not None else None
    fatigue: float | None = None
    if signals.get("switches_10m") is not None and session is not None:
        fatigue = compute_fatigue_score(
            signals["switches_10m"], session, at.hour + at.minute / 60,
            signals.get("voice_error_rate", 0.0), signals.get("undo_rate", 0.0),
            switch_threshold=cfg.fatigue_switch_threshold,
        )
    mode = _derive_mode(bio["mode"], signals, solar["solar_phase"], fatigue, cycle_minute, cfg)

    offer: dict[str, Any] | None = None
    suppressed: str | None = None
    # 1B: any "not now" (spoken via membrane.override or defer_wind_down) becomes one full focus cycle on
    # this engine's clock. The membrane's own deferral ends at the next transition, which never comes
    # while the user stays fatigued, so it is converted here instead of left to linger.
    if membrane._is_rule_deferred(FATIGUE_RULE, membrane._current_budget()["cycle_start_ts"]):
        snooze_fatigue_offer(membrane, at, cfg, actor=actor)
        _clear_membrane_deferral(membrane)
    wants_offer = (
        mode == "fatigued" and fatigue is not None
        and signals["switches_10m"] >= cfg.fatigue_switch_threshold
    )
    if wants_offer:
        nxt = membrane.rule_weight(_NEXT_OFFER_SETTING)
        rw = membrane.rule_weight(FATIGUE_RULE)
        if nxt and at.timestamp() < float(nxt["threshold"]):
            suppressed = "cooldown: one offer per cycle, not now defers a full cycle"
        elif rw and fatigue < float(rw["threshold"]):
            suppressed = "too_much threshold"
        else:
            # Submitted before the mode flips to fatigued, so the offer is judged under the current rotation.
            offer = membrane.submit({
                "id": f"fatigue-{int(at.timestamp())}",
                "source": "harmonia",
                "kind": "nudge",
                "interruption_class": "timely",
                "risk_tier": 0,
                "data_class": "P0",
                "payload": {"say": "You've been switching a lot for ten minutes. Snapshot and wind down?",
                            "actions": ["wind_down", "not_now"]},
                "provenance": {
                    "rule_id": FATIGUE_RULE,
                    "why_plain": f"{signals['switches_10m']} window switches in ten minutes with fatigue score {fatigue:.2f}.",
                    "signals": [{"name": "switches_10m", "value": signals["switches_10m"]},
                                {"name": "session_minutes", "value": session},
                                {"name": "fatigue_score", "value": fatigue}],
                },
                "overrides": ["not_now", "too_much", "why", "wind_down"],
                "signal_score": fatigue,
            }, actor=actor)
            snooze_fatigue_offer(membrane, at, cfg, actor=actor)

    membrane.set_biological_state(
        mode=mode, solar_phase=solar["solar_phase"], cycle_minute=cycle_minute,
        fatigue_score=fatigue, stress_score=signals.get("stress_score"), actor=actor,
    )
    return {
        "ts": at.isoformat(),
        "mode": mode,
        "rotation": membrane.control_state()["rotation"],
        "fatigue_score": fatigue,
        "cycle_minute": cycle_minute,
        "solar": solar,
        "offer": offer,
        "offer_suppressed": suppressed,
    }


# --- H4 replay fixture -------------------------------------------------------------------------------
def _build_fixture() -> dict[str, Any]:
    """A recorded weekday (2026-12-18, San Francisco, PST) as ActivityWatch window + afk events."""
    tz = timezone(timedelta(hours=-8))
    day = datetime(2026, 12, 18, tzinfo=tz)

    def t(hhmm: str) -> datetime:
        h, m = hhmm.split(":")
        return day + timedelta(hours=int(h), minutes=int(m))

    # (start, end, apps cycled, seconds per window event)
    work = [
        ("07:30", "09:45", ["editor"], 300),                          # deep focus
        ("09:45", "12:00", ["editor", "browser", "chat"], 180),       # light work
        ("12:45", "13:15", ["browser", "chat", "mail", "editor"], 30),  # short post-lunch burst: no offer
        ("13:15", "15:30", ["editor"], 300),
        ("16:15", "19:00", ["editor", "browser", "chat"], 180),
        ("19:00", "20:15", ["browser", "chat", "mail", "editor"], 30),  # high-switching evening: one offer
    ]
    afk = [("06:00", "07:30"), ("12:00", "12:45"), ("15:30", "16:15"), ("20:15", "22:05")]
    window_events: list[dict[str, Any]] = []
    for start, end, apps, step in work:
        cur, i = t(start), 0
        while cur < t(end):
            window_events.append({"timestamp": cur.isoformat(), "duration": step, "data": {"app": apps[i % len(apps)]}})
            cur += timedelta(seconds=step)
            i += 1
    afk_events = [{"timestamp": t(a).isoformat(), "duration": (t(b) - t(a)).total_seconds(), "data": {"status": "afk"}}
                  for a, b in afk]
    return {
        "date": "2026-12-18",
        "lat": 37.7749,
        "lon": -122.4194,
        "start": t("06:00").isoformat(),
        "end": t("22:00").isoformat(),
        "tick_minutes": 5,
        "window_events": window_events,
        "afk_events": afk_events,
        "expected": {
            "offers": 1,
            "offer_window": (t("19:00").isoformat(), t("20:15").isoformat()),
            "mode_sequence": [
                "rest", "away",                                                   # asleep, then pre-work
                "light_work", "deep_focus", "transition", "deep_focus",           # morning focus cycle
                "light_work", "transition", "light_work", "transition",           # late-morning light work
                "away",                                                           # lunch
                "light_work", "deep_focus", "transition", "deep_focus",           # post-lunch burst, afternoon
                "away",                                                           # break
                "light_work", "transition", "light_work", "transition",           # evening session
                "fatigued",                                                       # high switching: one offer
                "rest",                                                           # night
            ],
        },
    }


RECORDED_DAY_REPLAY_FIXTURE: dict[str, Any] = _build_fixture()


def replay_activity_day(membrane: Any, events: dict[str, Any] | None = None,
                        config: StateEngineConfig | None = None) -> dict[str, Any]:
    """Step H4 done-check: replay a recorded ActivityWatch day tick by tick through evaluate_tick."""
    fx = events or RECORDED_DAY_REPLAY_FIXTURE
    cfg = config or StateEngineConfig(lat=fx.get("lat", 37.7749), lon=fx.get("lon", -122.4194))
    at, end = _ts(fx["start"]), _ts(fx["end"])
    step = timedelta(minutes=int(fx.get("tick_minutes", 5)))
    transitions: list[dict[str, str]] = []
    offers: list[dict[str, Any]] = []
    ticks = 0
    while at <= end:
        tick = evaluate_tick(membrane, signals_from_events(fx["window_events"], fx["afk_events"], at), cfg)
        ticks += 1
        if not transitions or transitions[-1]["mode"] != tick["mode"]:
            transitions.append({"ts": tick["ts"], "mode": tick["mode"], "rotation": tick["rotation"]})
        if tick["offer"]:
            offers.append({"ts": tick["ts"], "id": tick["offer"]["id"], "decision": tick["offer"]["decision"]})
        at += step
    return {
        "ticks": ticks,
        "transitions": transitions,
        "mode_sequence": [t["mode"] for t in transitions],
        "rotations_seen": sorted({t["rotation"] for t in transitions}),
        "offers": offers,
    }
