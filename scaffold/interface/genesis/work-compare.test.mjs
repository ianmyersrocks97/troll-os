import {test} from 'node:test'
import assert from 'node:assert/strict'
import {byteLimit,decodeCopy,compareCopies,resolveCopies,reviewedEdit} from './work-compare.mjs'
import {limit,readDrafts} from './work-model.mjs'

const apply=(plan,choices=[])=>reviewedEdit(plan,choices,plan.mine)
const choices=(plan,key)=>plan.groups.map(()=>key)
const bytes=s=>new TextEncoder().encode(s)

test('three-way comparison preserves separate edits within one line and marks only incoming words',()=>{
  const plan=compareCopies('Meet Ana at 7 near Gate A','Meet Jo at 7 near Gate B','Meet Ana at 8 near Gate A')
  const {next,ranges}=apply(plan)
  assert.equal(next,'Meet Jo at 8 near Gate B')
  assert.deepEqual(ranges.map(([i,j])=>next.slice(i,j)),['8'])
  assert.equal(resolveCopies(plan).pending,0)
  assert.equal(plan.groups.find(g=>g.kind==='file').column,13)
  assert.equal(apply(compareCopies('cat','CAT','cat.')).next,'CAT.')
  assert.equal(apply(compareCopies('Line 1\nLine 2','First 1\nLine 2','Line 1\nSecond 2')).next,'First 1\nSecond 2')
})

test('overlapping edits stay in the draft until every conflict is decided and stale comparisons cannot apply',()=>{
  const plan=compareCopies('Fee 100 meals today','Fee 150 meals tomorrow','Fee 200 meals Friday')
  assert.equal(resolveCopies(plan).next,plan.mine)
  assert.equal(resolveCopies(plan).pending,2)
  assert.throws(()=>apply(plan),/every conflict/)
  assert.throws(()=>apply(plan,['file','other']),/every conflict/)
  assert.equal(apply(plan,['mine','file']).next,'Fee 150 meals Friday')
  assert.equal(apply(plan,['file','mine']).next,'Fee 200 meals tomorrow')
  assert.throws(()=>reviewedEdit(plan,['file','mine'],'subsequent hand edit'),/Compare again/)
})

test('simultaneous insertion, overlapping removal and identical edits are explicit',()=>{
  for(const args of [['','A','B'],['hello','hello!','hello?'],['abc def ghi','abc ghi','abc XXX ghi'],
    ['a b c','a','a b z'],['123','124',''],['a','','a!'],['a','!a',''],
    ['A B C','A C','A new B C'],['A B C','A C','A B new C']]){
    const plan=compareCopies(...args)
    assert.ok(resolveCopies(plan).pending)
    assert.equal(apply(plan,choices(plan,'mine')).next,args[1])
    assert.equal(apply(plan,choices(plan,'file')).next,args[2])
  }
  const duplicate=compareCopies('hello','hello!','hello!')
  assert.equal(duplicate.groups[0].kind,'same')
  assert.equal(apply(duplicate).next,'hello!')
  assert.deepEqual(apply(duplicate).ranges,[])
  assert.equal(apply(compareCopies('delete','delete','')).next,'')
})

test('UTF-8 decoder accepts BOM, multilingual text and Windows line endings, rejects binary and malformed data',()=>{
  assert.equal(decodeCopy(bytes('\ufeff🚢\r\n東京\rCafé\n')),'🚢\n東京\nCafé\n')
  const wide='海'.repeat(limit)
  assert.equal(decodeCopy(bytes(wide)),wide)
  assert.throws(()=>decodeCopy(bytes(wide+'A')),/too large/)
  assert.throws(()=>decodeCopy(new Uint8Array(byteLimit+1)),/too large/)
  assert.throws(()=>decodeCopy(new Uint8Array([0x66,0xc0,0xa0])),/UTF-8/)
  assert.throws(()=>decodeCopy(bytes('text\0binary')),/null/)
  assert.throws(()=>compareCopies('','\ud800',''),/UTF-8/)
  const plan=compareCopies('👩🏽‍🔬 e\u0301','👩🏽‍🔬 A','🌱 e\u0301')
  assert.equal(apply(plan).next,'🌱 A')
})

test('large rewrites remain bounded and require whole-document review when both sides changed',()=>{
  const plan=compareCopies('A '.repeat(8000),'B '.repeat(8000),'C '.repeat(8000))
  assert.equal(plan.whole,true)
  assert.equal(plan.groups.length,1)
  assert.throws(()=>apply(plan),/every conflict/)
  assert.equal(apply(plan,['mine']).next,plan.mine)
  const clip=compareCopies('A B','x'.repeat(18000)+' B','A '+'y'.repeat(18000))
  assert.throws(()=>apply(clip),/too large/)
})

test('repeated words, punctuation and Unicode reconstruct both exact sides for deterministic variations',()=>{
  let seed=51
  const pick=n=>(seed=(Math.imul(seed,1664525)+1013904223)>>>0)%n
  const units=['😀','a','b','c',' ','\n','é',',','実','🔮','!']
  function text(){return Array.from({length:pick(24)},()=>units[pick(units.length)]).join('')}
  function rebuild(plan,side){
    let next='',at=0
    for(const g of plan.groups){
      assert.ok(g.start>=at)
      next+=plan.base.slice(at,g.start)+g[side]
      at=g.end
    }
    return next+plan.base.slice(at)
  }
  for(let i=0;i<240;i++){
    const base=text(),mine=text(),file=text()
    const plan=compareCopies(base,mine,file)
    assert.equal(rebuild(plan,'mine'),mine)
    assert.equal(rebuild(plan,'file'),file)
    assert.equal(apply(compareCopies(base,base,file)).next,file)
    assert.equal(apply(compareCopies(base,mine,base)).next,mine)
    assert.equal(apply(compareCopies(base,mine,mine)).next,mine)
  }
})

test('legacy Notes and explicit tab saves load without source or comparison history',()=>{
  assert.deepEqual(readDrafts('"old note"'),{notes:'old note'})
  const copy={notes:'one',game:'two',card:'three'}
  assert.deepEqual(readDrafts(JSON.stringify({format:'work-drafts-v1',...copy,base:'sensitive'})),copy)
  for(const bad of [null,42,[],{game:'new'},{format:'work-drafts-v1',game:1},{format:'work-drafts-v1',notes:'X'.repeat(limit+1)}])
    assert.throws(()=>readDrafts(JSON.stringify(bad)))
})
