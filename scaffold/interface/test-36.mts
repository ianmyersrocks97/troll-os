import assert from 'node:assert/strict'
import {replay} from './replay.mts'
const sample = replay(new URL('./fixture.json',import.meta.url),1797411605000)
assert.match(sample.caption,/REPLAY .*simulated.*effects off/)
assert.equal(process.permission.has('fs.write'),false)
import {layout,commands} from './layout.mts'
import {direct} from './director.mts'
import {widget} from './widgets.mts'
for(const plain of [true,false]){
 const {panels}=layout(62,20,plain)
 assert.deepEqual(panels.map(p=>p.label),commands)
 for(const frame of sample.frames){
 const view=direct(frame,frame.tasks[0],0,{cols:62,rows:20,kind:'desktop',plain,showsPrivate:true})
 assert.match(widget(view,62),/G1.*blocked/)
 }
}
console.log('PASS 36 | effects off | same six actions and G1 status')
