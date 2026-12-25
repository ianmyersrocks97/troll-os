// The workers. Six states and no model behind them: what they do next follows from the job they hold.
//   IDLE > FETCH (to the crates) > WORK (at the site, as long as the job really runs) > DEPOSIT > REPORT > IDLE
//   BLOCKED: the job failed. It waits there until somebody retries or lets go.
export const STATES = Object.freeze(['IDLE', 'FETCH', 'WORK', 'DEPOSIT', 'REPORT', 'BLOCKED'])
export const REPORT_S = 5

/** job: {id, state: 'queued'|'running'|'done'|'failed'|'cancelled', progress, god, title, site:{x,z}, reason}. It belongs to the queue; a bot only reads it.
 *  go(place, dt) moves the body and says whether it has arrived. */
export function createTownie({id, onState = () => {}}) {
  const bot = {id, state: 'IDLE', job: null, t: 0, carrying: false}
  const to = state => { if (bot.state === state) return; const from = bot.state; bot.state = state; bot.t = 0; onState(bot, from) }
  const free = () => { bot.job = null; bot.carrying = false; to('IDLE') }
  return Object.assign(bot, {
    take(job) {
      if (bot.state !== 'IDLE' || !job) return false
      bot.job = job; to('FETCH')
      return true
    },
    /** The job was tried again (it may be a new one in the queue). */
    retry(job = bot.job) {
      if (bot.state !== 'BLOCKED' || !job || job.state === 'failed' || job.state === 'cancelled') return false
      bot.job = job; bot.carrying = false; to('FETCH')
      return true
    },
    letGo() { if (bot.state !== 'BLOCKED') return false; free(); return true },
    step(dt, {crates, go}) {
      bot.t += dt
      const job = bot.job
      if (bot.state === 'IDLE') return bot.state
      if (job.state === 'cancelled') { free(); return bot.state }
      if (job.state === 'failed' && bot.state !== 'BLOCKED') { bot.carrying = false; to('BLOCKED'); return bot.state }
      switch (bot.state) {
        case 'FETCH': if (go(crates, dt)) { bot.carrying = true; to('WORK') } break
        case 'WORK': if (go(job.site, dt) && job.state === 'done') to('DEPOSIT'); break
        case 'DEPOSIT': if (go(crates, dt)) { bot.carrying = false; to('REPORT') } break
        case 'REPORT': if (bot.t >= REPORT_S) free(); break
        // Somebody retried it elsewhere, in the console or in HIVE.
        case 'BLOCKED': if (job.state !== 'failed') bot.retry(); break
      }
      return bot.state
    },
  })
}

/** Oldest first (a draft in HIVE is no work yet), one bot each, never more at work than there are slots. A job that ended before anybody came is still fetched and told;
 *  one that waits for him with a failure holds no slot. */
export function assign(bots, jobs, slots) {
  const held = new Set(bots.map(b => b.job?.id).filter(Boolean))
  let busy = bots.filter(b => b.job && b.state !== 'BLOCKED').length
  for (const job of jobs) {
    if (busy >= slots) return
    if (held.has(job.id) || job.told || job.draft || job.state === 'cancelled') continue
    const bot = bots.find(b => b.state === 'IDLE')
    if (!bot) return
    bot.take(job); busy++
  }
}
