// BlobStateMachine: what the Genie is doing. No page, no picture; the tests drive it by hand.
export const STATES = Object.freeze(['COMPANION_IDLE', 'COMPANION_REACTIVE', 'FOURTH_WALL_STARE', 'MORPHING', 'MENU_ACTIVE'])

/** onChange(next, before): every step. rng: for the moments he chooses himself. */
export function createBlobStateMachine({morph = .5, react = 1.7, stareAfter = 14, stare = 9, onChange = () => {}, rng = Math.random} = {}) {
  let state = 'COMPANION_IDLE', left = 0, menu = null, quiet = 0, next = stareAfter
  const to = (s, secs = 0) => { const was = state; state = s; left = secs; if (was !== s) onChange(s, was) }
  const free = () => state !== 'MORPHING' && state !== 'MENU_ACTIVE'
  return {
    get state() { return state }, get menu() { return menu }, get quiet() { return quiet },
    /** 0 at the start of a morph, 1 at its end. */
    get k() { return state === 'MORPHING' ? 1 - left / morph : 1 },
    /** He becomes this menu, also straight from another one. */
    open(name) { if (menu === name) return false; menu = name; quiet = 0; to('MORPHING', morph); return true },
    close() { if (menu === null) return false; menu = null; quiet = 0; next = stareAfter; to('MORPHING', morph); return true },
    /** Something happened in the world. As a menu he only pulls a face, so this says false. */
    react(secs = react) { if (!free()) return false; to('COMPANION_REACTIVE', secs); return true },
    /** The player moved or touched something: he stops staring. */
    activity() { quiet = 0; next = stareAfter; if (state === 'FOURTH_WALL_STARE') to('COMPANION_IDLE') },
    update(dt) {
      quiet += dt
      if (state === 'MORPHING') { if ((left -= dt) <= 0) to(menu === null ? 'COMPANION_IDLE' : 'MENU_ACTIVE') }
      else if (state === 'COMPANION_REACTIVE' || state === 'FOURTH_WALL_STARE') { if ((left -= dt) <= 0) to('COMPANION_IDLE') }
      else if (state === 'COMPANION_IDLE' && quiet >= next) { next = quiet + stare + 14 + rng() * 16; to('FOURTH_WALL_STARE', stare) }
    },
  }
}
