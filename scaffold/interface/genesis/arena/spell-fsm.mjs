// Prime, channel, release. Ian's SpellFSM.ts, opened up from four fixed spells to any loadout.
// Added to his draft: CANCEL is really sent (a lost hand, a change of god, Stop), a spell cannot be held for ever,
// and a chant counts for 1.5 s on either side of the prime instead of only before it.
import {primes, releases} from './gesture.mjs'

export const HOLD_MS = 120, CHANT_MS = 1500, REST_MS = 260, LONGEST_MS = 12_000
const SLACK_MS = 60                             // a pose may flicker this long without starting over
const boostOf = spell => spell.boost ?? 1.6

export function createSpellFSM(emit) {
  let loadout = [], live = null, candidate = null, since = 0, held = 0, start = null, aim = {x: .5, y: .5, z: 0}, began = 0, quietUntil = -Infinity
  let chant = null
  function power(ms) {
    if (!live.sung && chant && Math.abs(ms - chant.ms) <= CHANT_MS && live.spell.chantKeywords.includes(chant.word)) live.sung = true
    return live.sung ? boostOf(live.spell) : 1
  }
  const send = (type, ms, extra) => emit({type, spell: live.spell.id, aim: {...aim}, start: {...start}, power: power(ms), held: ms - began,
    timeScale: live.spell.slow && (type === 'PRIME' || type === 'CHANNEL') ? .15 : 1, ...extra})
  function finish(type, ms, extra) {
    if (!live) return false
    send(type, ms, extra)
    live = candidate = null
    quietUntil = ms + REST_MS
    return true
  }
  function begin(spell, ms, at) {
    finish('CANCEL', ms)
    aim = {...at}; start = {...at}; began = ms
    live = {spell, sung: false}
    send('PRIME', ms)
  }
  return {
    get active() { return live?.spell.id ?? null },
    setLoadout(next, ms = 0) { if (next !== loadout) { finish('CANCEL', ms); candidate = null; loadout = next } },
    cancel: ms => finish('CANCEL', ms),
    chant(word, ms) {
      chant = {word: String(word).trim().toLowerCase(), ms}
      // Saying "release" opens a domain without the hand.
      if (live && chant.word === 'release' && live.spell.chantKeywords.includes('release')) finish('RELEASE', ms)
    },
    /** The same three phases from a mouse or the keyboard, so nobody needs a camera. */
    press(id, ms, at) {
      const spell = loadout.find(s => s.id === id)
      if (spell) begin(spell, ms, at)
      return !!spell
    },
    steer(at, ms) { if (live) { aim = {...at}; send('CHANNEL', ms) } },
    letGo(ms, at) { if (live && at) aim = {...at}; return finish('RELEASE', ms) },
    update(frame) {
      const ms = frame.ms
      if (live) {
        if (frame.lost) return void finish('CANCEL', ms)
        if (!frame.hands) return                                  // one missed frame is not a release
        aim = {...frame.aim}
        const {releaseGesture, primeGesture} = live.spell
        if (ms - began > LONGEST_MS) finish('CANCEL', ms)
        else if (ms - began >= HOLD_MS && releases(releaseGesture, frame, primeGesture)) finish('RELEASE', ms, {velocity: {...frame.velocity}})
        else send('CHANNEL', ms)
        return
      }
      if (ms < quietUntil) return
      const next = loadout.find(s => primes(s.primeGesture, frame)) ?? null
      if (!next) { if (candidate && ms - held > SLACK_MS) candidate = null; return }
      held = ms
      if (next !== candidate) { candidate = next; since = ms } else if (ms - since >= HOLD_MS) begin(next, ms, frame.aim)
    },
  }
}
