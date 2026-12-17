import test from 'node:test'
import assert from 'node:assert/strict'
import {Contact} from './touch-motion.mjs'
import {MaterialField} from './material-fields.mjs'

const kinds=['water','paper','cloth','fire','crystal']
const down={type:'down',x:0,y:-.4}
const pull={type:'move',x:.85,y:-.7}
const fling={type:'up',vx:3.2,vy:-1.7}
const clampInk=out=>Math.max(out.q,out.exterior)
function render(field,contact,kind,t=0,w=160,h=56,stride=1){
  const scale=1.5,r=Math.min(w*.385,h*scale*.44)
  assert.ok(field.prepare(contact,kind,t,w,h,r,scale,stride))
  const ink=new Float32Array(w*h),marks=new Map(),out={}
  let hot=0,base=0,top=0
  for(let j=0;j<h;j++)for(let i=0;i<w;i++){
    const k=i+j*w,x=(i+.5-w/2)/r,y=(j+.5-h/2)*scale/r
    assert.equal(field.sample(k,x,y,out),out)
    assert.ok(out.q>=0&&out.q<=1&&out.exterior>=0&&out.exterior<=1)
    assert.ok(Number.isFinite(out.x+out.y+out.density))
    assert.ok(out.glyph===''||/^[!-~]$/.test(out.glyph))
    ink[k]=clampInk(out)
    if(ink[k]>.23){
      marks.set(out.glyph,1+(marks.get(out.glyph)||0))
      if(y<-.48)top++
      if(y>.25)base++
      if(y>.1&&ink[k]>.72)hot++
    }
  }
  return {ink,marks,hot,base,top}
}
function difference(a,b){
  let change=0,weight=0
  for(let i=0;i<a.length;i++){change+=Math.abs(a[i]-b[i]);weight+=a[i]}
  return change/weight
}

test('five silhouettes differ without any palette or character information',()=>{
  const field=new MaterialField(),seen=[]
  for(const kind of kinds){
    const c=new Contact().step(0,[],kind,true)
    const {ink,marks,hot,base,top}=render(field,c,kind)
    assert.ok(top>45&&base>480,kind+' has a substantial upper and lower profile')
    if(kind==='water')assert.ok(marks.get('~')>100&&base>top*3)
    if(kind==='cloth')assert.ok(marks.get('u')>50&&marks.get('@')>180)
    if(kind==='paper')assert.ok(marks.get('M')>75&&marks.get('#')>210)
    if(kind==='fire')assert.ok(marks.get('*')>240&&marks.get('%')>120&&hot>95)
    if(kind==='crystal')assert.ok(marks.get('/')>420&&marks.get('+')>110)
    for(const prev of seen){
      let intersection=0,union=0
      for(let i=0;i<ink.length;i++){
        const a=ink[i]>.23,b=prev.ink[i]>.23
        if(a&&b)intersection++
        if(a||b)union++
      }
      assert.ok(intersection/union<.85,kind+' distinct from '+prev.kind)
    }
    seen.push({kind,ink})
  }
})

test('each reduced-motion field responds immediately and returns exactly on release',()=>{
  const field=new MaterialField()
  for(const kind of kinds){
    const c=new Contact().step(0,[],kind,true)
    const idle=render(field,c,kind)
    const press=render(field,c.step(0,[down],kind,true),kind)
    const drag=render(field,c.step(0,[pull],kind,true),kind)
    assert.ok(difference(idle.ink,press.ink)>.08,kind+' indents')
    assert.ok(difference(press.ink,drag.ink)>.2,kind+' follows the pointer')
    assert.deepEqual(render(field,c.step(.06,[],kind,true),kind,114),drag)
    assert.deepEqual(render(field,c.step(.06,[fling],kind,true),kind,254),idle)
  }
})

test('full-motion flings are deterministic, evolve once released and eventually settle',()=>{
  for(const kind of kinds){
    const c=new Contact(),d=new Contact(),a=new MaterialField(),b=new MaterialField()
    let initial
    for(let n=0;n<=245;n++){
      const events=n===0?[down]:n===8?[pull]:n===16?[fling]:[]
      c.step(1/60,events,kind);d.step(1/60,events,kind)
      if(n!==17&&n!==29&&n!==245)continue
      const first=render(a,c,kind,n/60,105,49)
      const second=render(b,d,kind,n/60,105,49)
      assert.deepEqual(first,second)
      if(n===17)initial=first
      if(n===29)assert.ok(difference(initial.ink,first.ink)>.06,kind+' carries release energy')
      if(n===245)assert.deepEqual(first,render(b,new Contact().step(0,[],kind),kind,n/60,105,49))
    }
  }
})

test('separated lobes retain an ink bridge along either contact axis',()=>{
  const field=new MaterialField(),out={}
  for(const kind of kinds)for(const vertical of [false,true]){
    const c=new Contact().step(0,[down,{...pull,pinch:1.2,axisX:vertical?0:1,axisY:vertical?1:0}],kind,true)
    const {ink}=render(field,c,kind,0,111,75)
    const middle=(ink.length-1)/2
    assert.ok(ink[middle]>.7)
    const step=vertical?111:1
    let lo=0,hi=0
    for(let i=10;i<36;i++){lo+=ink[middle-i*step];hi+=ink[middle+i*step]}
    assert.ok(lo>0&&hi>0,kind+' retained both lobes')
    field.sample(middle,vertical?.3:0,vertical?0:.3,out)
    assert.equal(out.exterior,0)
  }
})

test('invalid layout, clipping, rapid resize and extreme events cannot leak previous ink',()=>{
  const field=new MaterialField(),c=new Contact(),out={}
  for(const kind of kinds){
    c.step(1,[{...down,x:1e200,y:-1e200},{...pull,x:-1e200,y:1e200,pinch:-1.38}],kind)
    for(const [w,h] of [[1,1],[11,6],[37,60],[160,56],[360,100]]){
      const frame=render(field,c,kind,Number.NaN,w,h,2)
      assert.equal(frame.ink.length,w*h)
    }
    const count=field.count
    for(const k of [-1,.1,Infinity,NaN,count]){
      Object.assign(out,{q:1,glyph:'!',exterior:1,density:1})
      field.sample(k,NaN,Infinity,out)
      assert.deepEqual(out,{q:0,exterior:0,glyph:'',density:0,x:0,y:0})
    }
    c.step(.06,[{type:'cancel'}],kind)
    assert.deepEqual(render(field,c,kind,0,63,30),render(new MaterialField(),c,kind,0,63,30))
  }
  for(const args of [[c,'jelly',0,14,8,4,1.5],[null,'paper',0,14,8,4,1.5],
    [c,'water',0,361,1,1,1],[c,'water',0,360,101,1,1],[c,'fire',0,17,0,0,1],
    [c,'fire',0,12.1,11,4,1],[c,'paper',0,12,11,NaN,1],[c,'cloth',0,1,1,1,Infinity]]){
    assert.equal(field.prepare(...args),false)
    assert.equal(field.sample(0,0,0,out).q,0)
  }
})

test('36,000-cell budget reuses storage, returns finite ASCII samples and admits lower detail',t=>{
  const field=new MaterialField(),out={},timings=[]
  const c=new Contact()
  field.prepare(c,'water',0,360,100,66,1.5)
  const {level,glyph,vx,vy}=field
  assert.equal(level.byteLength+glyph.byteLength+vx.byteLength+vy.byteLength,180288)
  for(const kind of kinds){
    c.clear()
    c.step(.05,[down,pull,fling],kind)
    let value=0
    const start=performance.now()
    for(let n=0;n<10;n++){
      c.step(1/60,[],kind)
      const detail=n%2+1
      assert.ok(field.prepare(c,kind,n/60,360,100,66,1.5,detail))
      assert.equal(field.stride,detail)
      for(let k=0;k<36000;k++){
        const x=((k%360)-179.5)/66,y=(Math.floor(k/360)-49.5)*1.5/66
        value+=clampInk(field.sample(k,x,y,out))
      }
    }
    assert.ok(value>0&&value<=360000)
    timings.push(kind+' '+((performance.now()-start)/10).toFixed(2)+'ms')
    assert.equal(field.level,level);assert.equal(field.glyph,glyph)
    assert.equal(field.vx,vx);assert.equal(field.vy,vy)
    c.step(0,[down],kind,true)
    assert.ok(field.prepare(c,kind,0,80,44,26,1.5,2))
    assert.equal(field.stride,1,'active drag keeps full detail')
  }
  t.diagnostic('Mean prepare + 36,000 reads across both detail levels · '+timings.join(' · '))
})
