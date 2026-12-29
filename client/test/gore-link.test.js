import test from 'node:test'
import assert from 'node:assert/strict'
import {createLink} from '../src/world/link.js'
import {createGoreFunction} from '../src/world/suite/gore-host.js'
import {pathToFileURL} from 'node:url'
import {join} from 'node:path'

const native = {event: 'gore_trigger', type: 'slice', position: [1, 2, 3], normal: [0, 1, 0], force: 5, source: 'haunt_ar'}
const outbound = {...native, source: 'troll_os'}
const packet = '{"type":"gore_subscribe","source":"troll_os"}'

test('a practice spot keeps its subscription across respawns and releases it when moved or stopped',async()=>{
  const THREE=await import(pathToFileURL(join(process.env.CITY_ROOT || 'D:/hive-work/city-pin-b42edd3',
    'node_modules/three/build/three.module.js')).href)
  const camera=new THREE.PerspectiveCamera(), sessions=[], sent=[]
  const factory=async()=>async options=>{
    const spot={options,spawns:[],disposed:0}
    sessions.push(spot)
    return {
      spawnDummy(args){spot.spawns.push(args);return {id:'test'}},
      setHands(){},dispose(){spot.disposed++}
    }
  }
  const host=createGoreFunction({THREE,camera,factory,ground:()=>0,transport:{send:msg=>sent.push(JSON.parse(msg))}})
  const spawn=()=>host.action('spawn')
  assert.equal(await spawn(),true)
  assert.equal(await spawn(),true)
  assert.equal(sessions.length,1)
  const first=sessions[0]
  assert.equal(first.spawns[1].replacePieces,true)
  first.options.sendEvent(outbound)
  assert.equal(sent.length,1)
  camera.position.x+=2
  await spawn()
  assert.equal(sessions.length,2)
  assert.equal(first.disposed,1)
  first.options.sendEvent(outbound)
  sessions[1].options.sendEvent(outbound)
  assert.deepEqual(sent.map(msg=>msg.position[0]),[1,-1])
  const pending=spawn()
  host.stop()
  assert.equal(await pending,false)
  sessions[1].options.sendEvent(outbound)
  assert.equal(sent.length,2)
  assert.equal(sessions[1].disposed,1)
  assert.equal(host.active,false)
})

test('clear during fragment preparation cannot republish a retired dummy',async()=>{
  const THREE=await import(pathToFileURL(join(process.env.CITY_ROOT || 'D:/hive-work/city-pin-b42edd3',
    'node_modules/three/build/three.module.js')).href)
  const camera=new THREE.PerspectiveCamera(),scene=new THREE.Scene(),sample={},updates=[]
  let release,disposed=0
  const factory=async()=>async()=>({
    spawnDummy({prepareFragments}){prepareFragments(sample);return {id:'loading'}},
    setHands(){},dispose(){disposed++}
  })
  const host=createGoreFunction({THREE,camera,scene,factory,ground:()=>0,changed:msg=>updates.push(msg),
    prepareScene(object,view){
      assert.equal(object,sample)
      assert.equal(view,camera)
      return new Promise(resolve=>{release=resolve})
    }})
  const pending=host.action('spawn')
  await new Promise(done=>setImmediate(done))
  assert.equal(host.status.busy,true)
  assert.equal(host.action('gib'),false)
  host.stop()
  release()
  assert.equal(await pending,false)
  assert.equal(host.status.busy,false)
  assert.equal(host.active,false)
  assert.equal(disposed,1)
  assert.equal(updates.includes('Ready'),false)
  assert.equal(updates.at(-1),'Off')
})

function harness(host = '127.0.0.1:8765', protocol = 'http:') {
  const sockets = [], readings = []
  class Socket {
    constructor(url) { this.url = url; this.readyState = 0; this.sent = []; sockets.push(this) }
    open() { this.readyState = 1; this.onopen?.() }
    close() { this.readyState = 3; this.onclose?.() }
    send(data) { this.sent.push(data) }
    receive(value) { this.onmessage?.({data: JSON.stringify(value)}) }
  }
  const doc = {querySelector: selector => selector.includes('hg-telemetry')
    ? {getAttribute: () => '{"token":"local-session-token"}'} : null}
  const link = createLink({WS: Socket, doc, location: {protocol, host},
    onOpen() {}, onData: msg => readings.push(msg), fetchImpl: async () => ({ok: true, json: () => ({token: 'refreshed-token'})})})
  return {link, sockets, readings}
}

test('gore transport opts in explicitly and keeps ordinary telemetry and room replies separate', async () => {
  const {link, sockets, readings} = harness(), [socket] = sockets, seen = []
  try {
    socket.open()
    assert.deepEqual(socket.sent, [])
    assert.equal(link.gore.send(JSON.stringify(outbound)), false)
    const off = link.gore.subscribe(value => seen.push(JSON.parse(value)))
    const offBad = link.gore.subscribe(() => { throw Error('local receiver error') })
    assert.deepEqual(socket.sent, [packet])
    assert.equal(link.gore.readyState, 1)
    for (const invalid of [{...native, extra: true}, {...native, normal: [0, 0, 0]}, {...native, force: 1025}]) socket.receive(invalid)
    const loaded = link.load()
    socket.receive(native)
    socket.receive({type: 'gore_subscription', active: true, source: 'troll_os'})
    socket.receive({type: 'telemetry', vram: 2})
    socket.receive({type: 'world', ok: true, state: null})
    assert.deepEqual(seen, [native])
    assert.deepEqual(readings, [{type: 'telemetry', vram: 2}])
    assert.deepEqual(await loaded, {type: 'world', ok: true, state: null})
    assert.equal(link.gore.send(JSON.stringify(native)), false)
    assert.equal(link.gore.send(' '.repeat(4096) + JSON.stringify(outbound)), false)
    assert.equal(link.gore.send(JSON.stringify(outbound)), true)
    assert.deepEqual(JSON.parse(socket.sent.at(-1)), outbound)
    off()
    assert.equal(link.gore.readyState, 1)
    offBad()
    offBad()
    assert.equal(socket.sent.at(-1), '{"type":"gore_unsubscribe"}')
    assert.equal(socket.sent.filter(value => value.includes('gore_unsubscribe')).length, 1)
    socket.receive(native)
    assert.equal(seen.length, 1)
  } finally { link.close() }
})

test('subscribers resume over the existing loopback link after reconnect', async t => {
  t.mock.timers.enable({apis: ['setTimeout']})
  const {link, sockets} = harness(), seen = []
  try {
    const off = link.gore.subscribe(value => seen.push(JSON.parse(value)))
    sockets[0].open()
    assert.deepEqual(sockets[0].sent, [packet])
    sockets[0].close()
    assert.equal(link.gore.send(JSON.stringify(outbound)), false)
    t.mock.timers.tick(1000)
    await new Promise(done => setImmediate(done))
    assert.match(sockets[1].url, /token=refreshed-token$/)
    sockets[1].open()
    assert.deepEqual(sockets[1].sent, [packet])
    sockets[1].receive(native)
    assert.deepEqual(seen, [native])
    off()
  } finally { link.close() }
})

test('file sessions and non-loopback telemetry never send or receive gore', () => {
  const file = harness('', 'file:'), remote = harness('example.test:8765')
  try {
    assert.deepEqual(file.sockets, [])
    let received = 0
    const count = () => received++
    file.link.gore.subscribe(count)
    assert.equal(file.link.gore.send(JSON.stringify(outbound)), false)
    const [socket] = remote.sockets
    remote.link.gore.subscribe(count)
    socket.open()
    socket.receive(native)
    assert.equal(remote.link.gore.send(JSON.stringify(outbound)), false)
    assert.deepEqual(socket.sent, [])
    assert.equal(received, 0)
  } finally { file.link.close(); remote.link.close() }
})
