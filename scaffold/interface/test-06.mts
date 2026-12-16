import assert from 'node:assert/strict'
import {replay} from './replay.mts'
const sample = replay(new URL('./fixture.json',import.meta.url),1797411605000)
assert.match(sample.caption,/REPLAY .*simulated.*effects off/)
assert.equal(process.permission.has('fs.write'),false)
import {commands,layout,move} from './layout.mts'
for(const [w,h] of [[24,14],[62,20],[80,24],[120,40]]) for(const plain of [true,false]){
  const grid=layout(w,h,plain)
  const visited = new Set()
  let index=0
  for(const p of grid.panels){
    visited.add(commands[index])
    index=move(index,'ArrowRight')
    assert.ok(p.rect.x+p.rect.w<=w && p.rect.y>=grid.body.h && p.rect.y<h)
  }
  assert.deepEqual([...visited],commands)
  for(const frame of sample.frames) assert.deepEqual(grid,layout(w,h,plain))
}
console.log('PASS 06 | six commands | four grids | effects off | plain list')
