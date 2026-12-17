import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {sentence,flight,formation,formationMix,cellsWide,loadShape,progress} from './words.mjs'

const text='José  e\u0301 · 👩🏾‍🚀 研究   🇨🇦  1️⃣\r\n𝄞\tΔελτα  '
const rawBird=JSON.parse(readFileSync(new URL('shapes/firebird.json',import.meta.url)))
const join=frame=>frame.map(m=>m.g).join('')
const near=(a,b,epsilon=1e-7)=>assert.ok(Math.abs(a-b)<epsilon,a+' differs from '+b)

function validate(plan,value,cols,rows,phase){
  const frame=flight(plan,phase)
  assert.equal(join(frame),value)
  assert.equal(frame.length,plan.length)
  for(const [i,m] of frame.entries()){
    const owner=plan[i]
    assert.equal(m.owner,i)
    assert.equal(m.index,owner.index)
    assert.equal(m.sourceWord,owner.sourceWord)
    assert.equal(m.glyph,owner.g)
    assert.equal(m.velocity.x,m.vx)
    assert.equal(m.velocity.y,m.vy)
    assert.equal(m.w,owner.w)
    assert.ok(Number.isFinite(m.vx)&&Number.isFinite(m.vy))
    assert.ok(m.x>=0&&m.x+m.w<=cols&&m.y>=0&&m.y+1<=rows)
    assert.ok(Math.round(m.x)+m.w<=cols&&Math.round(m.y)<rows)
  }
}

test('Owners preserve exact graphemes, source offsets and display widths',()=>{
  const plan=sentence(text,88,32)
  assert.equal(join(plan),text)
  for(const [g,width] of [['e\u0301',1],['👩🏾‍🚀',2],['研',2],['🇨🇦',2],['1️⃣',2],['𝄞',1],['\r\n',1]]){
    const m=plan.find(m=>m.g===g)
    assert.equal(m.w,width)
    assert.equal(m.index,text.indexOf(g))
  }
  for(const g of ['㊗️','あ','한','Ａ','⌚','🧑‍🤝‍🧑','𠀀','　'])assert.equal(cellsWide(g),2)
  for(const g of ['Δ','£','Я','ﾌ','↖','♫'])assert.equal(cellsWide(g),1)
  assert.deepEqual(flight(plan,0),plan)
  assert.deepEqual(flight(plan,1),plan)
  assert.equal(join(flight(plan,1)),text)
  assert.notEqual(join(plan),text.normalize('NFC'))
})

test('Words wrap as units, tracking repeated separators and hard breaks',()=>{
  const plan=sentence('red   green blue\r\nmoon',9,8)
  for(const [i,word] of ['red','green','blue','moon'].entries()){
    const letters=plan.filter(m=>m.sourceWord===i&&m.g.trim())
    assert.equal(join(letters),word)
    assert.equal(new Set(letters.map(m=>m.y)).size,1)
    letters.slice(1).forEach((m,j)=>assert.equal(m.x,letters[j].x+letters[j].w))
  }
  assert.equal(plan.find(m=>m.g==='m').y,plan.find(m=>m.g==='b').y+1)
  for(const [raw,cols,rows] of [['abc def',3,4],['ab\ncd',2,4],['a ＡＡ',4,4],['words '.repeat(75),96,24]]){
    const marks=sentence(raw,cols,rows)
    for(const frame of [marks,flight(marks,.5)]){
      const seen=new Set()
      for(const m of frame)for(let i=0;i<m.w;i++){
        const index=m.y*cols+m.x+i
        assert.equal(seen.has(index),false,'One owner per available cell for '+raw.slice(0,10))
        seen.add(index)
      }
    }
  }
})

test('The whole round trip stays in bounds on tiny, narrow and 36,000-cell grids',()=>{
  for(const [cols,rows,value] of [[2,1,'A界🇨🇦e\u0301😀\n'],[2,7,text],[15,8,text],[3,1,'🙂'.repeat(240)],
    [35,13,'a'.repeat(480)],[360,100,text],[2,18000,'\r\n'.repeat(240)],[36000,1,'🧩 x'],[10,2,'']]){
    const plan=sentence(value,cols,rows)
    for(const phase of [undefined,null,NaN,-Infinity,-1,0,.001,.18,.28,.4199,.42,.5,.58,.731,.99,1,2,Infinity]){
      validate(plan,value,cols,rows,phase)
      const mix=formationMix(phase)
      assert.ok(Number.isFinite(mix)&&mix>=0&&mix<=1)
    }
    const mask=formation(plan)
    assert.ok(mask.length<=cols*rows)
    const used=new Set(mask.map(c=>c.y*cols+c.x))
    assert.equal(used.size,mask.length)
    for(const m of flight(plan,.5))for(let k=0;k<m.w;k++)assert.ok(used.has(m.y*cols+m.x+k))
  }
})

test('At the midpoint Firebird has two raised wings, a spine, a tail and whole words',()=>{
  const plan=sentence('Our words become a bird and find the way home.',88,28)
  const contour=formation(plan)
  assert.ok(contour.some(c=>c.x<18&&c.y<5))
  assert.ok(contour.some(c=>c.x>69&&c.y<5))
  assert.ok(contour.some(c=>c.x===44&&c.y===13))
  assert.ok(contour.some(c=>c.y>23&&c.x<41))
  assert.ok(contour.some(c=>c.y>23&&c.x>47))
  assert.ok(contour.every(c=>c.q>0&&c.q<=1))
  const target=flight(plan,.5)
  for(const phase of [.42,.47,.58]){
    assert.equal(formationMix(phase),1)
    assert.deepEqual(flight(plan,phase),target)
  }
  assert.equal(formationMix(0),0)
  assert.equal(formationMix(1),0)
  assert.deepEqual(formation(sentence(join(plan),88,28,{shape:rawBird})),contour)
  for(const [i,m] of target.entries()){
    assert.equal(m.x,m.tx)
    assert.equal(m.y,m.ty)
    assert.equal(m.vx,0)
    assert.equal(m.vy,0)
    const prev=target[i-1]
    if(prev&&m.sourceWord===prev.sourceWord&&m.g.trim()&&prev.g.trim()){
      assert.equal(m.x,prev.x+prev.w)
      assert.equal(m.y,prev.y)
    }
  }
})

test('Analytic velocity matches positions and reverses sign on the return leg',()=>{
  const marks=sentence(text,87,36)
  const h=1e-6
  for(const p of [.035,.147,.28,.41,.5,.61,.72,.94]){
    const frame=flight(marks,p),reverse=flight(marks,1-p)
    const left=flight(marks,p-h),right=flight(marks,p+h)
    frame.forEach((m,i)=>{
      near(m.x,reverse[i].x)
      near(m.y,reverse[i].y)
      near(m.vx,-reverse[i].vx)
      near(m.vy,-reverse[i].vy)
      near(m.vx,(right[i].x-left[i].x)/(2*h),1e-4)
      near(m.vy,(right[i].y-left[i].y)/(2*h),1e-4)
    })
  }
})

test('Seed varies flight only. A resize keeps all owners, offsets and widths',()=>{
  const make=seed=>sentence(text,60,18,{seed})
  const a=make(27),b=make(27),c=make(0xffffffff)
  assert.deepEqual(flight(a,.32),flight(b,.32))
  assert.notDeepEqual(flight(a,.32),flight(c,.32))
  assert.deepEqual(a,c)
  assert.deepEqual(formation(a),formation(c))
  const owners=list=>list.map(({g,w,index,owner,sourceWord})=>[g,w,index,owner,sourceWord])
  assert.deepEqual(owners(a),owners(sentence(text,17,5)))
})

test('Seeded mixed-script layouts round trip in 128 reproducible grid sizes',()=>{
  let seed=17795031
  const random=()=>((seed=(Math.imul(seed,1664525)+1013904223)>>>0)/4294967296)
  const parts=['a','f','F','ü','界','\r\n','\n',' ','e\u0301','👩🏾‍🚀','🇺🇸','™️','🩷','１２','👨‍👩‍👧‍👦','ग','क','ते','ব','১']
  for(let sample=0;sample<128;sample++){
    const length=1+Math.floor(random()*117)
    const raw=Array.from({length},()=>parts[Math.floor(random()*parts.length)]).join('').slice(0,480)
    const cols=2+Math.floor(random()*118),rows=1+Math.floor(random()*49)
    const marks=sentence(raw,cols,rows,{seed})
    assert.ok(formation(marks).length<=cols*rows)
    for(const phase of [0,random(),.5,random(),1])validate(marks,raw,cols,rows,phase)
  }
})

test('Mutation cannot redirect an existing plan, injected labels never override the shape contract',()=>{
  const raw={id:'firebird',points:[[-1,-1]],on:'rest',field:'unknown'}
  const shape=loadShape(raw)
  raw.points[0][0]=1
  raw.points.push([1,1])
  assert.deepEqual(shape.points,[[-1,-1]])
  assert.equal(shape.field,'points')
  assert.equal(shape.on,'custom')
  const plan=sentence('Fly',92,32,{shape}),frame=flight(plan,.2)
  assert.ok(formation(plan).every(p=>p.x<30&&p.y<5))
  for(const edit of [()=>{shape.points[0][1]=0},()=>{plan[0].g='!'},()=>{plan.length=0},
    ()=>{frame[1].x=-1},()=>{frame[1].velocity.y=Infinity},()=>{formation(plan)[0].q=NaN}]){
    assert.throws(edit,TypeError)
  }
  assert.equal(join(flight(plan,1)),'Fly')
  assert.throws(()=>flight(plan.map(m=>({...m,tx:Infinity})),.5),/original sentence/)
  assert.throws(()=>formation([]),/original sentence/)
})

test('Invalid shape and grid mutations are rejected before geometry is allocated',()=>{
  const base={id:'shape',points:[[0,0]]}
  let invoked=false
  const getter=Object.defineProperty({id:'x'},'points',{get(){invoked=true;return [[0,0]]}})
  for(const input of [null,{},getter,Object.create(base),{...base,id:'<img>'},{...base,id:['bird']},
    {...base,id:'a'.repeat(33)},{...base,points:[]},{...base,points:Array(2)},{...base,points:[Array(2)]},
    {...base,points:[[1,0,1]]},{...base,points:[[1.01,0]]},{...base,points:[['0',0]]},
    {...base,points:[[0,NaN]]},{...base,points:[[Infinity,0]]},{...base,points:Array(2049).fill([0,0])}]){
    assert.throws(()=>loadShape(input))
  }
  assert.equal(invoked,false)
  for(const args of [[null,3,2],['x'.repeat(481),3,2],['a',1,1],['x',2,0],['x',4.2,2],
    ['x',361,100],['x',Number.MAX_VALUE,2],['x',2,1,{seed:-1}],['x',2,1,{seed:NaN}]]){
    assert.throws(()=>sentence(...args))
  }
  for(const v of [Infinity,-1,2,null,NaN,'1'])assert.equal(progress(v),null)
  assert.equal(progress(.72),72)
})
