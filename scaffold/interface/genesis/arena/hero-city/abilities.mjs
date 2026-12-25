// What the hero can do, as data: how long it rests, what it needs, what it costs the town's calm. The effects live with whoever casts.
export const ABILITIES = Object.freeze({
  blink: {name: 'Blink', rest: 2.2, heat: .02, reach: 15}, push: {name: 'Telekinetic push', rest: 3.5, heat: .04, reach: 17},
  dash: {name: 'Super dash', rest: 1.3, heat: .01, reach: 26}, portal: {name: 'Rift', rest: 9, heat: .05, reach: 34, lasts: 9},
  fly: {name: 'Flight', rest: .6, heat: 0, needs: 'flight'}, dodge: {name: 'Slip', rest: .55, heat: 0, safe: .34, counter: .8},
})
export function createAbilities(list = ABILITIES) {
  const left = Object.fromEntries(Object.keys(list).map(k => [k, 0]))
  return {
    /** tags: what is true of the hero now. The rest starts only when the cast is allowed. */
    cast(name, tags = []) {
      if (!Object.hasOwn(list, name)) return {ok: false, reason: 'unknown'}
      const a = list[name]
      if (tags.includes('stunned')) return {ok: false, reason: 'stunned'}
      if (a.needs && !tags.includes(a.needs)) return {ok: false, reason: 'locked'}
      if (left[name] > 0) return {ok: false, reason: 'resting', left: left[name]}
      left[name] = a.rest
      return {ok: true, ...a}
    },
    tick(dt) { if (dt > 0) for (const k in left) left[k] = Math.max(0, left[k] - dt) },
    /** 0 is ready, 1 has just been used. */
    get resting() { return Object.fromEntries(Object.entries(left).map(([k, v]) => [k, Math.round(v / list[k].rest * 100) / 100])) },
  }
}
