// The 24 agents as bodies: loaded one after another, posed only when somebody can see it.
import {THREE} from './stage.js'
import {GLTFLoader} from 'spatial-loader'
import {loadGuidePack} from '../../../scaffold/interface/genesis/spatial/pack.mjs'
import {createRig, samplePose, keyLight, MOVES} from '../../../scaffold/interface/genesis/arena/brawler.mjs'
import {tagAsciiMaterial} from '../../../scaffold/interface/genesis/arena/realm-ascii-shader.mjs'
import {printPack} from './sandbox/printed-body.js'
import {PANTHEON_ROSTER, GODS} from '../../../scaffold/interface/genesis/arena/roster.mjs'
export {GODS, PANTHEON_ROSTER}

export const bytesOf = id => { const t = document.getElementById(id); if (!t) throw Error('This build has no ' + id); return Uint8Array.from(atob(t.innerHTML), c => c.charCodeAt(0)).buffer }
export const colourOf = god => `hsl(${Math.round(GODS.indexOf(god) * 137.5 % 360)}, 62%, 62%)`
export const nameOf = god => PANTHEON_ROSTER[god].name
export async function loadGod(id, lean) {
  const pack = await loadGuidePack(THREE, GLTFLoader, bytesOf('god-' + id), {god: id, quality: 'lean'}), rig = createRig(pack.root)
  pack.root.traverse(o => {
    if (o.isMesh) {
      o.castShadow = !lean; o.frustumCulled = false
      ;[o.material].flat().forEach(m => {
        if (m?.isMeshStandardMaterial) {
          m.metalness = Math.min(m.metalness ?? 0, m.metalnessMap ? 0.35 : 0.16)
          m.roughness = Math.min(m.roughness ?? 0.72, 0.72)
          m.envMapIntensity = Math.max(m.envMapIntensity || 0, 1.0)
        }
        keyLight(m, .65)
        tagAsciiMaterial(m, 'character')
      })
    }
  })
  printPack(THREE, pack.root, {lean})
  pack.root.scale.multiplyScalar(.56)
  let t = Math.random() * 9, busy = 0, mood = 0
  return {id, root: pack.root, dispose: pack.dispose,
    /** stance: a move held in a loop, or null to stand. work 0..1 swings the tool. */
    pose(dt, stance, work = 0) {
      t += dt; busy += (work - busy) * Math.min(1, dt * 5); mood += dt
      pack.pose(0, mood, {breathing: t, breathe: 1, act: busy > .02 ? {name: 'WORK', time: t, weight: busy} : undefined})
      if (stance) rig.apply(samplePose(stance, t / MOVES[stance][0] % 1), 1 - busy * .75)
    }}
}
