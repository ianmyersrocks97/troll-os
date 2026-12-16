// Read-only projection of one ordered HIVE attempt. No raw payloads or actions.
const words = new Map([
  ['queued','Waiting'], ['running','In progress'], ['paused','Paused'],
  ['blocked','! Blocked'], ['failed','! Failed'], ['done','Complete'], ['cancelled','X Cancelled']
])
const markers = new Map([
  ['verify','Review result'], ['render','Preview'], ['handoff','Transfer'], ['stop','Stop']
])
const count = n => Number.isSafeInteger(n) && n >= 0
export function guideStream() {
  let identity, seq = -1, terminal = false
  return event => {
    const {source,run,task,attempt,state,kind,truth,progress} = event
    if (terminal || !count(event.seq) || event.seq <= seq || !count(attempt)
        || ![source,run,task].every(v => typeof v === 'string' && v.length > 0 && v.length <= 128)
        || !words.has(state) || !['live','simulated','verified'].includes(truth)) return null
    const key = JSON.stringify([source,run,task,attempt])
    if (identity && key !== identity) return null
    let status = 'Progress unavailable'
    if (progress) {
      const {done,total} = progress
      if (!count(done) || !count(total) || !total || done > total) return null
      const bars = Math.floor(12*done/total)
      status = '['+'#'.repeat(bars)+'.'.repeat(12-bars)+'] '+Math.floor(done/total*100)+'%'
    }
    identity = key
    seq = event.seq
    terminal = ['cancelled','failed','done'].includes(state)
    const marker = terminal ? 'No active marker' : '>> ' + (markers.get(kind) ?? 'Current step')
    return Object.freeze(['GUIDE / '+truth.toUpperCase(), words.get(state), marker, status, 'Read only / effects off'])
  }
}

export function guideCard(grid, box, lines) {
  const border = '+' + '-'.repeat(box.w-2) + '+'
  grid.clear(box)
  grid.text(box.x,box.y,border,{fg:6,bg:1})
  lines.forEach((line,i) => {
    grid.text(box.x,box.y+1+i,'| '+line.padEnd(box.w-4)+' |',{fg:i === 2 ? 7 : 8,bg:1})
  })
  grid.text(box.x,box.y+box.h-1,border,{fg:6,bg:1})
}
