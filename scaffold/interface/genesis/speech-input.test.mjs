// Synthetic PCM through the desk's draft path, without a microphone or an engine.
import assert from 'node:assert/strict'
import test from 'node:test'
import {attachSpeech} from './speech-input.mjs'

function desk(t, reply) {
  const elements={command:new EventTarget(), go:{before(){}}, response:{}}
  const field=elements.command
  field.value=''
  field.focus=()=>{ field.focused=true }
  const doc=Object.assign(new EventTarget(),{
    getElementById:id=>elements[id],
    createElement:()=>({append(){},setAttribute(){}}),
  })
  class Decoder {
    async decodeAudioData(){return {duration:.5}}
    createBufferSource(){return {connect(){},start(){}}}
    async startRendering(){return {getChannelData:()=>new Float32Array(8000)}}
  }
  for(const [key,value] of Object.entries({window:new EventTarget(), document:doc, OfflineAudioContext:Decoder})){
    const old=Object.getOwnPropertyDescriptor(globalThis,key)
    Object.defineProperty(globalThis,key,{configurable:true,value})
    t.after(()=>old?Object.defineProperty(globalThis,key,old):delete globalThis[key])
  }
  const events=[]
  let change
  const speech=attachSpeech({
    isLive:()=>true, onProfileChange:fn=>{change=fn},
    health:async()=>({speech_input:{ready:true,generation:'7.8.9'}}),
    async voiceDraft(wav,generation){
      assert.equal(wav.length,16044)
      assert.equal(generation,'7.8.9')
      return reply()
    },
    async stopNow(){events.push('stop')},
  },{
    runIntent:(...args)=>events.push(['plan',...args]),
    close:()=>events.push('close'), reset:()=>events.push('reset'),
  })
  return {field,response:elements.response,events,change,
    record:()=>speech.fromFile(new Blob(['synthetic']))}
}

test('An uncertain draft closes any old review and waits for an edit or Enter',async t=>{
  const draft='Make a game with a red rose'
  const d=desk(t,()=>({text:draft, review_before_plan:true}))
  await d.record()
  assert.deepEqual(d.events,['close'])
  assert.equal(d.field.value,draft)
  assert.equal(d.field.focused,true)
  assert.match(d.response.textContent,/Enter/)
  d.change()
  assert.equal(d.field.value,'')
  assert.doesNotMatch(d.response.textContent,/rose/)
})

test('A clear draft prepares one private plan and never approves it',async t=>{
  const draft='Make a short movie of a red rose'
  const d=desk(t,()=>({text:draft}))
  await d.record()
  assert.deepEqual(d.events,['close',['plan',draft,'speech']])
  assert.equal(d.field.value,draft)
})

test('A profile switch discards the late transcription',async t=>{
  const d=desk(t,()=>{d.change();return {text:'private',review_before_plan:true}})
  await d.record()
  assert.deepEqual(d.events,[])
  assert.equal(d.field.value,'')
  assert.equal(d.response.textContent,'Ready.')
})

test('A spoken stop keeps priority even on an uncertain draft',async t=>{
  const d=desk(t,()=>({text:'Stop.',review_before_plan:true}))
  await d.record()
  assert.deepEqual(d.events,['reset','stop'])
  assert.equal(d.response.textContent,'Stopped.')
})
