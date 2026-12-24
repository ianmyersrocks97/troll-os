// Which kind of scene is on: Ian's SceneDirector.ts. It decides and says so; others draw.
// Each scene takes a ticket. A timer or an animation that ends after another scene began holds an old ticket and changes nothing
// (in the draft, an off-duty scene could end a battle that had started meanwhile).
import {PANTHEON_ROSTER} from './roster.mjs'

const godOf = id => {
  if (!Object.hasOwn(PANTHEON_ROSTER, id)) throw Error('Unknown god: ' + id)
  return PANTHEON_ROSTER[id]
}

export function createDirector({onMode, onStill, onSuspend, onDefeat, onPresent, onLesson, onLaunch, onEntry, onTouchdown,
  setTimer = (f, ms) => setTimeout(f, ms), clearTimer = id => clearTimeout(id)}) {
  let mode = 'SANDBOX_LIVE_3D', zone = 'TOWNIE_MEADOW', job = null, timer = null, ticket = 0, suspended = false
  function enter(next, detail = {}, yieldGpu = false) {
    clearTimer(timer); timer = null
    mode = next
    const mine = ++ticket
    if (yieldGpu !== suspended) { suspended = yieldGpu; onSuspend(yieldGpu) }
    onMode(next, {zone, ...detail})
    return mine
  }
  const rest = () => enter('SANDBOX_LIVE_3D')
  return {
    get mode() { return mode }, get zone() { return zone }, get job() { return job }, get suspended() { return suspended },
    setZone(next) { zone = next; onMode(mode, {zone, moved: true}) },
    gearUp(god, jobId) { godOf(god); return enter('PRE_BATTLE_GEARING_UP', {god, jobId}) },
    /** stills: [{url, caption, ms}]. heavy: the job needs the graphics card, so the 3D gives it up. */
    battle(next) {
      godOf(next.god)
      job = next
      const mine = enter(next.heavy ? 'FREEZE_FRAME_COMBAT' : 'LIVE_COMBAT', {job: next}, !!next.heavy)
      if (next.heavy && next.stills?.length) {
        let i = 0
        const show = () => {
          if (mine !== ticket) return
          const still = next.stills[i++ % next.stills.length]
          onStill(still, next)
          if (next.stills.length > 1) timer = setTimer(show, still.ms)
        }
        show()
      }
      return mine
    },
    async finish(artifact) {
      if (!job) return false
      const done = {...job, artifact: artifact ?? job.artifact}
      job = null
      const mine = enter('VICTORY_AND_PRESENTATION', {job: done})
      await onDefeat(done)
      if (mine !== ticket) return false
      await onPresent(done)
      if (mine !== ticket) return false
      rest()
      return true
    },
    /** The job failed or was stopped: the monster stays standing and nothing is presented. */
    abandon(reason) {
      if (!job) return false
      const lost = job
      job = null
      enter('SANDBOX_LIVE_3D', {lost, reason})
      return true
    },
    offDuty(gods, ms = 14_000) {
      gods.forEach(godOf)
      const mine = enter('TRANSITION_OFF_DUTY', {gods, ms})
      timer = setTimer(() => { if (mine === ticket) rest() }, ms)
      return mine
    },
    teach(id) {
      const god = godOf(id), mine = enter('MENTOR_TEACH_ARRIVAL', {god: id, lesson: god.mentorLesson})
      onLesson(god)
      return mine
    },
    async jump(trip) {
      const mine = enter('HYPERSPACE_TRANSIT', {phase: 'LAUNCH', trip})
      await onLaunch(trip)
      if (mine !== ticket) return false
      onMode('HYPERSPACE_TRANSIT', {zone, phase: 'ATMOSPHERIC_DECELERATION', trip})
      await onEntry(trip)
      if (mine !== ticket) return false
      onTouchdown(trip)
      rest()
      return true
    },
    rest,
  }
}
