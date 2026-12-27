// Himself, seen from outside: only while the camera has stepped back (cast-camera.js). In his own eyes he has hands and nothing else.
import {loadGuidePack} from '../../../../scaffold/interface/genesis/spatial/pack.mjs'
import {prepareCitizenPack} from './city-citizens.js'
import {printPack} from './printed-body.js'

const TALL = .55                                                 // as the people in the streets
export function createPlayerBody({THREE, GLTFLoader, bytesOf, createRig, samplePose, scene, cloth, lean = false, id = 'prometheus'}) {
  let pack = null, rig = null, cape = null, move = 'thrust', t = 0, shown = false
  const ready = (async () => {
    if (!GLTFLoader || !bytesOf || typeof document === 'undefined') return
    pack = await loadGuidePack(THREE, GLTFLoader, bytesOf('god-' + id), {god: id, quality: 'lean'})
    const root = pack.root; root.scale.multiplyScalar(TALL); root.name = 'player-body'
    prepareCitizenPack(root, lean); printPack(THREE, root, {lean}); rig = createRig(root)
    root.visible = false; scene.add(root)
    cape = cloth?.addCape(root, {colour: '#5b34c8'})
  })().catch(() => { pack = null })                              // no body, no harm: the camera then stays in his eyes
  return {
    ready, get loaded() { return !!pack }, get shown() { return shown },
    act(name) { move = name; t = 0 },
    /** feet: where he stands. dt is slowed time: he moves as slowly as everything else. */
    show(on, feet, yaw, dt) {
      if (!pack) return
      shown = on; pack.root.visible = on; if (!on) return
      t += dt
      pack.root.position.set(feet.x, feet.y, feet.z); pack.root.rotation.y = yaw + Math.PI
      pack.pose(0, t, {breathing: t, breathe: 1, strides: 0, walk: 0}); rig.apply(samplePose(move, Math.min(.8, t / .9)), 1)
    },
    dispose() { cape?.dispose(); pack?.root.removeFromParent(); pack?.dispose(); pack = null },
  }
}
