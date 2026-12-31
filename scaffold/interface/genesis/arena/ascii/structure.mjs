import {resolveMaterial,rowForBlock,rowForArena,protectedSurface} from './semantic.mjs'
import {UNSHADED_LAYER} from './layers.mjs'

// RT0 lit linear RGB, RT1 signed view normal + material number, RT2 positive
// linear view depth + routing mask + feature priority + auxiliary flags,
// RT3 author UV (or explicitly requested grain axis) + overlay coverage + residual depth. The residual prevents
// half-float depth steps from making surface glyphs swim on sloped ground.
export const renderMask=Object.freeze({bypassAscii:1,paper:2,emissive:4,standard:8,gridSymbols:16,symbolGrain:32})
export const layerBits=Object.freeze({standard:8,ascii:32,paper:64,pixel:128})

export function surfaceBits(object,source,keep) {
  const a=object.userData,b=source.userData,layer=a.visualLayer ?? b.visualLayer
  let flags=(Object.hasOwn(layerBits,layer) ? layerBits[layer] : 0) | (keep?4:0)
  if(a.pixelWater || b.pixelWater || b.asciiMaterialKind==='water') flags|=1
  if(a.arenaBlades || a.pixelWind || b.pixelWind) flags|=2
  if(a.preserveTexture || b.preserveTexture || a.skipEffects || b.skipEffects) flags|=8
  if(a.semanticUV || b.semanticUV) flags|=16
  const priority=Math.max(0,Math.min(1,a.detailMask ?? b.detailMask ?? 0))
  return flags | (Math.round(priority*255)<<8)
}

const sharpSampler=/* glsl */`
// The half texel translation puts the smooth transition on the *boundary*.
// Unsnapped gradients select the source mip under minification.
vec4 hxTexel(sampler2D image,vec2 uv,float bias) {
  vec2 texSize=vec2(textureSize(image,0));
  vec2 p=uv*texSize+.5;
  vec2 width=max(fwidth(p),vec2(1.e-5));
  vec2 phase=clamp((fract(p)-.5)/width+.5,0.,1.);
  vec2 locked=(floor(p)+phase-.5)/texSize;
  vec2 at=mix(locked,uv,smoothstep(vec2(.85),vec2(1.35),width));
  return textureGrad(image,at,dFdx(uv)*exp2(bias),dFdy(uv)*exp2(bias));
}
vec4 hxTexel(sampler2D image,vec2 uv){ return hxTexel(image,uv,0.); }
`
const maps=['map','alphaMap','normalMap','bumpMap','lightMap','aoMap','emissiveMap',
  'roughnessMap','metalnessMap','clearcoatMap','clearcoatNormalMap','clearcoatRoughnessMap',
  'iridescenceMap','iridescenceThicknessMap','specularMap','specularColorMap','specularIntensityMap',
  'sheenColorMap','sheenRoughnessMap','transmissionMap','thicknessMap']
const patchChunks=/<(map_fragment|map_particle_fragment|alphamap_fragment|normal_fragment_maps|bumpmap_pars_fragment|lightmap_fragment|aomap_fragment|emissivemap_fragment|roughnessmap_fragment|metalnessmap_fragment|lights_fragment_maps|clearcoat_normal_fragment_maps|lights_physical_fragment|specularmap_fragment)>/
function sharpen(T,fs,uniforms) {
  const slots=[...maps]
  for(const name in uniforms) {
    const t=uniforms[name]?.value
    if(t?.isTexture && !t.isCubeTexture && !t.isDepthTexture && !t.isData3DTexture &&
       !t.isDataArrayTexture && !t.isRenderTargetTexture && /^\w+$/.test(name)) slots.push(name)
  }
  const lookups=new RegExp('\\btexture(?:2D)?\\s*\\(\\s*('+slots.join('|')+')\\s*,','g')
  const filter=s=>s.replace(lookups,'hxTexel($1,')
  let code=filter(fs)
  code=code.replace(/#include\s*<([a-z_]+)>/g,(m,key)=>
    patchChunks.test(m) && T.ShaderChunk[key] ? filter(T.ShaderChunk[key]) : m)
  return code.includes('hxTexel(') ? sharpSampler+code : code
}

const main=/\bvoid\s+main\s*\(\s*(?:void)?\s*\)/
function attribute(code,type,name) {
  return new RegExp('(?:attribute|in)\\s+[^;]*\\b'+name+'\\b[^;]*;').test(code)?'':('in '+type+' '+name+';\n')
}
function inject(T,shader,variant,inverse,meta,snap) {
  const vs=shader.vertexShader, fs=shader.fragmentShader
  if(!main.test(vs) || !main.test(fs)) throw new Error('World shader requires a vertex and fragment main')
  const {kind,overlay,transparent,additive,hasUV,normal}=variant
  let key='hxMeta.x', decl=''
  if(kind==='blocks' || kind==='arena') {
    const block=kind==='blocks', a=block?'aKind':'kind', ids=block?rowForBlock:rowForArena
    decl=attribute(vs,'float',a)+'const int hxRows['+ids.length+']=int[]('+ids.join(',')+');\n'
    key='float(hxRows[clamp(int('+a+'+.5),0,'+(ids.length-1)+')])'
  } else if(kind==='blades') {
    decl=attribute(vs,'vec3','tuft')
    key='tuft.z>.965 ? 71. : 60.'
  }
  // All vertex animation, billboarding, morphs, alpha testing, UV transforms,
  // lighting and shadows stay in the source program and execute exactly once.
  shader.uniforms.hxMeta={value:meta}
  shader.uniforms.hxInverse=inverse
  shader.uniforms.hxSnap=snap
  const io=`
    highp vec3 hxEye;
    highp vec3 hxVertexN;
    highp vec2 hxUv;
    flat highp float hxRow;
  `
  const channel=direction=>io.replace(/(flat )?highp/g,(_,flat)=>(flat||'')+direction+' highp')
  shader.vertexShader=`
    uniform highp vec4 hxMeta;
    uniform highp mat4 hxInverse;
    uniform highp vec2 hxSnap;
    ${decl}
    ${channel('out')}
    ${vs.replace(main,'void hxVertex()')}
    void main() {
      hxVertex();
      if (hxSnap.x > 0. && gl_Position.w > 1.e-5) {
        gl_Position.xy = floor(gl_Position.xy / gl_Position.w * hxSnap + .5) / hxSnap * gl_Position.w;
      }
      vec4 view=hxInverse*gl_Position;
      hxEye=view.xyz/max(view.w,1.e-6);
      hxRow=${key};
      hxUv=${hasUV ? 'uv':'vec2(0.)'};
      #ifdef USE_INSTANCING
        // Plain village blocks can supply a direction instead of unused UVs.
        // Project the long axis at the instance center, constant across faces.
        if((int(hxMeta.y)&32)!=0) {
          mat4 m=modelViewMatrix*instanceMatrix;
          vec3 axis=m[0].xyz;
          if(hxRow!=0.) {
            if(length(m[1].xyz)>length(axis)) axis=m[1].xyz;
            if(length(m[2].xyz)>length(axis)) axis=m[2].xyz;
          }
          vec4 c=projectionMatrix*m[3], a=projectionMatrix*vec4(axis,0.);
          vec2 dir=a.xy*c.w-c.xy*a.w;
          hxUv=dir/max(.00001,length(dir));
        }
      #endif
      hxVertexN=${normal?'normalMatrix*normal':'vec3(0.)'};
    }
  `
  let body=fs.replace(main,'void hxFragment()')
  if(body.includes('#include <normal_fragment_begin>')) {
    const include=body.includes('#include <normal_fragment_maps>')?'#include <normal_fragment_maps>':'#include <normal_fragment_begin>'
    body=body.replace(include,include+'\n hxShadingN=normal;\n')
  }
  body=sharpen(T,body,shader.uniforms)
  const frag=fs.match(/\bout\s+(?:(?:lowp|mediump|highp)\s+)?vec4\s+(\w+)\s*;/)?.[1] ?? 'gl_FragColor'
  shader.fragmentShader=`
    ${channel('in')}
    layout(location=1) out highp vec4 hxSurface;
    layout(location=2) out highp vec4 hxDetail;
    layout(location=3) out highp vec4 hxCoordinates;
    uniform highp vec4 hxMeta;
    highp vec3 hxShadingN;
    ${body}
    void main() {
      vec3 n=cross(dFdx(hxEye),dFdy(hxEye));
      hxShadingN=hxVertexN*(gl_FrontFacing?1.:-1.);
      hxFragment();
      if(dot(hxShadingN,hxShadingN)>.00001)n=hxShadingN;
      float len=length(n);
      n=len>1.e-12?n/len:vec3(0.,0.,1.);
      float d=max(0.,-hxEye.z);
      hxSurface=vec4(n,hxRow);
      hxDetail=vec4(d,hxMeta.yzw);
      float roundedDepth=unpackHalf2x16(packHalf2x16(vec2(d,0.))).x;
      hxCoordinates=vec4(hxUv,${overlay?'1.':'0.'},d-roundedDepth);
      ${transparent ? `
        // Transparent color blends normally. Empty fragments leave the
        // opaque metadata intact. A visible light owns the bypass bit.
        hxSurface=vec4(0.);
        hxCoordinates=vec4(0.);
        hxDetail=vec4(0.);
        ${overlay ? `
        if(${frag}.a>.015 && dot(abs(${frag}.rgb),vec3(1.))>.006) {
          hxDetail=vec4(${additive?'0.':'d'},hxMeta.y,0.,1.);
          hxCoordinates=vec4(0.,0.,1.,1.);
        }` : ''}
      ` : ''}
    }
  `
}

// Never put a live material in the prototype chain. Doing that once per
// source gives every draw a different prototype and deoptimizes reads of
// the original material as well. Forward fields through one shared shape
// per material class. Writes by Three (e.g. the back/front passes of a
// transparent mesh) remain local to the binding, as with Object.create.
const bindingTypes=new WeakMap()
const sourceKey=Symbol('source')
const ownFields=new Set(['id','uuid','_listeners','uniforms','onBeforeCompile','onBeforeRender','customProgramCacheKey'])
function bindMaterial(T,source) {
  const base=Object.getPrototypeOf(source)
  let type=bindingTypes.get(base)
  if(!type) { type=Object.create(base); bindingTypes.set(base,type) }
  for(const field of Reflect.ownKeys(source)) {
    if(ownFields.has(field) || Object.hasOwn(type,field))continue
    Object.defineProperty(type,field,{
      get(){return this[sourceKey][field]},
      set(value){Object.defineProperty(this,field,{value,writable:true,configurable:true})}
    })
  }
  const uid=new T.Material()
  return Object.create(type,{
    [sourceKey]:{value:source},id:{value:uid.id},uuid:{value:uid.uuid},_listeners:{value:undefined,writable:true}
  })
}

// Cache light wrappers, never mutate caller shader callbacks or uniforms.
// Some materials are reused across differently tagged meshes. Unique binding
// identities let WebGLRenderer upload a different hxMeta without recompiling.
export function createStructure(T,renderer) {
  const snap={value:new T.Vector2()}
  const target=new T.WebGLRenderTarget(1,1,{
    count:4,type:T.HalfFloatType,format:T.RGBAFormat,depthBuffer:true,
    depthTexture:new T.DepthTexture(1,1,T.UnsignedIntType),
    minFilter:T.NearestFilter,magFilter:T.NearestFilter
  })
  const labels=['lit color','view normal + material','linear depth + mask + priority + flags','UV + overlay']
  target.textures.forEach((t,i)=>{t.name='World MRT '+i+' • '+labels[i]})
  target.textures[0].minFilter=target.textures[0].magFilter=T.LinearFilter
  const gl=renderer.getContext(), inverse={value:new T.Matrix4()}
  const all=[0,1,2,3].map(i=>gl.COLOR_ATTACHMENT0+i), colorOnly=[gl.COLOR_ATTACHMENT0]
  const sky=new Float32Array([0,0,1,-1]),zero=new Float32Array(4)
  const wrappers=new Map(), prepared=new WeakSet(), restore=[], clearColor=new T.Color()
  let foreground=false, writing=false, frame=0, drawCount=0
  function attachments(full) {
    if(writing!==full) { gl.drawBuffers(full?all:colorOnly); writing=full }
  }
  // Each source owns its variants. When a pooled fragment retires, release
  // its proxy programs immediately, even when this scene is no longer drawn.
  function releaseSource(source) {
    const entries=wrappers.get(source)
    if(!entries)return
    source.removeEventListener('dispose',onDispose)
    wrappers.delete(source)
    for(const entry of entries.values()) {
      prepared.delete(entry.material)
      entry.material.dispose()
    }
    entries.clear()
  }
  function onDispose(event){releaseSource(event.target)}
  function wrap(o,m) {
    if(!m || !m.visible || !m.colorWrite) return m
    const a=o.userData, b=m.userData
    const authored=protectedSurface(o,m)
    const raw=!!m.isRawShaderMaterial
    const transparent=!!m.transparent
    const overlay=!!(a.emissiveVfx || b.emissiveVfx || o.layers.isEnabled(UNSHADED_LAYER) ||
      (transparent && (m.blending===T.AdditiveBlending || m.blending===T.CustomBlending)))
    const hidden=!foreground && !overlay && (a.skipStructure || !m.depthWrite || !m.depthTest)
    const mixed=transparent && m.blending!==T.NoBlending
    const kind=o.isInstancedMesh && o.geometry.attributes.aKind && a.semanticId==null && b.semanticId==null ? 'blocks'
      : a.arenaBlocks ? 'arena' : a.arenaBlades ? 'blades' : 'object'
    const row=authored ? -2 : kind!=='object' ? -1 : resolveMaterial(o,m,authored)
    const bits=surfaceBits(o,m,authored)
    const flags=bits&255
    // Untextured hands and crew faces participate in the classic screen
    // grid while keeping their protection against surface patterns.
    const grid=!!b.gridSymbols
    const grain=a.symbolGrain && o.isInstancedMesh && !m.map && !(flags&16) ? 1:0
    const mask=(authored||foreground||flags&8 ? 1:0) | (flags&64 ? 2:0) |
      (overlay?4:0) | (foreground || flags&8 ? 8:0) | (grid?renderMask.gridSymbols:0) |
      (grain?renderMask.symbolGrain:0)
    const hasUV=!!o.geometry?.attributes?.uv && !raw
    const normal=!!o.geometry?.attributes?.normal && !o.isInstancedMesh && !o.isSkinnedMesh &&
                 !o.isBatchedMesh && !raw && !m.isShaderMaterial
    const additive=m.blending===T.AdditiveBlending || m.blending===T.CustomBlending
    // Use numbers on the hot path. row is -2..299, bits is uint16, and
    // style has 2 kind bits plus the five shader switches. mask follows
    // from row, bits, overlay, foreground and the original material.
    const kindId=kind==='object'?0:kind==='blocks'?1:kind==='arena'?2:3
    const style=(kindId<<5)|(overlay<<4)|(mixed<<3)|(additive<<2)|(hasUV<<1)|+normal
    const key=(((row+2)*65536+bits)*128+style)*8+grain*4+(foreground?2:0)+(hidden?1:0)
    let entries=wrappers.get(m)
    if(!entries) {
      entries=new Map()
      wrappers.set(m,entries)
      m.addEventListener('dispose',onDispose)
    }
    const entry=entries.get(key)
    if(entry && entry.version===m.version) {
      // Stepped vegetation temporarily substitutes uniform slots. Rebind
      // those references on every capture, including the frame after Pixel.
      if(entry.last!==frame && m.uniforms) Object.assign(entry.material.uniforms,m.uniforms)
      entry.last=frame
      return entry.material
    }
    if(entry) { prepared.delete(entry.material); entry.material.dispose() }
    const proxy=bindMaterial(T,m)
    if(m.uniforms) proxy.uniforms={...m.uniforms}
    const meta=new T.Vector4(row,mask,(bits>>8)/255,flags)
    const variant={kind,overlay,transparent:mixed,additive,hasUV,normal}
    proxy.onBeforeCompile=function(shader,r) {
      m.onBeforeCompile.call(m,shader,r)
      inject(T,shader,variant,inverse,meta,snap)
    }
    proxy.customProgramCacheKey=()=>m.customProgramCacheKey()+'|trollMrt3:'+style
    proxy.onBeforeRender=function(r,world,cam,geometry,object,group) {
      if(r.getRenderTarget()===target) {
        attachments(!hidden)
        drawCount++
      }
      m.onBeforeRender.call(m,r,world,cam,geometry,object,group)
    }
    entries.set(key,{material:proxy,version:m.version,last:frame})
    return proxy
  }
  function capture(world,camera,w,h,{viewmodel=false}={}) {
    const {background,overrideMaterial}=world
    const previous=renderer.getRenderTarget(), auto=renderer.autoClear, alpha=renderer.getClearAlpha()
    renderer.getClearColor(clearColor)
    target.setSize(w,h)
    foreground=viewmodel
    if(!viewmodel) { frame++; drawCount=0 }
    inverse.value.copy(camera.projectionMatrixInverse)
    try {
      renderer.autoClear=false
      renderer.setRenderTarget(target)
      gl.drawBuffers(all)
      writing=true
      if(!viewmodel) {
        if(background?.isColor) {
          renderer.setClearColor(background,1)
          world.background=null
        }
        renderer.clear(true,true,false)
        gl.clearBufferfv(gl.COLOR,1,sky)
        gl.clearBufferfv(gl.COLOR,2,zero)
        gl.clearBufferfv(gl.COLOR,3,zero)
      } else {
        world.background=null
        renderer.clearDepth()
      }
      // The renderer's internal skybox uses only RT0. The first world draw
      // restores the remaining attachments via the material callback.
      attachments(false)
      world.overrideMaterial=null
      world.traverseVisible(o=>{
        const src=o.material
        if(!src) return
        restore.push(o,src)
        o.material=overrideMaterial ? wrap(o,overrideMaterial) :
          Array.isArray(src) ? src.map(m=>wrap(o,m)) : wrap(o,src)
      })
      renderer.render(world,camera)
      target.worldDraws=drawCount
      return target
    } finally {
      for(let i=0;i<restore.length;i+=2)restore[i].material=restore[i+1]
      restore.length=0
      world.background=background
      world.overrideMaterial=overrideMaterial
      foreground=false
      attachments(true)
      renderer.autoClear=auto
      renderer.setClearColor(clearColor,alpha)
      renderer.setRenderTarget(previous)
      if(!viewmodel && frame%120===0) for(const [source,entries] of wrappers) {
        for(const [key,entry] of entries) {
          if(entry.last+120<frame && !prepared.has(entry.material)) { entry.material.dispose(); entries.delete(key) }
        }
        if(!entries.size)releaseSource(source)
      }
    }
  }
  // Late-loaded objects must compile against the real attachments, light
  // count and material bindings. A normal forward shader is a different
  // program and would leave the first visible effect waiting on the driver.
  async function prepare(preview,camera) {
    const scratch=new T.WebGLRenderTarget(2,2,{count:4,type:T.HalfFloatType})
    const inputs=[], bindings=new Set()
    function bind(mesh,material) {
      const proxy=wrap(mesh,material)
      if(proxy!==material) {
        // Idle sweeps must spare these while the player takes aim.
        prepared.add(proxy)
        bindings.add(proxy)
      }
      return proxy
    }
    function onScratch(draw) {
      const previous=renderer.getRenderTarget(), face=renderer.getActiveCubeFace(), mip=renderer.getActiveMipmapLevel()
      try {
        renderer.setRenderTarget(scratch)
        return draw()
      } finally { renderer.setRenderTarget(previous,face,mip) }
    }
    try {
      preview.traverseVisible(mesh=>{
        const src=mesh.material
        if(!src)return
        inputs.push([mesh,src])
        mesh.material=Array.isArray(src)?src.map(m=>bind(mesh,m)):bind(mesh,src)
      })
      // The preview already includes the host lights. Passing the live scene
      // here as well would count every light twice and compile other programs.
      await onScratch(()=>renderer.compileAsync(preview,camera))
      // A stop while compiling releases the sources. Never resurrect them.
      for(const material of bindings)if(!prepared.has(material))return
      // ANGLE can defer native shader translation until the first real draw.
      // Submit all prepared vertex buffers in the isolated preview scene.
      onScratch(()=>renderer.render(preview,camera))
    } finally {
      for(const [mesh,src] of inputs)mesh.material=src
      scratch.dispose()
    }
  }
  return {target,capture,prepare,snap,
    dispose(){
      for(const source of wrappers.keys())releaseSource(source)
      target.dispose()
    }
  }
}
