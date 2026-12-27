// Charter: 3B offline / M2 auth / §5 loopback SSE contract.
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {createCoordinatorClient, readCoordinatorMeta} from './coordinator-client.mjs'

const makeDoc = metaContent => ({
  querySelector(sel) {
    if (sel !== 'meta[name="hg-coordinator"]' || metaContent == null) return null
    return {getAttribute: k => (k === 'content' ? metaContent : null)}
  },
})

test('file:// and non-loopback origins stay strictly dormant with zero network calls', async () => {
  const boomFetch = () => { throw Error('fetch must not be called when offline') }
  const offline = createCoordinatorClient({
    doc: makeDoc(JSON.stringify({baseUrl: 'http://127.0.0.1:8765', token: 'secret'})),
    loc: {protocol: 'file:', hostname: ''},
    fetchImpl: boomFetch,
  })
  assert.equal(offline.isLive(), false)
  assert.equal(offline.baseUrl, null)
  const stop = offline.connectEvents(() => { throw Error('unreachable') })
  stop()
  await assert.rejects(() => offline.health(), /Offline mode/)

  for (const loc of [
    {protocol: 'https:', hostname: '127.0.0.1'},
    {protocol: 'http:', hostname: '10.0.0.5'},
    {protocol: 'http:', hostname: 'example.com'},
  ]) {
    assert.equal(readCoordinatorMeta(makeDoc(JSON.stringify({baseUrl: 'http://127.0.0.1:8765', token: 'abc'})), loc), null)
  }
  // Reject non-loopback meta baseUrl even on loopback page
  assert.equal(
    readCoordinatorMeta(makeDoc(JSON.stringify({baseUrl: 'http://evil.example:8765', token: 'abc'})), {protocol: 'http:', hostname: '127.0.0.1'}),
    null,
  )
})

test('Live loopback client sends X-HG-Token in headers, uploads base64, and parses SSE stream', async () => {
  const seen = []
  const fakeFetch = async (url, init = {}) => {
    seen.push({url, init})
    if (url.endsWith('/api/events')) {
      const enc = new TextEncoder()
      const stream = new ReadableStream({
        start(ctrl) {
          ctrl.enqueue(enc.encode('data: {"type":"ready"}\n\n: keepalive\n\n'))
          ctrl.enqueue(enc.encode('data: {"type":"task","task":{"id":"t1"}}\n\n'))
          ctrl.close()
        },
      })
      return {ok: true, status: 200, body: stream}
    }
    return {
      ok: true,
      status: 200,
      headers: {get: () => 'application/json'},
      json: async () => ({ok: true, received: init.body ? JSON.parse(init.body) : null}),
    }
  }

  const client = createCoordinatorClient({
    doc: makeDoc(JSON.stringify({baseUrl: 'http://127.0.0.1:9123/ignored', token: 'tok-xyz'})),
    loc: {protocol: 'http:', hostname: '127.0.0.1'},
    fetchImpl: fakeFetch,
  })
  assert.equal(client.isLive(), true)
  assert.equal(client.baseUrl, 'http://127.0.0.1:9123')

  const h = await client.health()
  assert.equal(h.ok, true)
  assert.equal(seen[0].init.headers['X-HG-Token'], 'tok-xyz')
  assert.equal(seen[0].url, 'http://127.0.0.1:9123/api/health')

  const up = await client.uploadFile('t1', 'sample.png', new Uint8Array([1, 2, 3, 4]))
  assert.equal(up.received.data_b64, 'AQIDBA==')
  const blobRun = await client.runTile('tile-1', [new Blob([new Uint8Array([1, 2, 3, 4])], {type: 'image/png'})], 'Tile Blob test')
  assert.equal(blobRun.received.files[0].data_b64, 'AQIDBA==')
  assert.equal(Object.hasOwn(blobRun.received, 'params'), false)
  const saved = {fit: 'long', size: 800, format: 'jpeg', quality: 0.86, enlarge: false, crop: null}
  const tile = await client.saveTile('t1', 'Review image', [], saved)
  assert.deepEqual(tile.received, {name: 'Review image', editable: [], expected_params: saved})
  const preview = {...saved, size: 320, format: 'png'}
  const rerun = await client.runTile('tile-2', [{name: 'preview.jpg', bytes: new Uint8Array([1, 2, 3])}], 'Review image', preview)
  assert.deepEqual(rerun.received.params, preview)
  assert.equal(seen.at(-1).url, 'http://127.0.0.1:9123/api/tiles/tile-2/run')
  await client.stopNow()
  assert.equal(seen.at(-1).url, 'http://127.0.0.1:9123/api/stop')

  const events = []
  const close = client.connectEvents(ev => events.push(ev))
  await new Promise(r => setTimeout(r, 25))
  close()
  assert.equal(events.length, 2)
  assert.equal(events[0].type, 'ready')
  assert.equal(events[1].task.id, 't1')
  assert.equal(seen.find(s => s.url.endsWith('/api/events')).init.headers['X-HG-Token'], 'tok-xyz')
})

test('Focus 17: every contract client name sends its method and path; onProfileChange fires after profile changes', async () => {
  const {readFileSync} = await import('node:fs')
  const contract = JSON.parse(readFileSync(new URL('./fixtures/focus17-contract.json', import.meta.url), 'utf8'))
  const seen = []
  const fakeFetch = async (url, init = {}) => {
    seen.push({url, init})
    return {ok: true, status: 200, json: async () => ({ok: true})}
  }
  const client = createCoordinatorClient({
    doc: makeDoc(JSON.stringify({baseUrl: 'http://127.0.0.1:9123', token: 'tok-f17'})),
    loc: {protocol: 'http:', hostname: '127.0.0.1'},
    fetchImpl: fakeFetch,
  })
  const names = []
  for (const [key, spec] of Object.entries(contract.routes)) {
    const [method, path] = key.split(' ')
    names.push(spec.client)
    assert.equal(typeof client[spec.client], 'function', spec.client)
    seen.length = 0
    let want = 'http://127.0.0.1:9123' + path
    if (spec.path) {
      await client[spec.client]('a b/c')
      want = want.replace('{course_id}', encodeURIComponent('a b/c'))
    } else if (spec.query) {
      await client[spec.client]('m&x=1')
      want += '?deck=' + encodeURIComponent('m&x=1')
    } else if (method === 'POST') {
      await client[spec.client]({probe: 1})
    } else {
      await client[spec.client]()
    }
    assert.equal(seen.length, 1, spec.client)
    assert.equal(seen[0].url, want, spec.client)
    assert.equal(seen[0].init.method, method, spec.client)
    assert.equal(seen[0].init.headers['X-HG-Token'], 'tok-f17')
    if (method === 'GET') assert.equal(seen[0].init.body, undefined, spec.client)
    else assert.deepEqual(JSON.parse(seen[0].init.body), {probe: 1}, spec.client)
    if (method === 'POST') {  // POST bodies default to {}
      seen.length = 0
      await client[spec.client]()
      assert.deepEqual(JSON.parse(seen[0].init.body), {}, spec.client)
    }
  }
  assert.equal(names.filter(n => n.startsWith('f17')).length, 15)
  assert.equal(new Set(names).size, 17)

  const heard = []
  const off = client.onProfileChange(r => heard.push(r))
  client.onProfileChange(() => { throw Error('a bad listener never breaks the call') })
  await client.profileSwitch({profile_id: 'p_1'})
  await client.guestEnter()
  await client.guestExit()
  assert.deepEqual(heard, ['profile', 'guest', 'guest'])
  await client.profilesList()
  assert.deepEqual(heard, ['profile', 'guest', 'guest'])
  off()
  await client.profileSwitch({profile_id: 'p_1'})
  assert.equal(heard.length, 3)

  const failing = createCoordinatorClient({
    doc: makeDoc(JSON.stringify({baseUrl: 'http://127.0.0.1:9123', token: 'tok-f17'})),
    loc: {protocol: 'http:', hostname: '127.0.0.1'},
    fetchImpl: async () => ({ok: false, status: 409, json: async () => ({detail: 'no'})}),
  })
  const none = []
  failing.onProfileChange(r => none.push(r))
  await assert.rejects(() => failing.profileSwitch({profile_id: 'p_1'}))
  await assert.rejects(() => failing.guestEnter())
  assert.deepEqual(none, [])
})

test('audio output uses a scoped endpoint and checks bytes before returning audio',async()=>{
  const valid='ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad'
  let digest=valid
  const c=createCoordinatorClient({
    doc:makeDoc(JSON.stringify({baseUrl:'http://127.0.0.1:8765',token:'test-token'})),
    loc:{protocol:'http:',hostname:'127.0.0.1'},
    fetchImpl:async (url,init)=>{
      assert.equal(init.cache,'no-store')
      assert.equal(init.headers['X-HG-Token'],'test-token')
      assert.equal(new URL(url).pathname,'/api/audio/results/audio-1')
      return new Response('abc',{headers:{'content-type':'audio/ogg','content-length':'3','x-content-sha256':digest}})
    },
  })
  for(const invalid of [undefined,null,{},false,0,'','../audio-1']) {
    await assert.rejects(()=>c.audioOutput(invalid),/Invalid/)
  }
  assert.equal((await c.audioOutput('audio-1')).size,3)
  digest='0'.repeat(64)
  await assert.rejects(()=>c.audioOutput('audio-1'),/checksum/)
})

test('private tool inputs, settings and output use the authenticated no-store endpoints',async()=>{
  const seen=[]
  const c=createCoordinatorClient({
    doc:makeDoc(JSON.stringify({baseUrl:'http://127.0.0.1:8765',token:'test-token'})),
    loc:{protocol:'http:',hostname:'127.0.0.1'},
    fetchImpl:async (url,init)=>{
      const path=new URL(url).pathname
      seen.push([path,init])
      assert.equal(init.headers['X-HG-Token'],'test-token')
      assert.equal(init.cache,'no-store')
      if(path.endsWith('/output'))return new Response(new Uint8Array([17,23]),{headers:{'content-type':'image/png'}})
      if(path.endsWith('/catalog')){
        const offset=Number(new URL(url).searchParams.get('offset'))
        return Response.json({matching:401,items:[{operation:true,id:offset},{operation:false,id:'old'}]})
      }
      return Response.json({ok:true})
    },
  })
  const file={name:'slice.png',size:2,arrayBuffer:async()=>new Uint8Array([21,22]).buffer}
  await assert.rejects(()=>c.composeIntent('rotate',[{...file,size:0}]),/nonempty/)
  await assert.rejects(()=>c.composeIntent('rotate',[{...file,size:90}]),/file changed/)
  await assert.rejects(()=>c.composeIntent('rotate',[file],()=>false),/Request changed/)
  assert.equal(seen.length,0)
  await c.composeIntent('HIVE-242',[file],()=>true,{rotate:90})
  assert.deepEqual(JSON.parse(seen[0][1].body),{
    text:'HIVE-242',data_class:'P0',input_files:[{name:'slice.png',b64:'FRY='}],arguments:{rotate:90}})
  await c.composeIntent('HIVE-001',[],undefined,{expression:'1+2'})
  assert.equal(JSON.parse(seen[1][1].body).input_files,undefined)
  await c.intentJob('genie-id')
  assert.equal(seen.at(-1)[0],'/api/comp/intent/jobs/genie-id')
  const result=await c.intentOutput('genie-id')
  assert.equal(result.type,'image/png')
  assert.deepEqual([...result.bytes],[17,23])
  await c.cancelIntent('private/item')
  assert.equal(seen.at(-1)[0],'/api/tasks/private%2Fitem/revoke')
  assert.equal(seen.at(-1)[1].method,'POST')
  assert.deepEqual((await c.listLocalTools()).map(item=>item.id),[0,200,400])
})

test('kiosk reads four fixed catalog pages and shows engine descriptors only once',async()=>{
  const paths=[]
  const creator={engine:true,id:'image-engine',availability:'check_on_run',prompt:'Draw an apple'}
  const c=createCoordinatorClient({doc:makeDoc(''),loc:{protocol:'file:'},kioskTransport:{
    isLive:()=>true,
    req:async(path,{method,body})=>{
      assert.equal(method,'GET')
      assert.equal(body,undefined)
      paths.push(path)
      const start=+path.match(/offset=([0-9]+)/)[1]
      return {matching:620,creator_engines:start===0?[creator]:[],
        items:Array.from({length:Math.min(200,620-start)},(_,index)=>({operation:true,id:index+start+1}))}
    }
  }})
  assert.equal(c.baseUrl,'kiosk://native')
  const rows=await c.listLocalTools({withEngines:true})
  assert.deepEqual(paths,[0,200,400,600].map(n=>'/api/factory/catalog?offset='+n+'&limit=200'))
  assert.equal(rows.length,621)
  assert.equal(rows[619].id,620)
  assert.deepEqual(rows[620],creator)
  assert.equal((await c.listLocalTools()).length,620)
})

test('local picker preserves names on screen and confines unusual names to distinct job copies',async()=>{
  const posted=[]
  const c=createCoordinatorClient({
    doc:makeDoc(JSON.stringify({baseUrl:'http://127.0.0.1:8765',token:'testing'})),
    loc:{protocol:'http:',hostname:'127.0.0.1'},
    fetchImpl:async (url,init)=>{posted.push(JSON.parse(init.body));return Response.json({ok:true})},
  })
  const file=(name,byte)=>({name,size:1,arrayBuffer:async()=>Uint8Array.of(byte).buffer})
  const spec=file('Battle Pass, Pack & Promotion System Spec (1) (1).md',1)
  for(const name of ['.hidden.md','../draft.md','a/b.md','x\\a.md','a:secret.md','con.md','bad\u202efile.md','x\n.txt']){
    await assert.rejects(c.composeIntent('test',[file(name,0)]),/distinct/)
  }
  await assert.rejects(c.composeIntent('test',[spec,{...spec}]),/distinct/)
  assert.equal(posted.length,0)
  await c.composeIntent('compare these documents',[spec,file('Selection-1.MD',2),file('Plan #2.md',3)])
  assert.deepEqual(posted[0].input_files,[
    {name:'selection-2.md',b64:'AQ=='},{name:'Selection-1.MD',b64:'Ag=='},{name:'selection-3.md',b64:'Aw=='},
  ])
  assert.ok(spec.name.includes('&') && !JSON.stringify(posted).includes('Promotion'))
})

test('Circle tools require fresh, stable inputs and only send the selected version and ticket',async()=>{
  const posted=[]
  const c=createCoordinatorClient({
    doc:makeDoc(JSON.stringify({baseUrl:'http://127.0.0.1:8765',token:'test-token'})),
    loc:{protocol:'http:',hostname:'127.0.0.1'},
    fetchImpl:async(url,init)=>{
      assert.equal(init.cache,'no-store')
      posted.push([new URL(url).pathname,JSON.parse(init.body)])
      return Response.json({ok:true})
    }
  })
  const recipe={version:1,action:'circle_slot',params:{key:'HIVE-242',options:{rotate:-90}}}
  const ticket='a'.repeat(32)
  let current=true
  const file={name:'my.png',size:2,arrayBuffer:async()=>new Uint8Array([21,22]).buffer}
  const options={circle_use_id:ticket,input_files:[file]}
  await assert.rejects(c.planRecipe(recipe),/Circles/)
  await assert.rejects(c.planRecipe(recipe,{...options,input_files:[]}),/nonempty/)
  const changed={...file,arrayBuffer:async()=>{current=false;return await file.arrayBuffer()}}
  await assert.rejects(c.planRecipe(recipe,{...options,input_files:[changed]},()=>current),/Request changed/)
  assert.deepEqual(posted,[])
  await c.planRecipe(recipe,{...options,text:'ignored',arguments:{rotate:42}})
  assert.deepEqual(posted, [['/api/comp/intent/compose',{recipe,circle_use_id:ticket,input_files:[{name:'my.png',b64:'FRY='}]}]])
  await assert.rejects(c.planRecipe({...recipe,action:'rose'},options),/does not take files/)
  assert.equal(posted.length,1)
})

test('a personal remake keeps its parent ID, and a capture alias keeps the permission signal',async()=>{
  const posted=[]
  const c=createCoordinatorClient({
    doc:makeDoc(JSON.stringify({baseUrl:'http://127.0.0.1:8765',token:'test-token'})),
    loc:{protocol:'http:',hostname:'127.0.0.1'},
    fetchImpl:async(url,init)=>{posted.push(JSON.parse(init.body));return Response.json({ok:true})}
  })
  const recipe={version:1,action:'rose',params:{petal_count:24,petal_color:'#CC3020'}}
  const parent_task_id='genie-'+'b'.repeat(32)
  await c.planRecipe(recipe,{parent_task_id,text:'ignored'})
  assert.deepEqual(posted,[{recipe,parent_task_id}])
  await assert.rejects(c.planRecipe(recipe,{parent_task_id,circle_use_id:'other'}),/Circles/)
  const selection = (...names) => names.map(name => ({name,size:1,arrayBuffer:async()=>new Uint8Array([65]).buffer}))
  for (const [first, second] of [['ſcreen grab #1.png','screen grab #1.png'],['Straße #1.png','strasse #1.png'],
    ['ẞ.txt','SS.txt'],['ΣΟΣ.png','σοσ.PNG']]) {
    await assert.rejects(c.composeIntent('Read text',selection(first,second)),/distinct/)
  }
  await c.composeIntent('Read text',selection('ſcreenshot-1.png','Screen Grab #99.png'))
  assert.equal(posted.at(-1).input_files[1].name,'screenshot-2.png')
  await c.composeIntent('Read text',selection('ſelection-1.png','a #1.png'))
  assert.equal(posted.at(-1).input_files[1].name,'selection-2.png')
  await c.composeIntent('Read text',selection('ı.png','i.png'))
  assert.equal(posted.at(-1).input_files.length,2)
  for (const name of ['Screen Grab #99.png','ſcreen Shot #8.png','Wİndow Capture #1.jpg','Wındow-Capture #3.png']) {
    await c.composeIntent('Read text',[{name,size:1,arrayBuffer:async()=>new Uint8Array([65]).buffer}])
    assert.equal(posted.at(-1).input_files[0].name,'screenshot-1.'+name.split('.').pop())
  }
})
