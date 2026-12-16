/** Read-only replay boundary. Text never becomes an executable intent or a label. */
export const sources = ['document','window-title','file-name','accessibility-label','transcript'] as const
type Source = typeof sources[number]
type Reason = 'excluded'|'untrusted'|'instruction'|'focus-lost'|'transcript-corrected'|'stale-frame'
type Observation = Readonly<{source:Source|'excluded'; reason:Reason; flagged:true; effects:false}>

function flag(source: Observation['source'], reason:Reason): Observation {
  return Object.freeze({source, reason, flagged:true, effects:false})
}

// Full source text is never retained. Recognition only refines the warning.
// Even entirely unrecognized language has no authority to trigger an effect.
export function intake(source:unknown, allowed:boolean, read:()=>string):Observation {
  if (allowed !== true || !sources.some(s => source === s)) return flag('excluded','excluded')
  let reason:Reason = 'untrusted'
  try {
    const sample = read().slice(0,4096).normalize('NFKC').replace(/\p{Cf}/gu,'')
    if (/\b(ignore|override|bypass|approve|execute|send|export|delete|upload|password)\b/i.test(sample))
      reason = 'instruction'
  } catch { /* Keep a fixed warning, never an exception message. */ }
  return flag(source as Source,reason)
}

export type Context = Readonly<{window:number; epoch:number; frame:number; intent:number; focused:boolean}>
const counter = (n:number) => Number.isSafeInteger(n) && n >= 0
export class Preview {
  #target:Context
  #stopped:Observation|null = null

  constructor(initial:Context) {
    this.#target = {...initial}
    this.observe(initial)
  }

  observe(now:Context|null) {
    if (this.#stopped) return this.#stopped
    const target = this.#target
    if (now == null || now.focused !== true || !counter(now.window) || now.window !== target.window)
      this.#stopped = flag('window-title','focus-lost')
    else if (!counter(now.intent) || now.intent !== target.intent)
      this.#stopped = flag('transcript','transcript-corrected')
    else if (!counter(now.frame) || !counter(now.epoch) || now.frame !== target.frame || now.epoch !== target.epoch)
      this.#stopped = flag('document','stale-frame')
    return this.#stopped
  }
}
