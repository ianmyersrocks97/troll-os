import assert from 'node:assert/strict'
import test from 'node:test'
import {registerHooks} from 'node:module'
import {join} from 'node:path'
import {readFileSync} from 'node:fs'
import {pathToFileURL} from 'node:url'
const city=process.env.CITY_ROOT||'D:/hive-work/city-pin-b42edd3'
const T=await import(pathToFileURL(join(city,'node_modules/three/build/three.module.js')).href)
const hooks=registerHooks({load(url,context,next){
  if(url.endsWith('.glsl?raw'))return {format:'module',shortCircuit:true,
    source:'export default '+JSON.stringify(readFileSync(new URL(url),'utf8'))}
  return next(url,context)
}})
const {createEffects}=await import('../src/world/suite/effects.js')
hooks.deregister()

test('Cloud, paper and impact retain only the chain surfaces still usable by this host',()=>{
  const live=new Set(),owned=new Set(),cleared=new Set()
  const canvas=new EventTarget()
  let uniforms
  const observe=obj=>{
    if(owned.has(obj))return
    owned.add(obj)
    obj.addEventListener('dispose',()=>cleared.add(obj))
  }
  const lib={...T,WebGLRenderTarget:class extends T.WebGLRenderTarget{
    constructor(...args){
      super(...args)
      this.addEventListener('dispose',()=>live.delete(this))
    }
  }}
  const renderer={domElement:canvas,autoClear:false,rt:null,
    getRenderTarget(){return this.rt},setRenderTarget(t){this.rt=t;if(t)live.add(t)},
    getScissorTest(){return false},getClearAlpha(){return 1},getClearColor(c){return c.set(0x101010)},
    setClearColor(){},getViewport(){},setViewport(){},getScissor(){},setScissor(){},setScissorTest(){},clear(){},
    render(scene){
      const first=scene.children[0]
      if(first?.material?.uniforms?.source)uniforms=first.material.uniforms
      if(first?.material?.uniforms?.bankAtlas){
        for(const resource of [first,first.material,first.geometry,first.material.uniforms.bankAtlas.value])observe(resource)
      }
    }}
  const fx=createEffects(lib,renderer,{lean:false})
  const source=new T.Texture(),depth=new T.Texture()
  let external=0
  for(const item of [source,depth])item.addEventListener('dispose',()=>external++)
  const args={world:new T.Scene(),camera:new T.PerspectiveCamera(72,16/9,.08,700),color:source,
    depth,structure:{textures:[source,{},depth,{}]},width:1280,height:720,print(){}}
  const stages=()=>[...live].filter(t=>t.width===args.width && t.height===args.height)
  const configure=options=>{fx.configure(options);fx.apply(args)}
  configure({mode:'paper',clouds:true})
  assert.equal(stages().length,1)
  const first=stages()[0]
  assert.equal(uniforms.source.value,first.texture)
  fx.configure({clouds:false})
  assert.equal(uniforms.source.value,null)
  assert.equal(uniforms.cloudMap.value,null)
  assert.equal(live.size,0)
  assert.equal(owned.size,4)
  assert.equal(cleared.size,4)
  configure({mode:'paper',impact:true})
  assert.equal(stages().length,0)
  fx.trigger()
  fx.apply(args)
  const single=stages()[0]
  assert(single)
  for(let cycle=0;cycle<5;cycle++){
    for(let i=0;i<6;i++){fx.tick(.016);fx.apply(args)}
    assert.deepEqual(stages(),[single])
    fx.trigger()
    fx.apply(args)
  }
  configure({clouds:true})
  assert.equal(stages().length,2)
  configure({impact:false})
  assert.deepEqual(stages(),[single])
  args.width=640
  args.height=360
  fx.apply(args)
  assert.deepEqual(stages(),[single])
  configure({mode:'standard'})
  assert.equal(stages().length,1,'clouds + native print')
  fx.apply({...args,print:null})
  assert.equal(stages().length,0,'portable cloud-only host')
  fx.apply(args)
  assert.equal(stages().length,1)
  canvas.dispatchEvent(new Event('webglcontextlost'))
  assert.equal(live.size,0)
  assert.equal(owned.size,cleared.size)
  assert(fx.status.clouds)
  fx.apply(args)
  assert.notEqual(stages()[0],single)
  configure({clouds:false})
  assert.equal(live.size,0)
  assert.equal(owned.size,cleared.size)
  canvas.dispatchEvent(new Event('webglcontextlost'))
  assert.equal(fx.status.clouds,false)
  // The glyph sheet only needs a canvas that accepts drawing calls here.
  globalThis.document={createElement:()=>({getContext:()=>new Proxy({},{get:()=>()=>({width:8,data:new Uint8ClampedArray(4)}),set:()=>true})})}
  configure({mode:'ascii',fineSymbols:true})
  args.print=null
  fx.apply(args)
  assert(uniforms.warmLight.value)
  canvas.dispatchEvent(new Event('webglcontextlost'))
  assert.equal(uniforms.warmLight.value,null)
  assert.equal(live.size,0)
  fx.apply(args)
  assert(uniforms.warmLight.value)
  configure({mode:'standard'})
  fx.configure({mode:'hybrid',snap:false})
  Object.assign(renderer,{capabilities:{maxTextureSize:8192},shadowMap:{},getPixelRatio:()=>1,
    getActiveCubeFace:()=>0,getActiveMipmapLevel:()=>0})
  const frame=fx.prepareFrame(args.camera,args.world,640,360)
  const half=()=>Object.assign(new T.Texture({width:frame.width,height:frame.height}),{type:T.HalfFloatType})
  const lit=half()
  fx.apply({...args,color:lit,width:frame.width,height:frame.height,frame,print(){},
    structure:{width:frame.width,height:frame.height,textures:[lit,half(),half(),half()]}})
  assert(uniforms.paperLayer.value && uniforms.pixelLayer.value && live.size===3) // paper, pixel and the resolved pixels; print() draws nothing here
  canvas.dispatchEvent(new Event('webglcontextlost'))
  assert.equal(live.size,0,'every hybrid surface, the resolved pixels too')
  assert.equal(uniforms.pixelLayer.value,null)
  delete globalThis.document
  fx.dispose()
  fx.dispose()
  assert.equal(external,0)
})
