import test from 'node:test'
import assert from 'node:assert/strict'
import {registerHooks} from 'node:module'
import {pinned} from '../grid05a/build.mjs'

// Exercise the real pinned City hash without writing a bundle or starting Vite.
const cityGrid='city-test:src/renderer/grid.ts'
const hook=registerHooks({
  resolve(id,context,next){
    const url=id==='city/renderer/grid.ts'?cityGrid:
      context.parentURL===cityGrid&&id==='../tokens'?'city-test:src/tokens/index.ts':
      context.parentURL===cityGrid&&id==='./atlas.json'?'city-test:src/renderer/atlas.json':null
    return url?{url,shortCircuit:true,...(url.endsWith('.json')?{importAttributes:{type:'json'}}:{})}:next(id,context)
  },
  load(url,context,next){
    if(!url.startsWith('city-test:'))return next(url,context)
    const source=pinned(url.slice(10)).toString('utf8')
    return {format:url.endsWith('.json')?'json':'module-typescript',source,shortCircuit:true}
  }
})
const {scene}=await import('./scenery.mjs').finally(()=>hook.deregister())

const moods=['violet','city','neighborhood','space','greek']
function draw(w,h,mood,t=0){
  const values=new Uint16Array(w*h)
  let count=0
  scene(w,h,mood,t,(x,y,g,s)=>{
    if(!Number.isInteger(x)||!Number.isInteger(y)||x<0||x>=w||y<0||y>=h||
      !Number.isInteger(s)||s<0||s>7||!/^[!-~]$/.test(g))
      assert.fail('Invalid glyph in '+mood+' '+w+'x'+h+' at '+x+','+y)
    const i=x+w*y
    if(values[i])assert.fail('Overdraw at '+x+','+y+' in '+mood)
    values[i]=g.charCodeAt(0)+s*128
    count++
  })
  const glyph=(x,y)=>String.fromCharCode(values[x+w*y]%128||32)
  const row=y=>Array.from({length:w},(_,x)=>glyph(x,y)).join('')
  return {count,values,row,glyph,shade:(x,y)=>values[x+w*y]>>7}
}

test('Every scene stays inside a unique, integer ASCII grid including the 36,000 cell extremes',()=>{
  for(const [w,h] of [[1,1],[2,3],[6,8],[18,12],[24,10],[33,16],[36,18],[58,21],[84,65],[90,42],[248,64],
    [360,100],[1,36000],[36000,1]]){
    for(const mood of moods){
      const {count}=draw(w,h,mood,9.8)
      assert.ok(count<=w*h)
      if(w>=24&&h>=10)assert.ok(count>0)
    }
  }
  for(const dims of [[NaN,20],[0,2],[100,-1],[1.5,20],[7,Infinity],[361,100],['2',2]]){
    scene(...dims,'city',1,()=>assert.fail('Invalid coordinates must not allocate or draw'))
  }
})

test('A quiet central window remains available for the text and Trollie',()=>{
  for(const [w,h] of [[84,65],[90,42],[248,64],[44,23]]){
    for(const mood of moods){
      const {glyph}=draw(w,h,mood,8)
      for(let y=0;y<h;y++)for(let x=0;x<w;x++){
        const u=(x+.5)/w,v=(y+.5)/h
        if(u>.37&&u<.63&&v>.325&&v<.57)assert.equal(glyph(x,y),' ',mood+' center')
      }
    }
  }
  const violet=draw(248,64,'violet')
  assert.ok(violet.count<248*64*.016)
  assert.ok(violet.values.every(v=>v<3*128))
})

test('City has stepped crowns, an arched bridge and reflections, only binary trails move',()=>{
  const w=248,h=64
  const first=draw(w,h,'city')
  assert.deepEqual(draw(w,h,'city',.33).values,first.values)
  const next=draw(w,h,'city',.34)
  let changed=0,drops=0,down=0
  for(let y=0;y<h;y++)for(let x=0;x<w;x++){
    const i=y*w+x
    if(first.values[i]!==next.values[i]){
      changed++
      assert.match(first.glyph(x,y),/^[ 01]$/)
      assert.match(next.glyph(x,y),/^[ 01]$/)
    }
    if(first.shade(x,y)===5&&/[01]/.test(first.glyph(x,y))){
      drops++
      if([1,2].some(k=>next.shade(x,y+k)===5&&/[01]/.test(next.glyph(x,y+k))))down++
    }
  }
  assert.ok(changed>400&&drops>30&&down>drops*.65)
  const lines=Array.from({length:h},(_,y)=>first.row(y))
  const shore=lines.findIndex(s=>/^=+$/.test(s))
  assert.ok(shore>h*.8&&shore<h-3)
  assert.match(lines.slice(0,shore-10).join('\n'),/\+-----+\+/)
  assert.match(lines.slice(shore-12,shore).join('\n'),/_{8}/)
  assert.match(lines[shore-3],/\|  \|  \|/)
  assert.match(lines.slice(shore+1).join(''),/[~:]/)
  assert.deepEqual(draw(w,h,'city',NaN).values,first.values)
})

test('Neighborhood has several occupied homes, stars, branches, gate and pickets',()=>{
  for(const [w,h] of [[84,65],[248,64]]){
    const frame=draw(w,h,'neighborhood')
    const lines=Array.from({length:h},(_,y)=>frame.row(y))
    const text=lines.join('\n')
    assert.ok(text.match(/\[([+#])\]/g).length>=4)
    assert.ok(text.match(/\|o\|/g).length>=2)
    assert.match(text,/--\|--/)
    assert.match(text,/\/\|\\/)
    assert.match(lines.slice(0,h/3).join(''),/[+*]/)
    assert.match(lines.at(-1),/\/[ ,_.]+\\/)
    assert.ok(frame.values.some(n=>(n>>7)===6))
  }
})

test('Space separates the galaxy, constellation, ringed planet, and lit moon',()=>{
  const w=248,h=64
  const frame=draw(w,h,'space')
  function window(x0,x1,y0,y1){
    return Array.from({length:y1-y0},(_,i)=>frame.row(y0+i).slice(x0,x1)).join('\n')
  }
  assert.match(window(26,52,9,20),/\*{2}/)
  assert.ok(window(165,242,3,17).match(/\*/g).length>=6)
  assert.match(window(19,58,39,53),/={3}/)
  assert.match(window(200,248,51,64),/[%#]/)
  assert.ok(new Set(frame.values.filter(n=>n).map(n=>n>>7)).size>=5)
})

test('Greek columns, laurel, ribbon and key reflect glyph orientation and light at both widths',()=>{
  const flip={'/':'\\','\\':'/','(':')',')':'(','[':']',']':'[','<':'>','>':'<','{':'}','}':'{'}
  for(const [w,h] of [[24,10],[45,22],[84,65],[91,43],[248,64]]){
    const frame=draw(w,h,'greek')
    for(let y=0;y<h;y++)for(let x=0;x<w;x++){
      const g=frame.glyph(x,y)
      assert.equal(frame.glyph(w-1-x,y),flip[g]||g)
      assert.equal(frame.shade(w-1-x,y),frame.shade(x,y))
    }
    if(h>=30){
      const text=Array.from({length:h},(_,i)=>frame.row(i)).join('\n')
      assert.match(text,/\(@\)=+\(@\)/)
      assert.match(text,/\|:\|:\|/)
      assert.match(text,/<o=@/)
      assert.match(frame.row(h-4),/\+-----\+/)
    }
  }
})

test('Cached scenes replay at fixed ticks, survive resize and ignore invalid mood keys',t=>{
  for(const mood of moods){
    const before=draw(90,42,mood,17)
    if(mood!=='city')assert.deepEqual(draw(90,42,mood,2e5).values,before.values)
    draw(40,24,mood,3)
    assert.deepEqual(draw(90,42,mood,17).values,before.values)
  }
  assert.deepEqual(draw(90,42,'__proto__').values,draw(90,42,'violet').values)
  const times=[]
  for(const mood of moods){
    let cells=0
    const emit=()=>{cells++}
    scene(360,100,mood,0,emit)
    const t0=performance.now()
    for(let i=1;i<=24;i++)scene(360,100,mood,i/3,emit)
    assert.ok(cells<=25*36000)
    times.push(mood+' '+((performance.now()-t0)/24).toFixed(2)+'ms')
  }
  t.diagnostic('Cached replay for a 36,000-cell grid, including new rain ticks. '+times.join(', '))
})
