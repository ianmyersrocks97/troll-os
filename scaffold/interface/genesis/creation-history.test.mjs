import test from 'node:test'
import assert from 'node:assert/strict'
import {changes,personalVersions,roseVariant} from './creation-history.mjs'

const rose={version:1,action:'rose',params:{petal_count:21,petal_color:'#2040C8'}}
const task=(id,created,parent_task_id,other={})=>({
  id,created,parent_task_id,recipe:rose,kind:'intent',state:'done',
  profile_id:'owner',outputs:[{name:'rose.glb'}],...other
})

test('Rose remakes keep just the design controls. Only film gets a duration',()=>{
  const film=roseVariant(rose,'film')
  assert.deepEqual(film,{...rose,action:'film',params:{...rose.params,seconds:5}})
  film.params.seconds=8
  assert.equal(roseVariant(film,'film').params.seconds,8)
  for(const action of ['game','illustration','rose']){
    assert.deepEqual(roseVariant(film,action),{...rose,action})
  }
  assert.throws(()=>roseVariant(rose,'engine'))
  assert.throws(()=>roseVariant({...rose,action:'circle_slot'},'rose'))
  assert.equal(rose.params.seconds,undefined)
})

test('Only connected, successful, same-profile personal versions are visible',()=>{
  const start=task('a',1),left=task('b',2,'a'),right=task('c',3,'a')
  const tasks=[right,left,start,task('d',4,'c'),task('other',6),task('private',7,'b',{profile_id:'next'}),
    task('shared',8,'a',{circle_use_id:'ticket'}),task('cancelled',9,'a',{state:'cancelled'}),
    task('photo',10,'a',{kind:'photo'}),task('empty',11,'a',{outputs:[]}),task('unrelated',12,'private')]
  assert.deepEqual(personalVersions(left,tasks).map(t=>t.id),['a','b','c','d'])
  assert.deepEqual(personalVersions(start,[]),[])
  assert.deepEqual(personalVersions(left,[start]),[])
  assert.deepEqual(personalVersions({...left,circle_use_id:'ticket'},tasks),[])
  const cycle=task('a',1,'b')
  assert.deepEqual(personalVersions(cycle,[cycle,left]),[cycle,left])
})

test('Comparison shows actual changes and never copies a free text field',()=>{
  const next=roseVariant(rose,'illustration')
  next.params.petal_count=28
  next.params.petal_color='#112233'
  next.params.prompt='private'
  assert.deepEqual(changes(rose,next),['3D model → Illustration','Color #2040C8 → #112233','Petals 21 → 28'])
  assert.deepEqual(changes(rose,rose),[])
})
