import { DataTexture } from 'three'
import { palette } from 'city/tokens/index.ts'

const colors = Object.values(palette).map(hex => hex.slice(1).match(/../g).map(n => parseInt(n,16)))
const texture = (w,h) => new DataTexture(new Uint8Array(w*h*4),w,h)

// Each renderer owns its textures. The grid has one consumer of dirty rectangles.
export function interfaceLayer() {
  const tUI = {value:null}, tPaper = {value:null}
  let source, active, full = true
  function dispose() {
    for (const uniform of [tUI,tPaper]) {
      uniform.value?.dispose()
      uniform.value = null
    }
    active = null
  }
  function sync(cols,rows) {
    // A changed layout cannot display stale coordinates. Hide until the next fit.
    const grid = source?.cols===cols && source.rows===rows ? source : null
    if (active !== grid || tUI.value?.image.width!==cols || tUI.value?.image.height!==rows || full) {
      dispose()
      active = grid
      tUI.value = texture(cols,rows)
      tPaper.value = texture(cols,rows)
      full = true
    }
    const dirty = grid?.dirty() ?? []
    const rects = full ? [{x:0,y:0,w:cols,h:rows}] : dirty
    if (!rects.length) return
    const ink = tUI.value, paper = tPaper.value
    if (grid) for (const {x,y,w,h} of rects) {
      for (let row=y;row<y+h;row++) {
        const start = row*cols+x
        for (let i=start;i<start+w;i++) {
          const c = grid.cells[i], offset = 4*i
          const filled = grid.occupied[i] !== 0
          ink.image.data.set(colors[c.fg] ?? colors[7],offset)
          ink.image.data[offset+3] = filled ? c.id : 0
          paper.image.data.set(colors[c.bg] ?? colors[0],offset)
          paper.image.data[offset+3] = filled ? 255 : 0
        }
        if (!full) for (const tex of [ink,paper]) tex.addUpdateRange(4*start,4*w)
      }
    }
    ink.needsUpdate = paper.needsUpdate = true
    full = false
  }
  return {tUI,tPaper,sync,dispose,set(grid){source=grid},restore(){full=true}}
}
