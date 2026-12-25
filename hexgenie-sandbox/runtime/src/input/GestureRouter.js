/**
 * GestureRouter: maps MediaPipe / MyR5 hand gestures and desktop hotkeys (1-4)
 * to declarative AbilityManifest IDs. Compatible with HexGenieOS combatTracker
 * pose labels as well as direct AbilityManifest gesture tokens.
 */
const DEFAULT_POSE_ALIASES = Object.freeze({
  FIST: 'FIST_SLAM',
  SLAM: 'FIST_SLAM',
  PALM: 'OPEN_PALM_PUSH',
  OPEN_PALM: 'OPEN_PALM_PUSH',
  SWIPE_UP: 'UPWARD_SWIPE',
  FLIGHT_UP: 'UPWARD_SWIPE',
  TWO_HAND_BEAM: 'TWO_HAND_THRUST_HOLD',
  TWO_HAND_GATHER: 'TWO_HAND_THRUST_HOLD',
})

export class GestureRouter {
  constructor({ onTrigger = null, poseAliases = DEFAULT_POSE_ALIASES } = {}) {
    this._gestureToAbility = new Map()
    this._hotkeyToAbility = new Map()
    this._listeners = new Set()
    this._poseAliases = { ...DEFAULT_POSE_ALIASES, ...poseAliases }
    this._boundKeydown = null
    this.lastEvent = null

    if (typeof onTrigger === 'function') {
      this._listeners.add(onTrigger)
    }
  }

  loadManifest(manifest) {
    this._gestureToAbility.clear()
    this._hotkeyToAbility.clear()
    const abilities = Array.isArray(manifest?.abilities) ? manifest.abilities : []
    for (const ability of abilities) {
      if (ability?.gesture && ability?.id) {
        this._gestureToAbility.set(String(ability.gesture).toUpperCase(), ability.id)
      }
      if (ability?.hotkey && ability?.id) {
        this._hotkeyToAbility.set(String(ability.hotkey), ability.id)
      }
    }
    return {
      gestures: this._gestureToAbility.size,
      hotkeys: this._hotkeyToAbility.size,
    }
  }

  subscribe(listener) {
    if (typeof listener !== 'function') {
      throw new TypeError('GestureRouter listener must be a function')
    }
    this._listeners.add(listener)
    return () => this._listeners.delete(listener)
  }

  resolveGesture(gestureName) {
    if (!gestureName || typeof gestureName !== 'string') return null
    const normalized = gestureName.trim().toUpperCase()
    const canonical = this._poseAliases[normalized] || normalized
    return this._gestureToAbility.get(canonical) || null
  }

  resolveHotkey(key) {
    if (!key || typeof key !== 'string') return null
    return this._hotkeyToAbility.get(key.trim()) || null
  }

  dispatchGesture(gestureName, meta = {}) {
    const abilityId = this.resolveGesture(gestureName)
    if (!abilityId) {
      return { matched: false, abilityId: null, gesture: gestureName }
    }
    return this._emit({ source: 'gesture', gesture: String(gestureName).toUpperCase(), abilityId, meta })
  }

  /**
   * Adapter hook for HexGenieOS MediaPipe / MyR5 frames:
   * accepts `{ pose, palm, twoHandHold, upwardSwipe, fistSlam }` payloads.
   */
  ingestMediaPipeFrame(frame = {}) {
    if (!frame || typeof frame !== 'object') {
      return { matched: false, abilityId: null }
    }
    if (frame.twoHandHold) return this.dispatchGesture('TWO_HAND_THRUST_HOLD', { sourceFrame: 'mediapipe' })
    if (frame.upwardSwipe) return this.dispatchGesture('UPWARD_SWIPE', { sourceFrame: 'mediapipe' })
    if (frame.fistSlam) return this.dispatchGesture('FIST_SLAM', { sourceFrame: 'mediapipe' })
    if (frame.palm) return this.dispatchGesture('OPEN_PALM_PUSH', { sourceFrame: 'mediapipe' })
    if (typeof frame.pose === 'string') return this.dispatchGesture(frame.pose, { sourceFrame: 'mediapipe' })
    return { matched: false, abilityId: null }
  }

  dispatchHotkey(key, meta = {}) {
    const abilityId = this.resolveHotkey(key)
    if (!abilityId) {
      return { matched: false, abilityId: null, key }
    }
    return this._emit({ source: 'hotkey', key: String(key), abilityId, meta })
  }

  attachKeyboard(target = globalThis.window) {
    if (!target || typeof target.addEventListener !== 'function') return () => {}
    this.detachKeyboard(target)
    this._boundKeydown = event => {
      if (event.repeat || event.ctrlKey || event.metaKey || event.altKey) return
      const tag = event.target?.tagName?.toUpperCase()
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return
      const res = this.dispatchHotkey(event.key)
      if (res.matched && typeof event.preventDefault === 'function') {
        event.preventDefault()
      }
    }
    target.addEventListener('keydown', this._boundKeydown)
    return () => this.detachKeyboard(target)
  }

  detachKeyboard(target = globalThis.window) {
    if (this._boundKeydown && target && typeof target.removeEventListener === 'function') {
      target.removeEventListener('keydown', this._boundKeydown)
      this._boundKeydown = null
    }
  }

  _emit(event) {
    const payload = { ...event, timestampMs: Date.now() }
    this.lastEvent = payload
    const results = []
    for (const listener of this._listeners) {
      results.push(listener(payload))
    }
    return { matched: true, ...payload, results }
  }
}
