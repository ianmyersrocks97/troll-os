// WO-31 emulated watch and phone views plus discrete 2.5D poses resolver (K5 + K7).
// Zero external dependencies; Node 24 native TypeScript stripping compatible.
// Mirrors scaffold/v4_forge/a2ui_covers.py security rules: no URLs, scripts, duplicate keys,
// unknown keys, engagement triggers, or remote approve/ship actions.
import type {Snapshot} from './replay.mts'
import {layout} from './layout.mts'

export const WATCH_LOW_BATTERY_PCT = 30
export const WATCH_DEFAULT_STALE_MS = 60_000
export const WATCH_MAX_BYTES = 4096
export const WATCH_HARDWARE_NOTE = 'Emulated viewport only — physical wearable hardware NOT_RUN'
export const WATCH_ALLOWED_MODES = ['minimal_glyph', 'code_driven_ui'] as const
export const WATCH_ALLOWED_LAYOUTS = ['glyph_only', 'timeline', 'smart_stack'] as const
export const WATCH_ONLY_ACTION = Object.freeze({id: 'open_on_pc', label: 'Open on PC'} as const)

export type WatchMode = typeof WATCH_ALLOWED_MODES[number]
export type WatchLayout = typeof WATCH_ALLOWED_LAYOUTS[number]
export type VisualMode = 'full' | 'compact' | 'poses' | 'still'
export type WatchAction = {id: 'open_on_pc'; label: 'Open on PC'}
export type WatchPayload = {
  mode: WatchMode
  layout: WatchLayout
  title: string
  subtitle?: string
  glyph: string
  activeCount: number
  blockerCount: number
  ageMs: number | null
  stale: boolean
  monochrome: boolean
  actions: WatchAction[]
  hardware_tested: false
  hardware_note: typeof WATCH_HARDWARE_NOTE
}

const ALLOWED_KEYS = new Set([
  'mode', 'layout', 'title', 'subtitle', 'glyph',
  'activeCount', 'blockerCount', 'ageMs', 'stale',
  'monochrome', 'actions', 'hardware_tested', 'hardware_note',
])

const FORBIDDEN_KEY_FRAGMENTS = [
  'expire', 'expiry', 'limitedtime', 'countdown', 'timer', 'deadline', 'lastchance', 'streak',
  'badge', 'unread', 'notificationcount', 'notify', 'push', 'reminder',
  'script', 'onclick', 'onload', 'handler', 'href', 'src', 'url', 'uri', 'fetch', 'exec', 'eval',
  'code', 'html', 'import', 'endpoint', 'webhook',
]

const ZERO_WIDTH_RE = /[\u061c\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff\u00ad\u034f\u180e]/g
const CONTROL_OR_BIDI_RE = /[\u0000-\u001f\u007f-\u009f\u061c\u034f\u180e\u2028-\u2029\p{Cf}]/u
const DANGEROUS_KEYS = new Set(['__proto__', 'constructor', 'prototype', 'toJSON'])
const EXECUTABLE_TEXT_RE = new RegExp(
  '(?:<\\s*/?\\s*[a-z!]|(?<![a-z0-9])(?:javascript|vbscript|data|blob|file):|[a-z][a-z0-9+.-]*://|//\\s*[a-z0-9]|\\bon[a-z]+\\s*=|\\beval\\s*\\(|\\bfunction\\s*\\(|=>|\\$\\{|\\{\\{|\\bimport\\s*\\(|\\brequire\\s*\\(|\\bfetch\\s*\\()',
  'i',
)
const FORBIDDEN_DISPLAY_TEXT_RE = new RegExp(
  '(?:\\b(?:approve|ship|deploy|sudo|powershell|cmd\\.exe|badge|badges|streak|streaks|timer|countdown|expires?|expiring|deadline|last\\s+chance|limited\\s+time|unread)\\b|\\brm\\s+-[a-z]*[rf]|\\b(?:bash|sh)\\s+-c\\b|(?<![a-z0-9])mailto:|\\S+@\\S+\\.\\S+)',
  'i',
)
const GLYPH_RE = /^[a-z0-9_-]{1,16}$/
const MAX_DEPTH = 6
const hasOwn = (obj: object, key: string): boolean => Object.prototype.hasOwnProperty.call(obj, key)

function normalizeText(s: string): string {
  return s.normalize('NFKC').replace(ZERO_WIDTH_RE, '')
}

function assertSafeRawObject(value: unknown, depth = 0): void {
  if (depth > MAX_DEPTH) throw Error('watch payload nested too deeply')
  if (typeof value === 'number' && !Number.isFinite(value)) {
    throw Error('non-finite number refused')
  }
  if (value === undefined || typeof value === 'function' || typeof value === 'symbol' || typeof value === 'bigint') {
    throw Error('non-JSON value refused')
  }
  if (value === null || typeof value !== 'object') return
  if (Object.getOwnPropertySymbols(value).length > 0) {
    throw Error('symbol keys refused')
  }
  if (Array.isArray(value)) {
    if (Object.getPrototypeOf(value) !== Array.prototype) {
      throw Error('custom array prototype refused')
    }
    const len = value.length
    for (const key of Object.getOwnPropertyNames(value)) {
      if (key === 'length') continue
      if (DANGEROUS_KEYS.has(key)) throw Error(`dangerous key '${key}' refused`)
      const idx = Number(key)
      if (!Number.isInteger(idx) || idx < 0 || idx >= len || String(idx) !== key) {
        throw Error(`extra array property '${key}' refused`)
      }
      const desc = Object.getOwnPropertyDescriptor(value, key)
      if (!desc || desc.get !== undefined || desc.set !== undefined || desc.enumerable !== true) {
        throw Error(`accessor or non-enumerable array entry '${key}' refused`)
      }
      assertSafeRawObject(desc.value, depth + 1)
    }
    return
  }
  const proto = Object.getPrototypeOf(value)
  if (proto !== Object.prototype && proto !== null) {
    throw Error('custom object prototype refused')
  }
  for (const key of Object.getOwnPropertyNames(value)) {
    if (DANGEROUS_KEYS.has(key)) throw Error(`dangerous key '${key}' refused`)
    const desc = Object.getOwnPropertyDescriptor(value, key)
    if (!desc || desc.get !== undefined || desc.set !== undefined || desc.enumerable !== true) {
      throw Error(`accessor or non-enumerable property '${key}' refused`)
    }
    assertSafeRawObject(desc.value, depth + 1)
  }
}

function assertSafePrototypes(value: unknown, depth = 0): void {
  if (depth > MAX_DEPTH) throw Error('watch payload nested too deeply')
  if (value === null || typeof value !== 'object') return
  if (Array.isArray(value)) {
    value.forEach(item => assertSafePrototypes(item, depth + 1))
    return
  }
  const proto = Object.getPrototypeOf(value)
  if (proto !== Object.prototype && proto !== null) {
    throw Error('custom object prototype refused')
  }
  for (const key of Object.getOwnPropertyNames(value)) {
    if (DANGEROUS_KEYS.has(key)) throw Error(`dangerous key '${key}' refused`)
    assertSafePrototypes((value as Record<string, unknown>)[key], depth + 1)
  }
}

function scanValue(value: unknown, path = '$', depth = 0): void {
  if (depth > MAX_DEPTH) throw Error('watch payload nested too deeply')
  if (Array.isArray(value)) {
    value.forEach((v, i) => scanValue(v, `${path}[${i}]`, depth + 1))
    return
  }
  if (value !== null && typeof value === 'object') {
    for (const [k, v] of Object.entries(value)) {
      const normKey = normalizeText(k).toLowerCase().replace(/[_\-\s]/g, '')
      if (FORBIDDEN_KEY_FRAGMENTS.some(f => normKey.includes(f))) {
        throw Error(`forbidden key '${k}' at ${path}`)
      }
      scanValue(v, `${path}.${k}`, depth + 1)
    }
    return
  }
  if (typeof value === 'string') {
    if (EXECUTABLE_TEXT_RE.test(normalizeText(value))) {
      throw Error(`executable or external text refused at ${path}`)
    }
  } else if (typeof value === 'number' && !Number.isFinite(value)) {
    throw Error(`non-finite number refused at ${path}`)
  }
}

// Strict JSON parser that rejects duplicate object keys, NaN/Infinity, and trailing junk.
function parseStrictJson(text: string): unknown {
  const bytes = new TextEncoder().encode(text).byteLength
  if (bytes > WATCH_MAX_BYTES) throw Error(`watch payload exceeds ${WATCH_MAX_BYTES} bytes`)
  let i = 0
  const skipWs = () => {
    while (i < text.length && (text[i] === ' ' || text[i] === '\t' || text[i] === '\n' || text[i] === '\r')) i++
  }
  const parseString = (): string => {
    if (text[i] !== '"') throw Error('expected string')
    const start = i
    i++
    while (i < text.length) {
      const ch = text[i++]
      if (ch === '\\') {
        if (i >= text.length) throw Error('unterminated escape')
        if (text[i] === 'u') {
          if (i + 5 > text.length || !/^[0-9a-fA-F]{4}$/.test(text.slice(i + 1, i + 5))) {
            throw Error('invalid unicode escape')
          }
          i += 5
        } else {
          i++
        }
      } else if (ch === '"') {
        return JSON.parse(text.slice(start, i)) as string
      }
    }
    throw Error('unterminated string')
  }
  const parseValue = (depth: number): unknown => {
    if (depth > MAX_DEPTH) throw Error('watch payload nested too deeply')
    skipWs()
    if (i >= text.length) throw Error('unexpected end of JSON')
    const ch = text[i]
    if (ch === '{') {
      i++
      skipWs()
      const obj: Record<string, unknown> = Object.create(null)
      const seen = new Set<string>()
      if (text[i] === '}') { i++; return obj }
      while (true) {
        skipWs()
        const key = parseString()
        if (DANGEROUS_KEYS.has(key)) throw Error(`dangerous key '${key}' refused`)
        if (seen.has(key)) throw Error(`duplicate key '${key}'`)
        seen.add(key)
        skipWs()
        if (text[i++] !== ':') throw Error('expected colon')
        obj[key] = parseValue(depth + 1)
        skipWs()
        if (text[i] === '}') { i++; return obj }
        if (text[i++] !== ',') throw Error('expected comma')
      }
    }
    if (ch === '[') {
      i++
      skipWs()
      const arr: unknown[] = []
      if (text[i] === ']') { i++; return arr }
      while (true) {
        arr.push(parseValue(depth + 1))
        skipWs()
        if (text[i] === ']') { i++; return arr }
        if (text[i++] !== ',') throw Error('expected comma')
      }
    }
    if (ch === '"') return parseString()
    if (text.startsWith('true', i)) { i += 4; return true }
    if (text.startsWith('false', i)) { i += 5; return false }
    if (text.startsWith('null', i)) { i += 4; return null }
    const match = /^-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?/.exec(text.slice(i))
    if (!match) throw Error('invalid JSON token')
    i += match[0].length
    const num = Number(match[0])
    if (!Number.isFinite(num)) throw Error('non-finite number refused')
    return num
  }
  const value = parseValue(0)
  skipWs()
  if (i !== text.length) throw Error('trailing content after JSON')
  return value
}

export function validateWatchPayload(raw: unknown): WatchPayload {
  let data: unknown
  if (raw instanceof Uint8Array) {
    if (raw.byteLength > WATCH_MAX_BYTES) throw Error(`watch payload exceeds ${WATCH_MAX_BYTES} bytes`)
    data = parseStrictJson(new TextDecoder('utf-8', {fatal: true}).decode(raw))
  } else if (typeof raw === 'string') {
    data = parseStrictJson(raw)
  } else {
    assertSafeRawObject(raw)
    const serialized = JSON.stringify(raw)
    if (serialized === undefined) throw Error('watch payload must be JSON object')
    // Re-parse the serialized snapshot so getters/Proxies cannot mutate values after scan (N2).
    data = parseStrictJson(serialized)
  }

  assertSafePrototypes(data)
  scanValue(data)
  if (data === null || typeof data !== 'object' || Array.isArray(data)) {
    throw Error('watch payload must be an object')
  }
  const obj = data as Record<string, unknown>
  for (const key of Object.getOwnPropertyNames(obj)) {
    if (!ALLOWED_KEYS.has(key)) throw Error(`unknown watch payload key '${key}'`)
  }

  const mode = hasOwn(obj, 'mode') ? obj.mode : undefined
  if (typeof mode !== 'string' || !(WATCH_ALLOWED_MODES as readonly string[]).includes(mode)) {
    throw Error(`invalid watch mode '${String(mode)}'`)
  }
  const lay = hasOwn(obj, 'layout') ? obj.layout : undefined
  if (typeof lay !== 'string' || !(WATCH_ALLOWED_LAYOUTS as readonly string[]).includes(lay)) {
    throw Error(`invalid watch layout '${String(lay)}'`)
  }
  const title = hasOwn(obj, 'title') ? obj.title : undefined
  if (typeof title !== 'string' || title.length < 1 || title.length > 24 || !title.isWellFormed() || CONTROL_OR_BIDI_RE.test(title)) {
    throw Error('watch title must be 1..24 safe printable chars')
  }
  if (FORBIDDEN_DISPLAY_TEXT_RE.test(normalizeText(title))) {
    throw Error('forbidden action or engagement text refused in watch title')
  }
  const subtitle = hasOwn(obj, 'subtitle') ? obj.subtitle : undefined
  if (subtitle !== undefined && (typeof subtitle !== 'string' || subtitle.length > 48 || !subtitle.isWellFormed() || CONTROL_OR_BIDI_RE.test(subtitle))) {
    throw Error('watch subtitle must be 0..48 safe printable chars')
  }
  if (subtitle !== undefined && FORBIDDEN_DISPLAY_TEXT_RE.test(normalizeText(subtitle))) {
    throw Error('forbidden action or engagement text refused in watch subtitle')
  }
  const glyph = hasOwn(obj, 'glyph') ? obj.glyph : undefined
  if (typeof glyph !== 'string' || !GLYPH_RE.test(glyph)) {
    throw Error('watch glyph must match /^[a-z0-9_-]{1,16}$/')
  }
  const activeCount = hasOwn(obj, 'activeCount') ? obj.activeCount : undefined
  if (typeof activeCount !== 'number' || !Number.isSafeInteger(activeCount) || activeCount < 0) {
    throw Error('activeCount must be a non-negative safe integer')
  }
  const blockerCount = hasOwn(obj, 'blockerCount') ? obj.blockerCount : undefined
  if (typeof blockerCount !== 'number' || !Number.isSafeInteger(blockerCount) || blockerCount < 0) {
    throw Error('blockerCount must be a non-negative safe integer')
  }
  const ageMs = hasOwn(obj, 'ageMs') ? obj.ageMs : undefined
  if (ageMs !== null && (typeof ageMs !== 'number' || !Number.isFinite(ageMs) || ageMs < 0)) {
    throw Error('ageMs must be null or a non-negative finite number')
  }
  const stale = hasOwn(obj, 'stale') ? obj.stale : undefined
  if (typeof stale !== 'boolean') throw Error('stale must be boolean')
  const monochrome = hasOwn(obj, 'monochrome') ? obj.monochrome : undefined
  if (typeof monochrome !== 'boolean') throw Error('monochrome must be boolean')
  const hardwareTested = hasOwn(obj, 'hardware_tested') ? obj.hardware_tested : undefined
  if (hardwareTested !== false) throw Error('hardware_tested must be false')
  const hardwareNote = hasOwn(obj, 'hardware_note') ? obj.hardware_note : undefined
  if (hardwareNote !== WATCH_HARDWARE_NOTE) throw Error('invalid hardware_note')

  const rawActions = hasOwn(obj, 'actions') ? obj.actions : undefined
  if (!Array.isArray(rawActions) || rawActions.length > 1) {
    throw Error('actions must be an array of at most 1 allowed action')
  }
  const actions: WatchAction[] = []
  for (const act of rawActions) {
    if (act === null || typeof act !== 'object' || Array.isArray(act)) {
      throw Error('action must be an object')
    }
    const keys = Object.getOwnPropertyNames(act as Record<string, unknown>)
    if (keys.length !== 2 || !hasOwn(act, 'id') || !hasOwn(act, 'label')) {
      throw Error('action must contain only id and label')
    }
    const rec = act as Record<string, unknown>
    if (rec.id !== WATCH_ONLY_ACTION.id || rec.label !== WATCH_ONLY_ACTION.label) {
      throw Error(`disallowed watch action '${String(rec.id)}'`)
    }
    actions.push({id: WATCH_ONLY_ACTION.id, label: WATCH_ONLY_ACTION.label})
  }

  if (mode === 'minimal_glyph' && (lay !== 'glyph_only' || monochrome !== true)) {
    throw Error('minimal_glyph requires glyph_only layout and monochrome=true')
  }

  const out: WatchPayload = {
    mode: mode as WatchMode,
    layout: lay as WatchLayout,
    title,
    ...(subtitle !== undefined ? {subtitle} : {}),
    glyph,
    activeCount,
    blockerCount,
    ageMs,
    stale,
    monochrome,
    actions,
    hardware_tested: false,
    hardware_note: WATCH_HARDWARE_NOTE,
  }
  return out
}

function summarizeCounts(snapshot: Snapshot): {activeCount: number; blockerCount: number} {
  let activeCount = 0
  let blockerCount = 0
  for (const task of snapshot.tasks) {
    if (task.state === 'blocked' || task.state === 'failed') blockerCount++
    else if (task.state === 'running' || task.state === 'queued' || task.state === 'paused') activeCount++
  }
  return {activeCount, blockerCount}
}

export function buildWatchView(
  snapshot: Snapshot & {ageMs: number | null},
  opts: {
    batteryPct: number | null
    layout?: 'timeline' | 'smart_stack'
    showsPrivate?: boolean
    maxStaleMs?: number
  },
): WatchPayload {
  const {batteryPct, layout: requestedLayout = 'timeline', maxStaleMs = WATCH_DEFAULT_STALE_MS} = opts
  if (batteryPct !== null && (typeof batteryPct !== 'number' || !Number.isFinite(batteryPct) || batteryPct < 0 || batteryPct > 100)) {
    throw Error('batteryPct must be null (mains) or finite number in [0, 100]')
  }
  if (typeof maxStaleMs !== 'number' || !Number.isFinite(maxStaleMs) || maxStaleMs < 0) {
    throw Error('maxStaleMs must be a non-negative finite number')
  }

  // Privacy filter runs strictly before layout: counts only, never task text, blocker reasons, or artifacts.
  const {activeCount, blockerCount} = summarizeCounts(snapshot)
  const ageMs = snapshot.ageMs !== null && Number.isFinite(snapshot.ageMs) && snapshot.ageMs >= 0 ? snapshot.ageMs : null
  const stale = ageMs === null || ageMs > maxStaleMs
  const subtitle = stale ? 'Stale snapshot' : `${activeCount} active · ${blockerCount} blocked`
  const lowBattery = batteryPct !== null && batteryPct < WATCH_LOW_BATTERY_PCT

  const payload: WatchPayload = lowBattery
    ? {
        mode: 'minimal_glyph',
        layout: 'glyph_only',
        title: 'HexGenie',
        subtitle,
        glyph: blockerCount > 0 ? 'alert' : 'pulse',
        activeCount,
        blockerCount,
        ageMs,
        stale,
        monochrome: true,
        actions: [],
        hardware_tested: false,
        hardware_note: WATCH_HARDWARE_NOTE,
      }
    : {
        mode: 'code_driven_ui',
        layout: requestedLayout,
        title: 'HexGenie',
        subtitle,
        glyph: blockerCount > 0 ? 'alert' : 'ok',
        activeCount,
        blockerCount,
        ageMs,
        stale,
        monochrome: false,
        actions: [{id: WATCH_ONLY_ACTION.id, label: WATCH_ONLY_ACTION.label}],
        hardware_tested: false,
        hardware_note: WATCH_HARDWARE_NOTE,
      }

  return validateWatchPayload(payload)
}

export function buildPhoneView(
  snapshot: Snapshot & {ageMs: number | null},
  opts: {
    cols?: number
    rows?: number
    showsPrivate?: boolean
    visualMode?: VisualMode
    maxStaleMs?: number
  } = {},
) {
  const cols = opts.cols ?? 36
  const rows = opts.rows ?? 20
  const showsPrivate = opts.showsPrivate === true
  const visualMode = opts.visualMode ?? 'compact'
  const maxStaleMs = opts.maxStaleMs ?? WATCH_DEFAULT_STALE_MS
  const grid = layout(cols, rows, false, 'phone')
  const {activeCount, blockerCount} = summarizeCounts(snapshot)
  const ageMs = snapshot.ageMs !== null && Number.isFinite(snapshot.ageMs) && snapshot.ageMs >= 0 ? snapshot.ageMs : null
  const stale = ageMs === null || ageMs > maxStaleMs

  const items = snapshot.tasks.map(t => ({
    id: showsPrivate ? t.task : 'redacted',
    role: t.role,
    state: t.state,
    reason: showsPrivate ? (t.blocker ?? t.checks?.failed) : ((t.blocker || t.checks?.failed) ? 'Restricted detail' : undefined),
    artifact: showsPrivate ? t.artifact : undefined,
    pose: resolvePoseState(visualMode, t.state).pose,
  }))

  return {
    kind: 'phone' as const,
    visualMode,
    reachability: 'bottom' as const,
    grid,
    activeCount,
    blockerCount,
    ageMs,
    stale,
    items,
    hardware_tested: false as const,
    hardware_note: 'Emulated phone viewport only — physical phone hardware NOT_RUN',
  }
}

export function resolvePoseState(
  visualMode: VisualMode,
  taskState: string,
): {motion: VisualMode; pose: 'idle' | 'work' | 'blocked' | 'done'; continuous3d: false} {
  if (taskState === 'blocked' || taskState === 'failed') {
    return {motion: visualMode, pose: 'blocked', continuous3d: false}
  }
  if (taskState === 'done') {
    return {motion: visualMode, pose: 'done', continuous3d: false}
  }
  if (taskState === 'running') {
    return {motion: visualMode, pose: 'work', continuous3d: false}
  }
  return {motion: visualMode, pose: 'idle', continuous3d: false}
}
