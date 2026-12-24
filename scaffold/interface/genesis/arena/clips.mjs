// Fights fixed in advance. A clip is a seed and a list of beats, so the same clip always plays the same way and takes a few kilobytes.
// Also: which real HIVE event becomes which fight.
import {PANTHEON_ROSTER, GODS} from './roster.mjs'

export const TITANS = Object.freeze({
  troll: {name: 'Disk Troll', scale: 14.2}, minotaur: {name: 'Loop Minotaur', scale: 13.3}, kraken: {name: 'Socket Kraken', scale: 13.3},
  leviathan: {name: 'Video Leviathan', scale: 19}, queen: {name: 'Queue Queen', scale: 11.4}, shoggoth: {name: 'Memory Shoggoth', scale: 15.2},
  camazotz: {name: 'Latency Bat', scale: 13.3}, werewolf: {name: 'Crash Wolf', scale: 12.3}, brute: {name: 'Build Brute', scale: 15.2},
  cerberus: {name: 'Fork Hound', scale: 11.4}, demon: {name: 'Heat Demon', scale: 15.2}, mech: {name: 'Deadlock Mech', scale: 17.1},
})
export const SEVERITIES = Object.freeze(['info', 'warning', 'critical', 'memory'])
export const OUTCOMES = Object.freeze(['victory', 'containment'])
export const REPLAY = 'hexgenie.replay/1'

export function rng(seed) {
  let a = seed >>> 0
  return () => {
    a = a + 0x6d2b79f5 | 0
    let t = Math.imul(a ^ a >>> 15, 1 | a)
    t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t
    return ((t ^ t >>> 14) >>> 0) / 4294967296
  }
}
const pick = (r, list) => list[Math.floor(r() * list.length)]

// A bout is exchanges of [attack, answer]; every attack has an answer that makes sense against it.
export const EXCHANGES = Object.freeze([['jab', 'parry'], ['cross', 'slip'], ['hook', 'duck'], ['kick', 'block'], ['lunge', 'parry'], ['elbow', 'block'], ['sweep', 'hop'], ['uppercut', 'slip']])

/** Every beat: {t seconds, who: 'god'|'foe', do, ...}. Times ascend; the last beat is 'end'. */
export function bakeClip({god, foe = 'titan', titan = 'brute', outcome = 'victory', seed = 1, severity = 'warning'}) {
  if (!Object.hasOwn(PANTHEON_ROSTER, god)) throw Error('Unknown god: ' + god)
  if (foe === 'titan' && !Object.hasOwn(TITANS, titan)) throw Error('Unknown titan: ' + titan)
  if (!['titan', 'hypermodern'].includes(foe) || !OUTCOMES.includes(outcome) || !SEVERITIES.includes(severity)) throw Error('Unknown fight')
  const r = rng(seed), beats = [], spells = PANTHEON_ROSTER[god].abilities.map(a => a.id).filter(id => id !== 'genie.tool_morph')
  const side = () => r() < .5 ? -1 : 1
  const add = (t, who, what, extra = {}) => beats.push({t: Math.round(t * 1000) / 1000, who, do: what, ...extra})
  let t
  if (foe === 'titan') {
    add(0, 'foe', 'rise'); add(.5, 'god', 'ready')
    t = 2.2
    for (let i = 0; i < 3; i++) {
      add(t, 'god', 'cast', {spell: pick(r, spells)})
      add(t + .85, 'foe', 'stagger')
      t += 2.3 + r() * .5
      add(t, 'foe', 'slam', {side: side()})
      add(t + .55, 'god', 'dodge', {side: side()})
      t += 1.9 + r() * .4
    }
    add(t, 'god', 'cast', {spell: spells[0], finisher: true})
    add(t + 1, 'foe', outcome === 'victory' ? 'fall' : 'bound')
    t += 4
  } else {
    add(0, 'foe', 'arrive'); add(.4, 'god', 'guard')
    t = 1.6
    let lead = r() < .5 ? 'god' : 'foe'
    for (let i = 0; i < 7; i++) {
      const [hit, answer] = pick(r, EXCHANGES), other = lead === 'god' ? 'foe' : 'god'
      add(t, lead, hit); add(t + .12, other, answer)
      t += .72 + r() * .16
      if (r() < .62) lead = other
    }
    add(t, 'god', 'uppercut'); add(t + .16, 'foe', 'reel')
    t += .8
    add(t, 'god', 'throw'); add(t + .3, 'foe', outcome === 'victory' ? 'thrown' : 'bound')
    t += 2.8
  }
  add(t, 'god', 'end')
  return {format: REPLAY, god, foe, titan: foe === 'titan' ? titan : null, outcome, severity, seed: seed >>> 0, seconds: beats.at(-1).t, beats}
}
/** A file from outside is data: rebuild the clip from its few facts and refuse it when anything differs. */
export function readClip(text) {
  if (typeof text !== 'string' || text.length > 40_000) throw Error('Not a replay file')
  const raw = JSON.parse(text)
  if (raw?.format !== REPLAY || !Number.isInteger(raw.seed)) throw Error('Not a replay file')
  const clip = bakeClip({god: raw.god, foe: raw.foe, titan: raw.titan ?? undefined, outcome: raw.outcome, seed: raw.seed, severity: raw.severity})
  if (JSON.stringify(clip) !== JSON.stringify(raw)) throw Error('This replay was changed')
  return clip
}

// First match wins, so the narrow words stand above the broad ones.
const DOMAINS = [
  [/zero.?day|exploit|inject|adversar|quarantine|malware|security/, 'cerberus', 'hypermodern'],
  [/\brace\b|deadlock|concurren|refactor|merge|branch/, 'sun_wukong', 'hypermodern'],
  [/\bauth|token|permission|api.?drift|consent/, 'hera', 'hypermodern'],
  [/vram|\bgpu\b|memory.?(leak|pressure)|\boom\b/, 'atlas', 'shoggoth', 'memory'],
  [/video|\bclips?\b|film|render|\bnle\b/, 'loki', 'leviathan'],
  [/audio|voice|music|sound|speech/, 'apollo', 'camazotz'],
  [/\bbuild|compile|container|package/, 'hephaestus', 'brute'],
  [/\btests?\b|verif|\beval|check/, 'anubis', 'demon'],
  [/network|socket|latency|packet|route|http/, 'hermes', 'camazotz'],
  [/disk|storage|queue|stream|batch/, 'poseidon', 'queen'],
  [/file|archive|backup|memor|recall/, 'odin', 'troll'],
  [/mesh|\b3d\b|furniture|house/, 'golem', 'mech'],
  [/world|terrain|game/, 'pele', 'demon'],
  [/invoice|budget|ledger|finance/, 'ganesh', 'minotaur'],
  [/write|document|draft|notes|scan/, 'brigid', 'troll'],
  [/research|search|source/, 'thoth', 'minotaur'],
  [/mail|message|calendar|friend/, 'iris', 'camazotz'],
  [/learn|train|adapter|evolv/, 'prometheus', 'demon'],
  [/math|solve|science/, 'merlin', 'minotaur'],
  [/\bboot|kernel|crash/, 'gaia', 'werewolf'],
  [/automat|routine|macro|workflow/, 'athena', 'queen'],
]
/** A real job or alert in words -> who fights what. heavy: the words say it needs the graphics card. */
export function castIssue({text = '', kind = '', failed = false} = {}) {
  const words = (kind + ' ' + text).toLowerCase().slice(0, 400)
  const [, god, foe, severity] = DOMAINS.find(([re]) => re.test(words)) ?? [null, 'zeus', 'cerberus']
  const modern = foe === 'hypermodern'
  return {god, foe: modern ? foe : 'titan', titan: modern ? null : foe, severity: failed ? 'critical' : severity ?? 'warning',
    heavy: /video|render|\bgpu\b|vram|generat|\btrain|diffus/.test(words)}
}
/** What to rehearse next while the computer is idle: one of the least recorded gods. */
export function nextRehearsal(have, seed) {
  const r = rng(seed), gods = GODS.filter(id => id !== 'genie'), count = id => have.filter(c => c.god === id).length
  const least = Math.min(...gods.map(count)), god = pick(r, gods.filter(id => count(id) === least))
  const foe = PANTHEON_ROSTER[god].combatStyle === 'HYPERMODERN_HAND_TO_HAND' ? 'hypermodern' : 'titan'
  return bakeClip({god, foe, titan: pick(r, Object.keys(TITANS)), outcome: r() < .85 ? 'victory' : 'containment', seed: Math.floor(r() * 2 ** 31), severity: pick(r, SEVERITIES)})
}
