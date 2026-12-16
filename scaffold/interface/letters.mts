/** CPU reference only. No input text, renderer, timing, storage or task callbacks. */
import {profiles, roles} from './profiles.mts'

type Level = keyof typeof profiles
export type PublicLabel = {level: Level; key: string}
type Point = Readonly<{x: number; y: number}>
export type Layout = PublicLabel & {positions: readonly Point[]}
type Mark = Point & {index: number; glyph: string}
type Copy = Readonly<{slot: number; from: Mark|null; to: Mark|null; mode: 'move'|'fade-in'|'fade-out'}>

// Only existing public UI labels. No fallback to the supplied key or a live transcript.
const genieLabels = new Map([['name', profiles.genie.name], ['map','Map'], ['forge','Forge'],
  ['skills','Skills'], ['resources','Resources'], ['controls','Controls']])
export function publicWord({level, key}: PublicLabel): string | null {
  if (typeof key !== 'string') return null
  if (level === 'butler') return key === 'name' ? profiles.butler.name : null
  if (level === 'genie') return genieLabels.get(key) ?? null
  if (level === 'pantheon' && Object.hasOwn(roles,key)) return roles[key as keyof typeof roles][0]
  return null
}

function marks(word: string, positions: readonly Point[]): Mark[] {
  const result: Mark[] = []
  // Position i corresponds to the original, unrotated letter i. Ignore excess decoration.
  for (let i = 0; i < word.length; i++) {
    const p = positions[i]
    if (p && Number.isFinite(p.x) && Number.isFinite(p.y))
      result.push(Object.freeze({x:p.x, y:p.y, index:i, glyph:word[i]}))
  }
  return result.sort((a,b) => a.y-b.y || a.x-b.x || a.index-b.index)
}

const empty: readonly Copy[] = Object.freeze([])
export class LetterPool {
  #revision = -1
  #copies: readonly Copy[] = empty
  #limit: number
  #result: string|null = null
  #disposed = false

  // v1 is a reconstruction. Reduced motion always wins over opt-in.
  #enabled: boolean
  constructor(limit = 32, options: {lettersV1?: boolean}|null = {}) {
    this.#enabled = options?.lettersV1 === true
    if (!Number.isSafeInteger(limit) || limit < 0 || limit > 256) throw RangeError('Invalid glyph budget')
    this.#limit = limit
  }
  get copies() { return this.#copies }
  get result() { return this.#result }

  // Commit the public destination once, independently of decorative motion.
  start(revision: number, from: Layout, to: Layout, motion: boolean): boolean {
    if (this.#disposed || !Number.isSafeInteger(revision) || revision <= this.#revision) return false
    this.#copies = empty
    this.#revision = revision
    const target = publicWord(to)
    this.#result = target
    if (!this.#enabled || motion !== true || !target || !this.#limit) return true
    const source = publicWord(from)
    if (!source) return true
    const origins = marks(source, from.positions)
    const remaining = marks(target, to.positions)
    const copies: Copy[] = []
    const add = (a: Mark|null, b: Mark|null) => {
      if (copies.length < this.#limit) copies.push(Object.freeze({
        slot:copies.length, from:a, to:b, mode:a ? (b ? 'move' : 'fade-out') : 'fade-in'
      }))
    }
    // Preserve matched letters first so overflow preferentially drops fades.
    const unmatched: Mark[] = []
    for (const a of origins) {
      const i = remaining.findIndex(b => b.glyph === a.glyph)
      if (i < 0) unmatched.push(a)
      else add(a, remaining.splice(i,1)[0])
    }
    for (const a of unmatched) add(a,null)
    for (const b of remaining) add(null,b)
    this.#copies = Object.freeze(copies)
    return true
  }
  // Landing, cancellation, resize and turning motion off all release the active slots.
  release(revision: number) {
    if (revision === this.#revision) this.#copies = empty
  }
  dispose() {
    this.#copies = empty
    this.#disposed = true
  }
}
