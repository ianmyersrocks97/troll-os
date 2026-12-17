import test from 'node:test'
import assert from 'node:assert/strict'
import {Contact,dynamics} from './touch-motion.mjs'
import {Membrane} from './touch-waves.mjs'
import {field} from './fields.mjs'

const kinds=Object.keys(dynamics)
const down={type:'down',x:0,y:-.42}
const pull={type:'move',x:1,y:-.83}
const up={type:'up',vx:4.5,vy:.2}
const sample=(c,x,y,t=.3)=>c.sample(x,y,t,c.kind,{})
const near=(x,y,epsilon=1e-6)=>assert.ok(Math.abs(x-y)<epsilon,x+' does not match '+y)
function pose(kind,events=[down],frames=15,c=new Contact()){
  for(let i=0;i<frames;i++)c.step(1/60,i===0?events:[],kind)
  return c
}
function ink(c,x,y){
  const m=sample(c,x,y)
  return Math.max(m.exterior,field('body',m.x,m.y,.3,.6,0,0,.54))
}

test('All six materials accept a moving contact and a fling, then settle exactly',()=>{
  const signatures=[]
  for(const kind of kinds){
    const c=pose(kind)
    assert.equal(c.down,true)
    assert.ok(c.press>.9)
    const pressed=sample(c,0,-.5)
    signatures.push(JSON.stringify(pressed))
    const moved=pose(kind,[pull],11,c)
    assert.ok(moved.tugX>.6)
    assert.notDeepEqual(sample(c,0,-.5),pressed)
    pose(kind,[up],8,c)
    assert.equal(c.down,false)
    assert.ok(c.rootX>.2)
    assert.ok(c.force>.1)
    pose(kind,[],230,c)
    const idle=pose(kind,[],1)
    assert.deepEqual(sample(c,.3,-.21),sample(idle,.3,-.21))
    assert.equal(c.force,0)
    assert.equal(c.flecks.active,false)
    assert.equal(c.wave.energy,0)
  }
  assert.equal(new Set(signatures).size,6)
})

test('Jelly dents on the touched edge, bulges sideways, and leaves a thin neck when dragged',()=>{
  const c=pose('jelly')
  assert.ok(sample(c,0,-.5).y< -1)
  assert.ok(sample(c,.8,0).x<.73)
  const edge=pose('jelly',[{...down,x:.75,y:0}])
  assert.ok(sample(edge,.78,0).x>1.2)
  const drag=pose('jelly',[{...down,x:.27,y:-.22},{...pull,x:1.14,y:-.95}])
  assert.ok(ink(drag,1.13,-.94)>.4)
  assert.ok(ink(drag,.89,-.74)>.4)
  assert.ok(ink(drag,1.15,-.53)<.1)
  pose('jelly',[up],5,drag)
  let trailing=0
  for(let i=-28;i<=-15;i++)for(let j=-12;j<12;j++)
    if(sample(drag,drag.rootX+i*.05,drag.rootY+j*.05).exterior>.12)trailing++
  assert.ok(trailing>1)
})

test('A pinch compresses, a larger stretch splits along either axis and release rejoins',()=>{
  const gesture=(pinch,axisX=1,axisY=0)=>pose('jelly',[down,{type:'move',x:0,y:-.42,pinch,axisX,axisY}])
  const compressed=gesture(-.9)
  assert.ok(sample(compressed,.73,0).x>sample(gesture(.30),.73,0).x)
  assert.equal(gesture(.4).tear,0)
  for(const [a,b] of [[1,0],[0,1],[.6,.8]]){
    const c=gesture(1.2,a,b)
    assert.equal(c.tear,1)
    assert.ok(ink(c,.67*a,.67*b)>.55)
    assert.ok(ink(c,-.67*a,-.67*b)>.55)
    assert.ok(ink(c,0,0)>.55)
    assert.ok(ink(c,.19*b,-.19*a)<.04)
    pose('jelly',[{type:'up'}],35,c)
    assert.equal(c.tear,0)
    assert.ok(ink(c,.19*b,-.19*a)>.5)
  }
})

test('Water propagates away from an impact, cloth bends preferentially, and both dissipate',()=>{
  const water=new Membrane(),cloth=new Membrane()
  for(const grid of [water,cloth])grid.impulse(0,0,16)
  water.advance(1/120,false)
  assert.equal(water.read(.52,0),0)
  for(let i=0;i<24;i++){water.advance(1/120,false);cloth.advance(1/120,true)}
  assert.ok(water.read(.52,0)>.05)
  near(water.read(.52,0),water.read(0,.52))
  assert.ok(Math.abs(cloth.read(.52,0)-cloth.read(0,.52))>.04)
  for(let i=0;i<610;i++){water.advance(1/120,false);cloth.advance(1/120,true)}
  assert.equal(water.energy,0)
  assert.equal(cloth.energy,0)
})

test('Press raises the edges of the splash without tearing the base of the pool',()=>{
  const c=new Contact().step(0,[down],'water',true)
  assert.ok(sample(c,0,-.35).y<sample(c,.48,-.35).y-.4)
  for(let i=-10;i<=10;i++)assert.ok(ink(c,i*.05,.47)>.1)
})

test('Detached drops, chips and sparks move, expire and never transfer to a new material',()=>{
  for(const kind of ['water','crystal','fire']){
    const c=pose(kind)
    const before=c.flecks.ink.slice()
    assert.ok(before.some(n=>n>0))
    assert.ok(c.flecks.vy.some(n=>n<0))
    pose(kind,[],5,c)
    assert.notDeepEqual(c.flecks.ink,before)
    pose(kind,[],60,c)
    assert.equal(c.flecks.active,false)
    assert.ok(c.flecks.ink.every(n=>n===0))
    c.step(.02,[up],kind)
    assert.equal(c.flecks.active,true)
    c.step(.02,[],'paper')
    assert.equal(c.flecks.active,false)
    assert.equal(c.wave.energy,0)
  }
})

test('Identical input is deterministic across independent instances and 30/60/120 Hz',()=>{
  for(const kind of kinds){
    const simulate=hz=>{
      const c=new Contact()
      for(const action of [down,pull,up])for(let i=0;i<hz/5;i++)c.step(1/hz,i===0?[action]:[],kind)
      return c
    }
    const normal=simulate(60)
    assert.deepEqual(normal,simulate(60))
    for(const hz of [30,120]){
      const other=simulate(hz)
      for(const key of ['x','y','vx','vy','press','force','burst','rootX','rootY'])near(normal[key],other[key])
      for(const x of [-1,-.6,0,.23,1])for(const y of [-.95,-.5,.12,.7]){
        const a=sample(normal,x,y),b=sample(other,x,y)
        for(const key of ['x','y','density','exterior'])near(a[key],b[key])
      }
    }
  }
})

test('Reduced motion responds to position without integrating time or emitting particles',()=>{
  for(const kind of kinds){
    const c=new Contact().step(0,[down,pull],kind,true)
    const before=sample(c,.4,-.7,0)
    assert.equal(c.press,1)
    assert.equal(c.flecks.active,false)
    assert.equal(c.wave.energy,0)
    for(let i=0;i<6;i++)c.step(.05,[],kind,true)
    assert.deepEqual(sample(c,.4,-.7,320),before)
    c.step(.01,[up],kind,true)
    assert.equal(c.force,0)
    assert.deepEqual(sample(c,.4,-.7,320),sample(new Contact().step(.05,[],kind,true),.4,-.7,0))
  }
})

test('Invalid and extreme samples stay finite, cancellation clears pending motion',()=>{
  const bad=[undefined,NaN,Infinity,-Infinity,null,Number.MAX_VALUE,-1e22,'3',{},0]
  for(const kind of [...kinds,'__proto__','constructor',null]){
    const c=new Contact()
    for(const n of bad){
      c.step(n,[null,{},down,{type:'move',x:n,y:n,pinch:n,axisX:n,axisY:n},{type:'up',vx:n,vy:n}],kind)
      const out=sample(c,n,n,n)
      assert.ok([out.x,out.y,out.density,out.exterior].every(Number.isFinite))
      assert.match(out.glyph,/^[!-~]?$/)
      assert.ok(Math.abs(out.x)<=4&&Math.abs(out.y)<=4&&Math.abs(out.density)<=.68&&out.exterior>=0&&out.exterior<=1)
    }
    c.step(999,[down,pull,{type:'cancel'}],kind)
    assert.equal(c.down,false)
    assert.equal(c.force,0)
    assert.equal(sample(c,0,0).exterior,0)
    c.step(.06,null,kind)
  }
})

test('Stress keeps the fixed physics budget, finite state and one reused output object',t=>{
  const c=new Contact(),out={}
  const storage=[c.wave.height,c.wave.speed,c.flecks.ink,c.flecks.x,c.flecks.y,c.flecks.vx,c.flecks.vy,c.flecks.life]
  const bytes=storage.reduce((n,a)=>n+a.byteLength,0)
  assert.ok(bytes<24*1024)
  const times=[]
  let sum=0
  for(const kind of kinds){
    c.step(.06,[down],kind)
    for(let i=0;i<360;i++){
      const e={type:'move',x:Math.sin(i*.45)*2,y:Math.cos(i*.77)*3,pinch:Math.sin(i*.01)}
      c.step(i%4===0?2:1/60,[e],kind)
    }
    const start=performance.now()
    for(let j=0;j<120;j++)for(let i=0;i<300;i++){
      const returned=c.sample(i*.01-1.5,j*.02-1.2,1,kind,out)
      if(returned!==out)assert.fail('Contact.sample must reuse its output object')
      sum+=out.x+out.y+out.density+out.exterior
    }
    times.push(kind+' '+(performance.now()-start).toFixed(2)+'ms')
    assert.ok(Number.isFinite(sum))
    assert.ok(storage.every(a=>a.every(Number.isFinite)))
    assert.ok(Math.abs(c.x)<=1.45&&Math.abs(c.y)<=1.45)
    assert.ok(c.wave.height.every(n=>Math.abs(n)<1.301))
  }
  assert.equal(c.flecks.ink,storage[2])
  assert.equal(c.wave.height,storage[0])
  t.diagnostic(bytes+' bytes of typed arrays. 36,000 samples per material. '+times.join(', '))
})
