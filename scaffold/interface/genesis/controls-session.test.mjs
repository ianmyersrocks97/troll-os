// Real places and client with a minimal inert document. No browser, speech, network or storage.
import test from 'node:test'
import assert from 'node:assert/strict'
import {createCoordinatorClient} from './coordinator-client.mjs'

// work.mjs normally receives bundle-time Notes fixtures. This test never opens Notes.
globalThis.__NOTES__={schema:'g1-notes-view-v1',truth:'verified-fixture',model_calls:0,pairs:[]}
const {places}=await import('./places.mjs')
delete globalThis.__NOTES__

function docStub(){
  const ids = new Map(), labels = new Map()
  function createElement(tag){
    let text = ''
    const e = {
      tagName:tag.toUpperCase(),nodeType:1,value:'',disabled:false,dataset:{},style:{},children:[],
      set id(value){ids.set(value,this)},setAttribute(key,value){if(key==='aria-label')labels.set(value,this)},
      addEventListener(){},removeEventListener(){},querySelector(){return null},querySelectorAll(){return []},
      getContext(){return null},pause(){},load(){},replaceChildren(...items){this.children=[];text='';this.append(...items)},
      add(item){this.append(item)},classList:{add(){},remove(){},toggle(){}},
      append(...items){this.children.push(...items)},
      set textContent(value){this.children=[];text=value},
      get textContent(){return text+this.children.map(n=>typeof n==='string'?n:n?.textContent??'').join('')},
    }
    return e
  }
  ids.set('notice',createElement('div'))
  return {ids,labels,createElement,getElementById:id=>ids.get(id),querySelector:()=>null}
}

function pause(){
  let resolve
  const promise = new Promise(ok=>{resolve=ok})
  return {promise,resolve}
}
const tick = () => new Promise(ok=>setImmediate(ok))

test('Controls bind visible review to profile and STOP and discard late data', async t=>{
  const prior=globalThis.document
  const doc=docStub()
  const option=globalThis.Option
  globalThis.Option=class {constructor(title,value){this.textContent=title;this.value=value}}
  t.after(()=>{if(option)globalThis.Option=option;else delete globalThis.Option})
  globalThis.document=doc
  t.after(()=>{if(prior)globalThis.document=prior;else delete globalThis.document})
  const requests=[],generation={profile_generation:3,stop_generation:7}
  let active=null, delayed=null, exported=null
  const client=createCoordinatorClient({
    doc:{querySelector:s=>s==='meta[name="hg-coordinator"]'?{getAttribute:()=>JSON.stringify({
      token:'controls-test',baseUrl:'http://127.0.0.1:8765',
    })}:null},
    loc:{protocol:'http:',hostname:'127.0.0.1'},
    fetchImpl:async (url,init)=>{
      assert.equal(init.cache,'no-store')
      assert.equal(init.headers['X-HG-Token'],'controls-test')
      const path=new URL(url).pathname, body=init.body && JSON.parse(init.body)
      let reply={}
      if(path==='/api/snapshot'){
        reply={...generation,active_intent:active}
        if(delayed)await delayed.promise
      }else if(path==='/api/rank')reply={rank:'Initiate'}
      else if(path==='/api/voice/status'){
        assert.equal(init.method,'GET')
        reply={mic_off:true}
      }
      else{
        requests.push({path,body})
        if(path==='/api/harmonia/intent'){
          active={...body,id:4};reply={intent:active}
        }else if(path==='/api/harmonia/intent/close')active=null
        else if(path==='/api/system/graceful-exit'){
          if(exported)await exported.promise
          reply={dest:'private export folder'}
        }
      }
      return {ok:true,json:async()=>reply}
    },
  })
  const panels=places({coordinator:client,state:{page:'controls'},recordings:[],refresh(){},navigate(){},
                       home(){},signal(){},engine:{},library:{}})
  const root=panels.show('controls'),id=k=>doc.ids.get(k),field=k=>doc.labels.get(k)
  const exit=field('Graceful exit confirmation'),intent=field('Current intent'),done=field('Done condition')
  assert.match(root.map(n=>n.textContent).join(' '),/unencrypted backup of all local profiles.*notes/)
  assert.ok(exit.disabled && intent.disabled)
  await tick()
  assert.ok(!exit.disabled && !intent.disabled)
  intent.value='silver';done.value='ready'
  await id('harmoniaPinIntent').onclick()
  await tick()
  assert.deepEqual(requests.at(-1),{path:'/api/harmonia/intent',body:{intent:'silver',done_when:'ready',...generation}})
  assert.match(id('harmoniaIntentStatus').textContent,/silver/)
  await id('harmoniaCloseIntent').onclick()
  await tick()
  assert.deepEqual(requests.at(-1),{path:'/api/harmonia/intent/close',body:{id:4,outcome:'done',...generation}})
  exit.value='export all';exit.oninput()
  assert.equal(id('hgGracefulExit').disabled,true)
  exit.value='export my data';exit.oninput()
  assert.equal(id('hgGracefulExit').disabled,false)
  exported=pause()
  const pending=id('hgGracefulExit').onclick()
  assert.deepEqual(requests.at(-1).body,{...generation,confirm_t2:true,readback_phrase:'export my data',
                                         data_class:'P0',reason:'user_graceful_exit'})
  panels.resetPrivate('stop')
  exported.resolve();await pending
  assert.equal(id('hgExitOut').textContent,'')
  assert.ok(exit.disabled && intent.disabled && done.disabled)
  assert.equal(exit.value+intent.value+done.value,'')
  assert.equal(id('harmoniaCloseIntent').disabled,true)
  active={id:5,intent:'private stale note'}
  delayed=pause()
  panels.show('controls')
  panels.resetPrivate('profile')
  delayed.resolve();await tick()
  assert.doesNotMatch(id('harmoniaIntentStatus').textContent,/private stale note/)
  assert.ok(field('Graceful exit confirmation').disabled)
  assert.deepEqual(requests.map(r=>r.path),['/api/harmonia/intent','/api/harmonia/intent/close','/api/system/graceful-exit'])

  // A later, freshly reviewed export still works and is cleared on leaving the panel.
  delayed=null;exported=null;active=null
  generation.profile_generation++
  generation.stop_generation++
  panels.show('controls');await tick()
  const fresh=field('Graceful exit confirmation')
  fresh.value='export my data';fresh.oninput()
  await id('hgGracefulExit').onclick()
  assert.match(id('hgExitOut').textContent,/private export folder/)
  assert.equal(requests.at(-1).body.profile_generation,generation.profile_generation)
  assert.equal(requests.at(-1).body.stop_generation,generation.stop_generation)
  panels.leave()
  assert.equal(id('hgExitOut').textContent,'')
})
