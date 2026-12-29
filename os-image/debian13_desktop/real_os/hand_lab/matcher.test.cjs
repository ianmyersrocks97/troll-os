// Synthetic landmark checks only. No webcam accuracy is inferred.
const {test} = require('node:test')
const assert = require('node:assert/strict')
require('./matcher.js')

function hand(sign, x=.5, y=.6, angle=0, size=.10) {
  const p = [[0,0],[-.15,-.35],[-.25,-.6],[-.33,-.85],[-.36,-.91]]
  const straight = {open:'imrl', flat:'imrl', two:'im', thumb:'im', point:'i', cross:'im',
                    pinch:'mrl', horns:'il', shaka:'l', fist:'', cup:''}[sign]
  if (['shaka','thumb','flat','open'].includes(sign)) p[4] = [-1.2,-.8]
  for (const [n,key] of [...'imrl'].entries()) {
    const col = (n-1)*.25
    const tip = sign === 'open' ? col*2 : col
    p.push([col,-1], [col,-1.4])
    if (straight.includes(key)) p.push([(col+tip)/2,-1.7],[tip,-1.95])
    else if (sign === 'cup') p.push([col,-1.57,-.3],[col,-1.34,-.55])
    else p.push([col,-1.1,-.2],[col,-.8,-.18])
  }
  if (sign === 'pinch') p[8] = p[4] = [-.65,-1.45]
  if (sign === 'cross') [p[8],p[12]] = [p[12],p[8]]
  return p.map(([u,v,z=0]) => ({
    x:x+size*(Math.cos(angle)*u-Math.sin(angle)*v),
    y:y+size*(Math.sin(angle)*u+Math.cos(angle)*v), z:z*size
  }))
}

const two = (sign,gap=.27,y=.6) => [hand(sign,.5-gap/2,y), hand(sign,.5+gap/2,y)]
const pose = Array.from({length:33}, () => ({x:.5,y:.5,visibility:.95}))
const solo = (...args) => [hand(...args)]
const turn = angle => solo('pinch',.5,.6,angle)
const grow = sign => solo(sign,.5,.6,0,.15)
const traces = [
  [solo('point')], [solo('open')], [solo('fist')], [solo('pinch')], [solo('two')],
  [solo('point'),solo('point',.61)],
  [solo('pinch'),solo('flat')],
  Array(7).fill(solo('pinch')),
  [solo('pinch'),solo('pinch',.62),solo('flat',.62)],
  [solo('fist'),solo('fist',.63)],
  [solo('fist'),solo('flat')],
  Array(7).fill(solo('open')),
  [two('pinch'),two('pinch',.45)], [two('pinch'),two('pinch',.13)],
  [turn(0),turn(.8)], [turn(0),turn(-.8)],
  [solo('horns')], [solo('shaka')], [solo('cross')], [two('open')],
  Array(6).fill(two('flat',.1)),
  [two('two',.12)],
  [[hand('flat',.35,.5,Math.PI),hand('flat',.65,.5,Math.PI)]],
  [[hand('fist',.41),hand('flat',.59)],two('fist',.18)],
  [two('fist'),[hand('fist',.365),hand('fist',.635,.6,.8)]],
  [two('open',.28,.4)],
  [two('open',.28,.4),two('open',.28,.6)],
  [solo('flat',.5,.5,Math.PI/2)], [solo('flat',.5,.5,Math.PI)], [solo('flat')], [solo('cup')],
  [solo('two'),solo('thumb')],
  [solo('point'),solo('point'),solo('point',.69)],
  [solo('open'),grow('open')], [solo('fist'),grow('fist')],
  [solo('fist'),solo('flat',.68)], [solo('open'),solo('fist',.68)],
  [two('flat',.34),two('flat',.09)], [two('open'),two('open',.44)],
  [solo('fist'),solo('fist',.68)]
]
function run(frames,body=pose) {
  const m = createGestureMatcher()
  return frames.map((h,i)=>m.read(h,body,100*i))
}
assert.equal(traces.length,40)
traces.forEach((frames,i)=>{
  const id = 'G'+String(i+1).padStart(2,'0')
  test(id,()=>{
    const hits = run(frames).at(-1)
    assert.ok(hits.includes(id), id+' missing, got '+hits.join(', '))
  })
})
test('lost or malformed landmarks cannot fake releases or jumps',()=>{
  for (const missing of [null,[],[[]],[Array(21)],[Array(21).fill({x:NaN,y:.5})]]) {
    const result = run([solo('pinch'),missing,solo('point',.72)])
    assert.deepEqual(result.slice(1),[[],['G01']])
  }
  const m=createGestureMatcher()
  m.read(solo('pinch'),null,0)
  assert.deepEqual(m.read(solo('point'),null,500),['G01'])
  m.read(solo('pinch'),null,550)
  m.reset()
  assert.deepEqual(m.read(solo('point'),null,600),['G01'])
})
test('a drag, twist or long hold cannot become a tap',()=>{
  for (const frames of [traces[8], [...traces[14],solo('flat')],[...traces[7],solo('flat')]]) {
    assert.equal(run(frames).flat().includes('G07'),false)
  }
  assert.equal(run([turn(0),solo('pinch',.6),solo('pinch',.6,.6,.8)]).flat().includes('G15'),false)
})
test('shoulder check requires visibility and a prior raise',()=>{
  assert.equal(run(traces[26],null).flat().includes('G26'),false)
  assert.equal(run(traces[26],pose.map(p=>({...p,visibility:.1}))).flat().includes('G26'),false)
  assert.equal(run([two('open')]).flat().includes('G27'),false)
  assert.equal(run([traces[25][0],[],two('open')]).flat().includes('G27'),false)
})
test('order changes are stationary, clap and clasp are separate',()=>{
  const flipped = two('pinch').reverse()
  assert.deepEqual(run([two('pinch'),flipped]).at(-1),['G04'])
  assert.equal(run([...traces[37],...traces[20]]).flat().includes('G21'),false)
  assert.equal(run(traces[20]).flat().includes('G38'),false)
})
