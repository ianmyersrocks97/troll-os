// AsciiFaceController: which keyboard face he pulls, when he blinks, how his mouth goes while he talks.
export const FACES = Object.freeze({
  happy: ':)', grin: ':D', cheeky: ':-P', wink: ';)', cool: 'B-)', love: ':3', yay: '^o^', proud: '^_^',
  dizzy: 'o_O', effort: '>_<', shock: 'O_O', cry: 'T_T', unsure: ':/', deadpan: '(-_-)', side: '¬_¬', sleep: '-_-', angry: '>:(',
})
/** The faces he goes through while he looks straight at you. */
export const STARE = Object.freeze(['shock', 'deadpan', 'side', 'shock', 'wink'])
const shut = f => f.startsWith(':') ? ';' + f.slice(1) : f.replace(/^(\()?[^_](_|o)[^_](\))?$/, '$1-$2-$3')
const open = f => f.includes('_') ? f.replace('_', 'o') : f.startsWith('>:') ? '>:O' : /^[:;B]/.test(f) ? (f === ':D' ? ':)' : ':O') : f

export function createAsciiFaceController({rng = Math.random} = {}) {
  let rest = 'happy', now = null, left = 0, t = 0, blink = 3, talking = false, stare = -1
  return {
    /** What he looks like when nothing is going on. */
    rest(mood) { if (mood in FACES) rest = mood },
    flash(mood, secs = 1.6) { if (!(mood in FACES)) return; now = mood; left = secs },
    talk(on) { talking = on },
    stare(on) { stare = on ? 0 : -1 },
    get mood() { return left > 0 ? now : stare >= 0 ? STARE[Math.floor(stare / 1.8) % STARE.length] : rest },
    get expression() { return {mood: this.mood, blinking: blink < 0 && stare < 0, mouthOpen: talking && Math.floor(t * 9) % 2 !== 0} },
    /** True while a flash or a stare speaks louder than the face his pose came with. */
    get loud() { return left > 0 || stare >= 0 },
    update(dt) {
      t += dt; left = Math.max(0, left - dt); if (stare >= 0) stare += dt
      if ((blink -= dt) < -.13) blink = 2.4 + rng() * 3
    },
    get text() { const f = FACES[this.mood]; return talking && Math.floor(t * 9) % 2 ? open(f) : blink < 0 && stare < 0 ? shut(f) : f },
  }
}
