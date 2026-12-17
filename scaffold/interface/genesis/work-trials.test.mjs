import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {createHash} from 'node:crypto'
import {checkedTrial} from './work-trials.mjs'

const views=JSON.parse(readFileSync(new URL('../../../receipts/g1_model_views.json',import.meta.url)))
const hashes=['70023e6f62f8068fcfdb727b12b0a7b625d82c543955fa5564170a3f5e52a937',
  'f75f17222665a4841f00ac64e35cb6b1313c9a4bea1bb1a8e7e143455392cdd5']
test('Compact views match both independently verified CPU trials',()=>{
  assert.equal(views.length,2)
  for(const [i,id] of ['harbor','orchard'].entries()){
    const row=checkedTrial(views,id)
    assert.equal(createHash('sha256').update(JSON.stringify(row)).digest('hex'),hashes[i])
    assert.equal(row.model_calls,i+1)
  }
})
test('No unverifiable, ambiguous, extra or active model results reach Work',()=>{
  for(const row of views){
    const check=rows=>checkedTrial(rows,row.fixture)
    assert.throws(()=>check([row,row]))
    assert.throws(()=>check([]))
    for(const [key,val] of Object.entries({schema:'changed',sequence:'',status:'WITHHELD',model_calls:3,
      notes_model_calls:1,verified_completions:0,refused_controls:0,activation:true,production_admission:'PASS',
      release_gate:'PASS',paid_usd:1,labels_per_completion:2,candidate_count:9,input_tokens:0,output_tokens:1e6}))
      assert.throws(()=>check([{...row,[key]:val}]))
  }
})
