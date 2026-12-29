import test from 'node:test'
import assert from 'node:assert/strict'
import {registerHooks} from 'node:module'
import {join} from 'node:path'
import {pathToFileURL} from 'node:url'
import {materials, resolveMaterial, protectedSurface} from '../../scaffold/interface/genesis/arena/ascii/semantic.mjs'
import {createStructure,surfaceBits} from '../../scaffold/interface/genesis/arena/ascii/structure.mjs'

// Match the sandbox's Three and GLTF bundle aliases without needing a renderer.
const three = join(process.env.CITY_ROOT || 'D:/hive-work/city-pin-b42edd3', 'node_modules/three')
const aliases = {
  'spatial-three': 'build/three.module.js',
  'spatial-loader': 'examples/jsm/loaders/GLTFLoader.js',
}
const loader = registerHooks({resolve(name, context, next) {
  const target = aliases[name]
  return next(target ? pathToFileURL(join(three, target)).href : name, context)
}})
const {createBase} = await import('../src/world/base.js')
const {createRoom} = await import('../src/world/room.js')
loader.deregister()

test('shared MRT bindings keep live per-source values and isolate renderer writes',async()=>{
  const T=await import(pathToFileURL(join(three,aliases['spatial-three'])).href)
  const scene=new T.Scene(),camera=new T.PerspectiveCamera()
  const geometry=new T.BoxGeometry()
  const a=new T.MeshStandardMaterial({color:0xff0000}),b=new T.MeshStandardMaterial({color:0x00ff00})
  const left=new T.Mesh(geometry,a),right=new T.Mesh(geometry,b)
  scene.add(left,right)
  const gl={COLOR_ATTACHMENT0:0,drawBuffers(){},clearBufferfv(){}}
  let target=null, bindings
  const renderer={autoClear:true,getContext:()=>gl,getRenderTarget:()=>target,
    setRenderTarget:t=>{target=t},getClearAlpha:()=>1,getClearColor(){},setClearColor(){},clear(){},
    render(){bindings=[left.material,right.material]}}
  const mrt=createStructure(T,renderer)
  try {
    mrt.capture(scene,camera,8,8)
    const [first,second]=bindings
    assert.equal(Object.getPrototypeOf(first),Object.getPrototypeOf(second))
    assert.ok(first instanceof T.MeshStandardMaterial)
    assert.notEqual(first.id,second.id)
    assert.equal(first.color,a.color)
    assert.equal(second.color,b.color)
    first.side=T.BackSide
    assert.equal(a.side,T.FrontSide)
    assert.equal(second.side,T.FrontSide)
    b.opacity=.4
    a.color=new T.Color(0xabcdef)
    mrt.capture(scene,camera,8,8)
    assert.equal(bindings[0],first)
    assert.equal(bindings[0].color,a.color)
    assert.equal(bindings[1].opacity,.4)
    assert.equal(left.material,a)
    assert.equal(right.material,b)
    let freed=0
    first.addEventListener('dispose',()=>freed++)
    a.dispose()
    assert.equal(freed,1)
    mrt.capture(scene,camera,8,8)
    assert.notEqual(bindings[0],first)
    assert.equal(bindings[1],second)
  } finally {mrt.dispose();a.dispose();b.dispose();geometry.dispose()}
})

test('prepared fragments retain their MRT programs while aiming and release them on teardown',async()=>{
  const T=await import(pathToFileURL(join(three,aliases['spatial-three'])).href)
  const world=new T.Scene(),camera=new T.PerspectiveCamera(),geometry=new T.BoxGeometry()
  const materials=[new T.MeshStandardMaterial(),new T.MeshPhysicalMaterial()]
  const mesh=new T.Mesh(geometry,materials)
  const preview=new T.Scene()
  preview.add(mesh)
  mesh.userData.preserveTexture=true
  const gl={COLOR_ATTACHMENT0:0,drawBuffers(){},clearBufferfv(){}}
  const previous={}, targetHistory=[]
  let target=previous, prepared, drawn, disposed=0, scratchReleased=0
  const renderer={autoClear:true,getContext:()=>gl,getRenderTarget:()=>target,
    getActiveCubeFace:()=>2,getActiveMipmapLevel:()=>1,
    setRenderTarget(t,f,m){target=t;targetHistory.push([t,f,m])},
    getClearAlpha:()=>1,getClearColor(){},setClearColor(){},clear(){},
    compileAsync(object,cam,scene){
      assert.notEqual(target,mrt.target)
      assert.equal(target.width,2)
      assert.equal(target.textures.length,4)
      target.addEventListener('dispose',()=>scratchReleased++)
      assert.equal(scene,undefined)
      assert.equal(cam,camera)
      assert.equal(object,preview)
      prepared=mesh.material
      return Promise.resolve(object)
    },render(){drawn=mesh.material}}
  const mrt=createStructure(T,renderer)
  try {
    const ready=mrt.prepare(preview,camera)
    assert.deepEqual(targetHistory.at(-1),[previous,2,1])
    await ready
    assert.equal(mesh.material,materials)
    assert.equal(scratchReleased,1)
    assert.equal(drawn,prepared)
    prepared.forEach((material,i)=>{
      assert.notEqual(material,materials[i])
      material.addEventListener('dispose',()=>disposed++)
    })
    for(let i=0;i<260;i++)mrt.capture(world,camera,8,8)
    world.add(mesh)
    mrt.capture(world,camera,8,8)
    assert.equal(disposed,0)
    prepared.forEach((material,i)=>assert.equal(drawn[i],material))
    preview.add(mesh)
    renderer.compileAsync=()=>{throw Error('compile failed')}
    await assert.rejects(mrt.prepare(preview,camera),/compile failed/)
    assert.equal(mesh.material,materials)
    assert.deepEqual(targetHistory.at(-1),[previous,2,1])
    renderer.compileAsync=()=>Promise.resolve()
    drawn=null
    const pending=mrt.prepare(preview,camera)
    materials.forEach(m=>m.dispose())
    await pending
    assert.equal(drawn,null)
    assert.equal(disposed,2)
  } finally {mrt.dispose();geometry.dispose()}
})

test('the live Box World scene connects terrain, breeze and both waters to the look controls', () => {
  const base = createBase({room: createRoom(), lean: true})
  const {place, waters} = base.arenaWorld
  const terrain = place.children.find(mesh => mesh.userData.surface === 'Short Lawn Turf')
  const grass = place.children.find(mesh => mesh.userData.arenaBlades)
  assert.equal(resolveMaterial(terrain), 61)
  assert.equal(grass.userData.pixelWind, true)
  assert.ok(surfaceBits(grass, grass.material, false) & 2)
  assert.ok(grass.material.uniforms.uTime)
  assert.deepEqual(waters.map(mesh => materials[resolveMaterial(mesh)].name), ['Calm Lake Ripples', 'Water Puddle Reflection'])
  for (const mesh of waters) {
    assert.ok(surfaceBits(mesh, mesh.material, false) & 1)
    assert.ok(mesh.material.isShaderMaterial)
    assert.ok(mesh.material.uniforms.uTime, 'water shares a physical ripple clock')
    assert.doesNotMatch(mesh.material.fragmentShader, /uPrint|tPrint/)
    assert.equal(mesh.userData.visualLayer, undefined)
  }
  assert.equal(place.children.filter(mesh => mesh.userData.arenaBlocks).length, 2)
  assert.ok(base.scene.children.some(group => group.children.some(mesh => mesh.geometry?.attributes.aKind)))
})

test('water spray and mist keep their physical controls without rendering glyphs', () => {
  const base = createBase({room: createRoom(), lean: true})
  assert.ok(base.air.group.children.length >= 2)
  for (const layer of base.air.group.children) {
    const {material} = layer
    assert.equal(layer.isPoints, true)
    assert.equal(material.transparent, true)
    assert.equal(material.depthWrite, false)
    assert.doesNotMatch(material.fragmentShader, /sampler|uPrint|inkGlyph/)
  }
  base.air.stir(3, 7, 2)
  base.air.lamps([{x: 1, y: 2, z: 3, power: .5, colour: '#ff7700'}])
  base.air.walkers([{x: 5, y: 4, z: 6, r: .2}])
  assert.deepEqual(base.air.uniforms.uStir.value[0].toArray(), [3, 7, base.air.uniforms.uTime.value, 2])
  assert.deepEqual(base.air.uniforms.uLampAt.value[0].toArray(), [1, 2, 3, .5])
  assert.deepEqual(base.air.uniforms.uWalk.value[0].toArray(), [5, 4, 6, .2])
  base.air.weather({dense: .5, bare: .2})
  assert.equal(base.air.fog.uDense.value, .5)
  assert.equal(base.air.fog.uBank.value.w, .2)
  base.air.dispose()
  assert.equal(base.air.group.parent, null)
})

test('Box World exposes large and fine profiles while protecting the authored city signs', () => {
  const base = createBase({room: createRoom(), lean: true})
  base.crates(20)
  base.setBiome('crimson_mycelia')
  const named = new Map(), signage = []
  base.scene.traverse(object => {
    if (!object.isMesh || Array.isArray(object.material)) return
    const {material} = object
    if (material.uniforms?.tArt || material.userData.preserveTexture && material.emissiveIntensity >= 1.35) signage.push(object)
    const row = resolveMaterial(object)
    if (row >= 0) named.set(materials[row].name, object)
  })
  for (const name of ['Ashlar Cut Stone Wall', 'Shipping Crate', 'Rough Oak Tree Bark',
    'Broadleaf Forest Canopy', 'Bioluminescent Mycelium']) {
    assert.ok(named.has(name), name)
    assert.equal(named.get(name).userData.visualLayer, undefined)
  }
  assert.ok(named.get('Shipping Crate').material.userData.detailMask >= .4)
  assert.ok(signage.some(mesh => mesh.material.uniforms?.tArt), 'the embedded poster uses its original bitmap')
  assert.ok(signage.some(mesh => mesh.material.userData.preserveTexture), 'opaque glowing strokes have a bypass')
  assert.ok(signage.every(mesh => protectedSurface(mesh, mesh.material) && resolveMaterial(mesh) === -1))
})
