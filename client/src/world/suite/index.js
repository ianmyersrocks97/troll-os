import {createEffects, modeChanges} from './effects.js'
import {createMotion} from './motion.js'
import {createWizard} from './wizard/index.js'

export const modules = ['build','spells','impact','flash','clouds','paper','ascii']

/** Caller owns the original render loop and camera. No global listeners, workers
 *  or GPU passes are needed just to construct a suite. See controls.js for optional UI. */
export function createSuite({THREE:T,scene,camera,renderer,lean=false,depthRange,sun,glyphs,
  reduced=false,move=null,onChange=()=>{},onStrike=()=>{}}) {
  const flags = Object.fromEntries(modules.map(k=>[k,false]))
  const effects = createEffects(T,renderer,{lean,depthRange,sun,glyphs})
  if (reduced) effects.setFrameHints({reduced: true})
  const world = new T.Vector3(), from = new T.Vector3(), to = new T.Vector3()
  let wizard, motion, disposed = false, pause = 0, origin = null
  let frames = 3
  function reportImpact(point,kind='heavy') {
    if (disposed || !flags.impact || !['heavy','parry','spell','placement'].includes(kind)) return false
    if(point) {
      camera.updateMatrixWorld()
      world.copy(point).project(camera)
      if(!Number.isFinite(world.z) || world.z>1 || world.z< -1) world.set(0,0,0)
    } else world.set(0,0,0)
    if (!effects.trigger({x:.5+.5*world.x,y:.5+.5*world.y})) return false
    pause = frames/60
    return true
  }
  const getWizard = () => wizard ??= createWizard({
    THREE:T, scene,camera,quality:lean?'low':'high',onChange,
    onImpact(point){ reportImpact(point,'spell'); onStrike(point) }
  })
  function configure(changes) {
    if(disposed) return false
    changes=modeChanges(changes,effects.status.mode)
    for(const key of modules) if(typeof changes[key]==='boolean') flags[key]=changes[key]
    if(changes.impact===false) pause=0
    if(Number.isFinite(changes.frames)) frames = Math.round(Math.min(4,Math.max(2,changes.frames)))
    effects.configure(changes)
    if('build' in changes || 'spells' in changes) {
      if(flags.build || flags.spells) getWizard()
      wizard?.setEnabled(flags)
    }
    if(changes.flash===false) { motion?.dispose(); motion=null }
    return true
  }
  function afterStep(previous, destination) {
    if(!flags.flash || disposed) return false
    motion ??= createMotion(T,scene,camera,{lean,reduced})
    if(!motion.trigger(previous,destination)) return false
    origin = {from:[previous.x,previous.y,previous.z],to:[destination.x,destination.y,destination.z]}
    return true
  }
  function flashStep(destination, previous) {
    if (!flags.flash || disposed || !destination || ![destination.x,destination.y,destination.z].every(Number.isFinite)) return false
    camera.getWorldPosition(from)
    from.y -= 1.6
    if(previous) from.copy(previous)
    to.copy(destination)
    if(from.distanceToSquared(to)<.0025) return false
    if(move) {
      if(move(to,from)===false) return false
    } else {
      world.copy(to)
      world.y += 1.6
      if(camera.parent) camera.parent.worldToLocal(world)
      camera.position.copy(world)
    }
    camera.updateMatrixWorld()
    afterStep(from,to)
    onChange('Flash-step')
    return true
  }
  function update(seconds) {
    if(disposed) return
    const dt = Number.isFinite(seconds) ? Math.min(.1,Math.max(0,seconds)) : 0
    const held = pause>0 || effects.frozen
    pause = Math.max(0,pause-dt)
    effects.tick(dt)
    if(!held) {
      motion?.update(dt)
      if(flags.build || flags.spells) wizard?.update(dt)
    }
  }
  function withCamera(draw) { return motion ? motion.withCamera(draw) : draw() }
  function render(target=null) {
    return withCamera(()=>{
      if(!effects.render(scene,camera,target)) {
        const previous = renderer.getRenderTarget()
        try {
          if(previous!==target) renderer.setRenderTarget(target)
          renderer.render(scene,camera)
        } finally { if(previous!==target) renderer.setRenderTarget(previous) }
      }
    })
  }
  return {
    configure,update,render,withCamera,flashStep,afterStep,impact:reportImpact,effects,
    setFrameHints(hints) { effects.setFrameHints(hints) },
    get frozen() { return pause>0 || effects.frozen },
    get enabled() { return {...flags} },
    get wizard() { return wizard },
    get state() {
      return {...flags,...effects.status,lean,disposed,origin,flashAge:motion?.age??null,
        wizard:wizard?.getState()??null}
    },
    landmarks(points,ms) { return wizard?.landmarks(points,ms)??false },
    disable() { configure({...Object.fromEntries(modules.map(k=>[k,false])),mode:'standard',dofStrength:0}) },
    dispose() {
      if(disposed) return
      this.disable()
      disposed = true
      wizard?.dispose()
      motion?.dispose()
      effects.dispose()
    }
  }
}
