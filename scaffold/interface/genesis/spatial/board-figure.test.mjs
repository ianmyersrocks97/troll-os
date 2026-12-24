import assert from 'node:assert/strict'
import {test} from 'node:test'
import {silhouette,depthOf} from './board-figure.mjs'

test('the cut-out drops the ground, keeps black cloth inside the outline, and swells toward the middle',()=>{
  const w=40,h=40,data=new Uint8ClampedArray(w*h*4)
  for(let y=8;y<40;y++)for(let x=8;x<32;x++){
    const cloth=x>14&&x<26&&y>16&&y<30 // a black fold with lit cloth all round it
    if(!cloth)data.fill(200,(y*w+x)*4,(y*w+x)*4+3)
  }
  const mask=silhouette(data,w,h),at=(x,y)=>y*w+x
  assert.equal(mask[at(1,1)],0);assert.equal(mask[at(38,38)],0)
  assert.equal(mask[at(20,23)],1,'black inside the figure stays')
  assert.equal(mask[at(10,35)],1)
  const d=depthOf(mask,w,h)
  assert.equal(d[at(1,1)],0)
  assert.ok(d[at(20,24)]>d[at(9,24)]&&d[at(20,24)]<=16)
})
