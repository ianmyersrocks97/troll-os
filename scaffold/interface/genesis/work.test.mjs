import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {brief,checklist,demo,difference,editRule,limit,parseCard,review,toggleTask} from './work-model.mjs'
import {course,drawCourse,parseCourse,play,spawn} from './work-game.mjs'

const notes=JSON.parse(readFileSync(new URL('../../../receipts/g1-notes-view.json',import.meta.url)))
const marks=({next,ranges})=>ranges.map(([lo,hi])=>next.slice(lo,hi))

test('Build brief traces each fact to HIVE, without reinstating a deleted task',()=>{
  for(const pair of notes.pairs){
    const before=JSON.stringify(pair)
    const result=brief(pair)
    assert.equal(result,editRule('notes','my draft','brief',pair).next)
    assert.equal(result.match(/^- \[ \] /gm).length,2)
    for(const c of pair.compare.changes){
      const note=c.after||c.before
      assert.ok(result.includes(note.text+'\n  ['+c.id+'] '+note.file+' L'+note.line))
      assert.equal(result.includes('- [ ] '+note.text),Boolean(c.after))
    }
    assert.equal(JSON.stringify(pair),before)
  }
})

test('Edit ranges preserve Unicode and only highlight the first literal match',()=>{
  assert.deepEqual(difference('A🙂Z','A🙃Z'),[[1,3]])
  assert.deepEqual(difference('A🙃Z','AZ'),[])
  assert.deepEqual(difference('same','same'),[])
  const change=editRule('notes','café café','replace café -> cage')
  assert.equal(change.next,'cage café')
  assert.deepEqual(marks(change),['ge'])
  assert.deepEqual(editRule('notes','aaa','replace a -> aa').ranges,[[1,2]])
  assert.equal(editRule('notes','hello','title $$').next,'# $$\nhello')
  assert.equal(editRule('notes','# hello','title bye').next,'# bye')
  assert.equal(editRule('notes','abc','replace abc -> $&').next,'$&')
  assert.equal(editRule('notes','A\n','append B').next,'A\nB')
  assert.throws(()=>editRule('notes','A','replace a -> b'),/missing/)
})

test('Task ranges and counting agree for mixed existing checkboxes',()=>{
  const result=checklist('# Now\n🌐 Plan\n\n- [x] Complete\n* [ ] Task [x] tag\nNext')
  assert.deepEqual(marks(result),['- [ ] ','- [ ] '])
  assert.equal(review('notes',result.next),'5 lines with text · 1/4 tasks checked.')
  const toggled=toggleTask(result.next,1)
  assert.deepEqual(marks(toggled),['x'])
  assert.equal(review('notes',toggled.next),'5 lines with text · 2/4 tasks checked.')
  assert.equal(toggleTask(toggled.next,1).next,result.next)
  assert.throws(()=>toggleTask(result.next,2),/no longer a task/)
  assert.throws(()=>checklist(''),/one task/)
  assert.throws(()=>checklist(result.next),/already/)
})

test('Editor stays bounded and rejects commands outside its local vocabulary',()=>{
  assert.throws(()=>editRule('notes','a'.repeat(limit),'append b'),/32,000/)
  assert.throws(()=>checklist('a'.repeat(limit)),/too long/)
  assert.throws(()=>review('notes','x'.repeat(limit+1)),/32,000/)
  assert.throws(()=>editRule('notes','','send somewhere'),/local rules/)
  assert.throws(()=>editRule('card','','append hello'),/local rules/)
  assert.throws(()=>editRule('game','','brief'),/local rules/)
  assert.equal(editRule('game','','restore example').next,course)
  assert.equal(editRule('card','','restore example').next,demo)
})

test('Ticket is a fixed schema with a closed ink palette',()=>{
  const data=parseCard(demo)
  assert.equal(data.title,'Night ferry')
  for(const other of ['null','[]','{}','{invalid}',JSON.stringify({...data,url:'//example'}),
    demo.replace('gold','red'),demo.replace('gold','__proto__'),demo.replace('Night ferry',''),
    demo.replace('Night ferry','a'.repeat(65)),demo.replace('Night ferry','\\u202E')]){
    assert.throws(()=>parseCard(other))
  }
  const hostile='<img src=x onerror=alert(1)>'
  assert.equal(parseCard(JSON.stringify({...data,title:hostile})).title,hostile)
})

test('Lantern Crossing validates data and the supplied map is winnable',()=>{
  for(const text of ['x',course+'\n\n',course.replace('.','<'),course.replace('@','.'),course.replace('.','@'),
    course.replace('>','.'),course.replaceAll('*','.'),course.replace('#######','#.#####')]){
    assert.throws(()=>parseCourse(text))
  }
  const level=parseCourse(course)
  const start=spawn(level)
  let state=start
  for(const c of 'rrrjrrrrrjrrrrrjrrrrrrrrr')state=play(level,state,c==='r'?'right':'jump')
  assert.equal(state.won,true)
  assert.equal(state.held.length,level.stars)
  assert.ok(!drawCourse(level,state).includes('*'))
  assert.equal(play(level,state,'left'),state)
  assert.deepEqual(spawn(level),start)
  assert.equal(drawCourse(level,start).match(/\*/g).length,3)
})

test('Walking into spikes costs the collected lanterns but allows a retry',()=>{
  const level=parseCourse(course)
  let state=spawn(level)
  for(const key of ['right','right','right','jump','right','right'])state=play(level,state,key)
  assert.equal(state.held.length,1)
  for(let i=0;i<6;i++)state=play(level,state,'wait')
  state=play(level,state,'right')
  assert.equal(state.x,level.start.x)
  assert.equal(state.held.length,0)
  assert.match(state.note,/Back at the start/)
})
