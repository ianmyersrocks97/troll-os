// Unified Xbox 4-paddle + hand-gesture action bus for Troll OS.
// Charter invariants:
// - Neither gamepad paddles nor hand gestures can approve T2 plans (canApproveT2 is always false).
// - LB+RB+P4 or P1+P4 held for stopHoldMs triggers emergency STOP with zero model in path.
// - P1 voice push-to-talk is blocked whenever STOP is active and never auto-executes.

export const XBOX_BUTTONS = Object.freeze({
  A: 0,
  B: 1,
  X: 2,
  Y: 3,
  LB: 4,
  RB: 5,
  LT: 6,
  RT: 7,
  View: 8,
  Menu: 9,
  LS: 10,
  RS: 11,
  DUp: 12,
  DDown: 13,
  DLeft: 14,
  DRight: 15,
})

export const DEFAULT_PADDLE_INDICES = Object.freeze({
  P1: 16,
  P2: 17,
  P3: 18,
  P4: 19,
})

export const PADDLE_KEY_FALLBACKS = Object.freeze({
  F13: 'P1',
  F14: 'P2',
  F15: 'P3',
  F16: 'P4',
})

export const GESTURE_TO_ACTION = Object.freeze({
  G01: 'aim_pointer',
  G02: 'cancel_or_back',
  G03: 'grab_edit',
  G04: 'select_primary',
  G05: 'orbit_or_scroll',
  G06: 'pan_view',
  G07: 'select_primary',
  G08: 'context_actions',
  G09: 'drag_handle',
  G10: 'grab_edit',
  G11: 'release_edit',
  G12: 'toggle_inspector',
  G13: 'zoom_in',
  G14: 'zoom_out',
})

export const CONTEXT_BINDINGS = Object.freeze({
  everywhere: Object.freeze({
    select_primary: 'activate_focused',
    cancel_or_back: 'back_or_close',
    context_actions: 'open_menu',
    toggle_inspector: 'toggle_details',
    undo_or_prev: 'undo_or_prev',
    redo_or_next: 'redo_or_next',
    pan_view: 'move_focus',
    orbit_or_scroll: 'scroll_view',
    zoom_in: 'zoom_in',
    zoom_out: 'zoom_out',
  }),
  '3d_sandbox': Object.freeze({
    select_primary: 'interact_or_place',
    cancel_or_back: 'clear_or_back',
    context_actions: 'open_ring_menu',
    toggle_inspector: 'toggle_zones',
    undo_or_prev: 'undo',
    redo_or_next: 'cycle_look_next',
    pan_view: 'move_player',
    orbit_or_scroll: 'orbit_or_look',
    zoom_in: 'zoom_in',
    zoom_out: 'zoom_out',
  }),
  document: Object.freeze({
    select_primary: 'select_block',
    cancel_or_back: 'clear_selection',
    context_actions: 'format_menu',
    toggle_inspector: 'toggle_outline',
    undo_or_prev: 'undo',
    redo_or_next: 'redo',
    pan_view: 'scroll_page',
    orbit_or_scroll: 'scroll_horizontal',
    zoom_in: 'zoom_in',
    zoom_out: 'zoom_out',
  }),
  video: Object.freeze({
    select_primary: 'play_pause_or_select_clip',
    cancel_or_back: 'deselect_clip',
    context_actions: 'clip_menu',
    toggle_inspector: 'toggle_properties',
    undo_or_prev: 'prev_frame_or_undo',
    redo_or_next: 'next_frame_or_redo',
    pan_view: 'scrub_timeline',
    orbit_or_scroll: 'scroll_tracks',
    zoom_in: 'zoom_timeline_in',
    zoom_out: 'zoom_timeline_out',
  }),
  audio: Object.freeze({
    select_primary: 'toggle_region_or_play',
    cancel_or_back: 'deselect_region',
    context_actions: 'track_menu',
    toggle_inspector: 'toggle_mixer',
    undo_or_prev: 'undo_or_prev_bar',
    redo_or_next: 'redo_or_next_bar',
    pan_view: 'scrub_playhead',
    orbit_or_scroll: 'adjust_level',
    zoom_in: 'zoom_waveform_in',
    zoom_out: 'zoom_waveform_out',
  }),
})

const BUTTON_TO_ACTION = Object.freeze([
  [XBOX_BUTTONS.A, 'select_primary'],
  [XBOX_BUTTONS.B, 'cancel_or_back'],
  [XBOX_BUTTONS.X, 'context_actions'],
  [XBOX_BUTTONS.Y, 'toggle_inspector'],
  [XBOX_BUTTONS.View, 'toggle_inspector'],
  [XBOX_BUTTONS.Menu, 'context_actions'],
  [XBOX_BUTTONS.LS, 'grab_edit'],
  [XBOX_BUTTONS.RS, 'release_edit'],
])
const DEFERRED_TAP_BUTTONS = Object.freeze([
  ['LB', 'undo_or_prev'],
  ['RB', 'redo_or_next'],
])
const CHORD_BUTTONS = Object.freeze(['LB', 'RB', 'P1', 'P4'])
const GESTURE_NUMERIC_FIELDS = Object.freeze(['dx', 'dy', 'dz', 'value', 'x', 'y'])

const clampAxis = (v, dz, scale) => {
  if (!Number.isFinite(v)) return 0
  const mag = Math.abs(v)
  if (mag < dz) return 0
  const norm = Math.min(1, (mag - dz) / Math.max(0.01, 1 - dz))
  return Math.sign(v) * norm * scale
}

const btnPressed = (gp, idx) => {
  const b = gp?.buttons?.[idx]
  return Boolean(b && (b.pressed || (typeof b.value === 'number' && b.value > 0.5)))
}

const btnValue = (gp, idx) => {
  const b = gp?.buttons?.[idx]
  if (!b) return 0
  if (typeof b.value === 'number' && Number.isFinite(b.value)) return Math.max(0, Math.min(1, b.value))
  return b.pressed ? 1 : 0
}

export function createUnifiedController({
  onAction = null,
  onStop = null,
  context = 'everywhere',
  deadzone = 0.14,
  precisionScale = 0.25,
  stopHoldMs = 1200,
  p3HoldMs = 450,
  paddleIndices = DEFAULT_PADDLE_INDICES,
} = {}) {
  const paddles = {
    P1: paddleIndices?.P1 ?? DEFAULT_PADDLE_INDICES.P1,
    P2: paddleIndices?.P2 ?? DEFAULT_PADDLE_INDICES.P2,
    P3: paddleIndices?.P3 ?? DEFAULT_PADDLE_INDICES.P3,
    P4: paddleIndices?.P4 ?? DEFAULT_PADDLE_INDICES.P4,
  }
  const dz = Math.max(0, Math.min(0.45, Number.isFinite(deadzone) ? deadzone : 0.14))
  const prec = Math.max(0.05, Math.min(1, Number.isFinite(precisionScale) ? precisionScale : 0.25))
  const stopMs = Math.max(200, Number.isFinite(stopHoldMs) ? stopHoldMs : 1200)
  const p3Ms = Math.max(150, Number.isFinite(p3HoldMs) ? p3HoldMs : 450)

  let activeContext = Object.hasOwn(CONTEXT_BINDINGS, context) ? context : 'everywhere'
  let stopped = false
  let precisionHeld = false
  let voiceHeld = false
  let stopHoldElapsed = 0
  let stopFired = false
  let grabbing = false
  let p3Down = false
  let p3Elapsed = 0
  let p3HoldFired = false

  const prevButtons = new Set()
  const keyPaddles = new Set()
  const chordUsed = new Set()
  let lastGamepad = null

  function emit(action, source, extra = {}) {
    if (stopped && action !== 'emergency_stop') return null
    const ctxMap = CONTEXT_BINDINGS[activeContext] || CONTEXT_BINDINGS.everywhere
    const evt = {
      ...extra,
      action,
      binding: ctxMap[action] ?? action,
      source,
      context: activeContext,
      precision: precisionHeld,
      canApproveT2: false,
    }
    onAction?.(evt)
    return evt
  }

  function updatePaddles(curr, dtMs, source) {
    const p1 = curr.has('P1')
    const p2 = curr.has('P2')
    const p3 = curr.has('P3')
    const p4 = curr.has('P4')
    const lb = curr.has('LB')
    const rb = curr.has('RB')

    // Hardware-priority STOP chord wins over every other input; zero model in path.
    const stopChord = (lb && rb && p4) || (p1 && p4)
    if (stopChord) {
      for (const name of CHORD_BUTTONS) {
        if (curr.has(name)) chordUsed.add(name)
      }
      if (voiceHeld) {
        voiceHeld = false
        emit('voice_ptt_hold', source, {phase: 'up', cancelled: true})
      }
      p3Down = false
      p3Elapsed = 0
      p3HoldFired = false
      stopHoldElapsed += Math.max(0, dtMs)
      if (stopHoldElapsed >= stopMs && !stopFired) {
        stopFired = true
        stopped = true
        grabbing = false
        const reason = (lb && rb && p4) ? 'LB+RB+P4' : 'P1+P4'
        const evt = {
          action: 'emergency_stop',
          binding: 'emergency_stop',
          source,
          chord: reason,
          context: activeContext,
          precision: false,
          canApproveT2: false,
        }
        onStop?.(evt)
        onAction?.(evt)
      }
      // Suppress paddle/button actions while STOP chord is held.
      precisionHeld = p2
      return true
    }

    stopHoldElapsed = 0
    stopFired = false

    if (p2 !== precisionHeld) {
      precisionHeld = p2
      emit('edit_precision_hold', source, {phase: p2 ? 'down' : 'up', scale: p2 ? prec : 1})
    }

    const wasP1 = prevButtons.has('P1')
    if (p1 !== wasP1) {
      if (p1) {
        if (!stopped && !chordUsed.has('P1')) {
          voiceHeld = true
          emit('voice_ptt_hold', source, {phase: 'down'})
        }
      } else {
        chordUsed.delete('P1')
        if (voiceHeld) {
          voiceHeld = false
          emit('voice_ptt_hold', source, {phase: 'up'})
        }
      }
    }

    const wasP3 = prevButtons.has('P3')
    if (p3 && !wasP3) {
      p3Down = true
      p3Elapsed = 0
      p3HoldFired = false
    } else if (p3 && p3Down) {
      p3Elapsed += Math.max(0, dtMs)
      if (p3Elapsed >= p3Ms && !p3HoldFired) {
        p3HoldFired = true
        emit('clarify_or_readback', source, {phase: 'hold', mode: 'edit_draft'})
      }
    } else if (!p3 && wasP3) {
      if (p3Down && !p3HoldFired) {
        emit('clarify_or_readback', source, {phase: 'tap', mode: 'readback'})
      }
      p3Down = false
      p3Elapsed = 0
      p3HoldFired = false
    }

    // P4 emits on tap release only when it was not part of a STOP chord.
    const wasP4 = prevButtons.has('P4')
    if (!p4 && wasP4) {
      const usedInChord = chordUsed.delete('P4')
      if (!usedInChord) {
        emit('toggle_gesture_bridge', source, {phase: 'tap'})
      }
    }
    return false
  }

  function snapshotButtons(gp) {
    const curr = new Set(keyPaddles)
    if (gp) {
      for (const [name, idx] of Object.entries(XBOX_BUTTONS)) {
        if (btnPressed(gp, idx)) curr.add(name)
      }
      for (const [name, idx] of Object.entries(paddles)) {
        if (btnPressed(gp, idx)) curr.add(name)
      }
    }
    return curr
  }

  function commitPrev(curr) {
    prevButtons.clear()
    for (const k of curr) prevButtons.add(k)
  }

  function pollGamepad(gp, dtMs = 16.67) {
    lastGamepad = gp || null
    const curr = snapshotButtons(lastGamepad)
    if (!lastGamepad && !keyPaddles.size) {
      stopHoldElapsed = 0
      stopFired = false
      chordUsed.clear()
      if (voiceHeld) {
        voiceHeld = false
        emit('voice_ptt_hold', 'gamepad', {phase: 'up', cancelled: true})
      }
      if (precisionHeld) {
        precisionHeld = false
        emit('edit_precision_hold', 'gamepad', {phase: 'up', scale: 1})
      }
      p3Down = false
      p3Elapsed = 0
      p3HoldFired = false
      grabbing = false
      commitPrev(curr)
      return
    }
    const chordActive = updatePaddles(curr, dtMs, 'gamepad')
    if (chordActive || stopped) {
      commitPrev(curr)
      return
    }

    if (lastGamepad) {
      for (const [idx, action] of BUTTON_TO_ACTION) {
        const name = Object.keys(XBOX_BUTTONS).find(k => XBOX_BUTTONS[k] === idx)
        if (!name) continue
        if (curr.has(name) && !prevButtons.has(name)) {
          if (action === 'grab_edit') grabbing = true
          if (action === 'release_edit') grabbing = false
          emit(action, 'gamepad', {button: name, phase: 'down'})
        }
      }
      for (const [name, action] of DEFERRED_TAP_BUTTONS) {
        if (!curr.has(name) && prevButtons.has(name)) {
          const usedInChord = chordUsed.delete(name)
          if (!usedInChord) {
            emit(action, 'gamepad', {button: name, phase: 'tap'})
          }
        }
      }

      const dpadX = (curr.has('DRight') ? 1 : 0) - (curr.has('DLeft') ? 1 : 0)
      const dpadY = (curr.has('DDown') ? 1 : 0) - (curr.has('DUp') ? 1 : 0)
      const dpadChanged = ['DUp', 'DDown', 'DLeft', 'DRight'].some(k => curr.has(k) && !prevButtons.has(k))
      if (dpadChanged && (dpadX !== 0 || dpadY !== 0)) {
        emit('aim_pointer', 'gamepad', {dx: dpadX, dy: dpadY, dpad: true, scale: precisionHeld ? prec : 1})
      }

      const scale = precisionHeld ? prec : 1
      const axes = Array.isArray(lastGamepad.axes) ? lastGamepad.axes : []
      const lx = clampAxis(axes[0] ?? 0, dz, scale)
      const ly = clampAxis(axes[1] ?? 0, dz, scale)
      const rx = clampAxis(axes[2] ?? 0, dz, scale)
      const ry = clampAxis(axes[3] ?? 0, dz, scale)
      if (lx !== 0 || ly !== 0) {
        emit('pan_view', 'gamepad', {dx: lx, dy: ly, scale})
      }
      if (rx !== 0 || ry !== 0) {
        emit(grabbing ? 'drag_handle' : 'orbit_or_scroll', 'gamepad', {dx: rx, dy: ry, scale})
      }

      const lt = btnValue(lastGamepad, XBOX_BUTTONS.LT)
      const rt = btnValue(lastGamepad, XBOX_BUTTONS.RT)
      if (lt >= dz) emit('zoom_out', 'gamepad', {value: Math.min(1, lt) * scale, scale})
      if (rt >= dz) emit('zoom_in', 'gamepad', {value: Math.min(1, rt) * scale, scale})
    }

    commitPrev(curr)
  }

  function handleKey(code, pressed, dtMs = 0) {
    const paddle = PADDLE_KEY_FALLBACKS[code]
    if (!paddle) return false
    if (pressed) keyPaddles.add(paddle)
    else keyPaddles.delete(paddle)
    const curr = snapshotButtons(lastGamepad)
    updatePaddles(curr, dtMs, 'keyboard_paddle')
    commitPrev(curr)
    return true
  }

  function tick(dtMs = 16.67) {
    const curr = snapshotButtons(lastGamepad)
    updatePaddles(curr, dtMs, keyPaddles.size ? 'keyboard_paddle' : 'gamepad')
    commitPrev(curr)
  }

  function ingestGesture(gestureId, payload = {}) {
    const action = GESTURE_TO_ACTION[gestureId]
    if (!action) return null
    if (stopped) return null
    const scale = precisionHeld ? prec : 1
    const safe = {gestureId, scale}
    if (payload && typeof payload === 'object') {
      for (const key of GESTURE_NUMERIC_FIELDS) {
        const v = payload[key]
        if (typeof v === 'number' && Number.isFinite(v)) {
          safe[key] = (key === 'dx' || key === 'dy' || key === 'dz' || key === 'value') ? v * scale : v
        }
      }
      if (payload.hand === 'left' || payload.hand === 'right' || payload.hand === 'both') {
        safe.hand = payload.hand
      }
    }
    if (action === 'grab_edit') grabbing = true
    if (action === 'release_edit') grabbing = false
    return emit(action, 'gesture', safe)
  }

  return {
    setContext(next) {
      if (Object.hasOwn(CONTEXT_BINDINGS, next)) activeContext = next
      return activeContext
    },
    setStopped(flag) {
      stopped = Boolean(flag)
      if (stopped) {
        voiceHeld = false
        p3Down = false
        p3Elapsed = 0
        p3HoldFired = false
        grabbing = false
      }
      return stopped
    },
    isPrecisionHeld: () => precisionHeld,
    isVoiceHeld: () => voiceHeld,
    isStopped: () => stopped,
    pollGamepad,
    handleKey,
    tick,
    ingestGesture,
    snapshot: () => ({
      context: activeContext,
      stopped,
      precisionHeld,
      voiceHeld,
      grabbing,
      stopHoldElapsed,
      paddleIndices: {...paddles},
    }),
  }
}
