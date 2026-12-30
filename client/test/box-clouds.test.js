import test from 'node:test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {join} from 'node:path'
import {pathToFileURL} from 'node:url'
import {cloudAtlas,cloudHull} from '../src/world/suite/cloud-layout.js'
const root=process.env.CITY_ROOT||'D:/hive-work/city-pin-b42edd3'
const T=await import(pathToFileURL(join(root,'node_modules/three/build/three.module.js')).href)
const cases=[
  [false,560,208,'59467377d754ccbdca60bbda0c804612bcaf23b931c668465e044caada4ae62d'],
  [true,400,144,'904402a98a00cfb4efb5c7ac39b2b92036d2f3ff12f8d6a71a57a0bc99558270'],
]
test('Each activation owns a new cloud texture over the same unmodified tier data',()=>{
  const arrays=new Set(),textures=new WeakSet()
  let freed=0
  for(let round=0;round<21;round++)for(const [lean,width,height,hash] of cases){
    const {texture,texel}=cloudAtlas(T,lean)
    const bytes=texture.image.data
    assert(!textures.has(texture))
    textures.add(texture)
    arrays.add(bytes)
    assert.equal(texture.image.width,width)
    assert.equal(texture.image.height,height)
    assert.equal(texture.minFilter,T.LinearFilter)
    assert.equal(texture.magFilter,T.LinearFilter)
    assert.deepEqual(texel.toArray(),[1/width,1/height])
    texture.addEventListener('dispose',()=>freed++)
    const hull=cloudHull(T,lean,texture)
    hull.dispose()
    texture.dispose()
    assert.equal(createHash('sha256').update(bytes).digest('hex'),hash)
  }
  assert.equal(freed,42)
  assert.equal(arrays.size,2)
  assert.equal([...arrays].reduce((n,a)=>n+a.buffer.byteLength,0),696320)
})
