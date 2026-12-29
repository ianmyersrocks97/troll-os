// Exercise the release Arcane Arena bundle, then compare the real native press
// at fixed time and camera on geometry with and without semantic information.
import assert from 'node:assert/strict'
import {mkdir,writeFile} from 'node:fs/promises'
import {join,resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {materials} from '../../scaffold/interface/genesis/arena/ascii/semantic.mjs'
import {cityRequire,pinned} from '../../scaffold/interface/grid05a/build.mjs'

pinned('package-lock.json')
const {chromium}=cityRequire('playwright')
const output=resolve(process.env.SUITE_PROOF || 'artifacts/visual-suite/press')
await mkdir(output,{recursive:true})
const browser=await chromium.launch({channel:'chrome',args:[
  '--disable-background-networking','--disable-extensions',
  ...(process.env.CPU_GL ? ['--use-angle=swiftshader','--enable-unsafe-swiftshader'] : ['--use-angle=d3d11','--enable-gpu','--ignore-gpu-blocklist'])
]})
try {
  const page=await browser.newPage({offline:true,viewport:{width:960,height:600}})
  page.setDefaultTimeout(60000)
  const errors=[],requests=[]
  page.on('pageerror',e=>{console.log(e.message.slice(0,500));errors.push(e.message)})
  page.on('console',m=>{
    if(m.type()==='error' || /GL_INVALID_|WebGL: INVALID_/.test(m.text())) {
      console.log(m.text().slice(0,950))
      errors.push(m.text().slice(0,300))
    }
  })
  page.on('request',r=>{if(/^https?:/.test(r.url())) requests.push(r.url())})
  const path=resolve(import.meta.dirname,'../../scaffold/interface/genesis/Arena.local.html')
  await page.goto(pathToFileURL(path).href+'#dev',{timeout:180000})
  await page.waitForFunction(()=>window.ready || window.failed,null,{timeout:120000})
  assert.equal(await page.evaluate(()=>!!window.ready),true)
  await page.waitForFunction(()=>document.querySelector('#cover').hidden)
  await page.evaluate(()=>{dev.stage.clock.still=true;dev.stage.draw()})
  await page.screenshot({path:join(output,'arena.png')})
  await page.keyboard.press('g')
  await page.locator('#tab-set').click()
  const mix=page.getByRole('slider',{name:'Material patterns'})
  assert.equal(await mix.inputValue(),'0')
  assert.equal(await page.evaluate(()=>dev.stage.post.getRealmAscii().surfaceProjection),false)
  await mix.fill('0')
  assert.equal(await page.evaluate(()=>dev.stage.post.getRealmAscii().structuralActive),false)
  await mix.fill('0.45')
  assert.equal(await page.evaluate(()=>dev.stage.post.getRealmAscii().structuralMix),.45)
  await mix.fill('1')
  await page.keyboard.press('Escape')
  assert.equal(await page.locator('#tab-set').isVisible(),false,'Escape closes Settings with focus on the range')
  await page.keyboard.press('g')
  await page.locator('#tab-set').click()
  await mix.focus()
  await page.keyboard.press('g')
  assert.equal(await page.locator('#tab-set').isVisible(),false,'G closes Settings with focus on the range')
  await page.evaluate(()=>{dev.stage.clock.still=true;dev.stage.draw()})
  const report=await page.evaluate(()=>{
    const {scene,THREE:T,renderer,post,draw,resize}=dev.stage
    const gl=renderer.getContext()
    const host=post.getRealmAscii(), size=renderer.getDrawingBufferSize(new T.Vector2())
    const frame=new T.WebGLRenderTarget(size.x,size.y)
    const difference=(a,b)=>{
      let count=0
      for(let i=0;i<a.length;i+=4) if(a[i]!==b[i]||a[i+1]!==b[i+1]||a[i+2]!==b[i+2]) count++
      return count
    }
    const read=()=>{
      const bytes=new Uint8Array(frame.width*frame.height*4)
      renderer.readRenderTargetPixels(frame,0,0,frame.width,frame.height,bytes)
      return bytes
    }
    const arena=mix=>{
      post.setRealmAscii({structuralMix:mix})
      draw(frame)
      return read()
    }
    // Warm both variants before the static test. The first lit grass pass
    // on D3D11 can settle by one half-float ULP after a shader switch.
    // Keep the actual post-warmup comparisons byte-for-byte strict.
    const warmFrames=dev.stage.lean?2:20
    for(let i=0;i<warmFrames;i++)arena(i%2)
    const warm=arena(0), six=arena(0), full=arena(1), same=arena(1), restored=arena(0), repeated=arena(0)
    const drift=[difference(warm,six),difference(full,same),difference(restored,repeated),difference(six,repeated)]
    let arenaMeshes=0, blades=0
    scene.traverse(o=>{
      if(o.userData.arenaBlocks) arenaMeshes++
      if(o.userData.arenaBlades) blades++
    })
    const width=640,height=240, layer=new T.Scene(), empty=new T.Scene()
    frame.setSize(width,height)
    post.resize(width,height,1)
    const camera=new T.PerspectiveCamera(2*Math.atan(1.5/5)*180/Math.PI,width/height,.08,300)
    camera.position.z=5
    const geometry=new T.PlaneGeometry(2,3), cards=[]
    const map=new T.DataTexture(new Uint8Array([255,228,90,255]),1,1)
    map.needsUpdate=true
    for(let i=0;i<4;i++){
      const paint=new T.MeshBasicMaterial({color:0xa2b8db,map:i===2?map:null})
      const mesh=new T.Mesh(geometry,paint)
      mesh.name=['red brick','unknown 718','roof','Pop-Up Book Tab Hinge'][i]
      mesh.position.x=-3+2*i
      if(i===1)paint.onBeforeCompile=s=>{
        s.fragmentShader=s.fragmentShader.replace('#include <opaque_fragment>','#include <opaque_fragment>\ngl_FragColor.a=.88;')
      }
      layer.add(mesh)
      cards.push(mesh)
    }
    const render=mix=>{
      post.setRealmAscii({structuralMix:mix})
      post.render(layer,empty,camera,frame)
      return read()
    }
    // Translate camera and all geometry together. This changes world
    // coordinates without changing silhouettes, shadows or screen lighting.
    const classic=render(0), projected=render(1)
    camera.position.x=layer.position.x=.125
    const shifted=render(0), shiftedProjection=render(1)
    camera.position.x=layer.position.x=0
    let gridDrift=0, gridInk=0
    for(let y=40;y<height-40;y++)for(let x=40;x<120;x++){
      const p=(x+y*width)*4
      if(Math.abs(classic[p]-shifted[p])>5)gridDrift++
      if(Math.abs(classic[p]-classic[p+4])>45)gridInk++
    }
    // Test the two ends of the optional surface projection independently.
    const a=render(Number.EPSILON), b=render(.5), c=render(1), back=render(0)
    const activeAtZero=post.getRealmAscii().structuralActive
    const offEndpoint=[0,0,0,0]
    const cardsChanged=[0,0,0,0], halfChanged=[0,0,0,0], edges=[0,0,0,0]
    for(let y=12;y<height-12;y++) for(let x=0;x<width;x++){
      if(x%160<14 || x%160>=146)continue
      const i=Math.floor(x/160), at=(x+y*width)*4
      if(Math.abs(a[at]-c[at])>5) cardsChanged[i]++
      if(Math.abs(a[at]-b[at])>5) halfChanged[i]++
      if(Math.abs(c[at]-c[at+4])>45) edges[i]++
      const delta=image=>Math.max(...[0,1,2].map(k=>Math.abs(b[at+k]-image[at+k])))
      if(delta(a)>2 && delta(c)>2) offEndpoint[i]++
    }
    const edgeCount=(data,left,right)=>{
      let n=0
      for(let y=24;y<height-24;y++)for(let x=left;x<right;x++){
        const offset=(y*width+x)*4
        if(Math.abs(data[offset]-data[offset+4])>45)n++
      }
      return n
    }
    const mask=new T.DataTexture(new Uint8Array([255,0,255,0,255,255,255,255]),2,1)
    mask.needsUpdate=true
    const leaf=new T.Mesh(geometry,new T.MeshBasicMaterial({map:mask,alphaTest:.5}))
    leaf.position.set(-3,0,.02)
    layer.add(leaf)
    const halves=data=>[edgeCount(data,14,63),edgeCount(data,96,145)]
    const cutout=halves(render(1))
    // Cut shifts the foreground 36 pixels left. Protected pixels must move
    // with the color buffer, including the band that used to be a hole.
    post.look.uSplit.value.set(0,1,10,3)
    const moved=render(1), cleave=[edgeCount(moved,12,30),edgeCount(moved,55,70)]
    leaf.visible=false
    const movedReference=edgeCount(render(1),12,30)
    leaf.visible=true
    post.look.uSplit.value.set(0,0,0,0)
    mask.offset.x=1
    mask.repeat.x=-1
    const inverted=halves(render(1))
    leaf.material.map=null
    leaf.material.alphaMap=mask
    geometry.setAttribute('uv1',geometry.getAttribute('uv').clone())
    mask.channel=1
    leaf.material.needsUpdate=true
    const alternateUV=halves(render(1))
    leaf.removeFromParent()
    leaf.material.dispose()
    mask.dispose()
    // Mirror the existing procedural crumble's color-side discard and mark.
    const debrisGeometry=geometry.clone()
    debrisGeometry.setAttribute('kind',new T.InstancedBufferAttribute(new Float32Array([0]),1))
    debrisGeometry.setAttribute('loose',new T.InstancedBufferAttribute(new Float32Array([1]),1))
    const debris=new T.InstancedMesh(debrisGeometry,new T.MeshBasicMaterial(),1)
    debris.setMatrixAt(0,new T.Matrix4().makeTranslation(-3,0,.02))
    debris.userData.arenaBlocks=true
    debris.material.onBeforeCompile=s=>{
      s.fragmentShader=s.fragmentShader.replace('#include <opaque_fragment>','#include <opaque_fragment>\nif(gl_FragCoord.x<80.)discard;gl_FragColor.a=2.5;')
    }
    layer.add(debris)
    const crumble=halves(render(1))
    debris.removeFromParent()
    debris.dispose();debris.geometry.dispose();debris.material.dispose()
    post.look.uWarp.value=.3
    const warpDiff=difference(render(0),render(1))
    post.look.uWarp.value=0
    const dispose=(x)=>x.dispose()
    geometry.dispose(); map.dispose(); cards.map(m=>m.material).forEach(dispose)
    frame.dispose()
    resize()
    post.setRealmAscii({structuralMix:1});draw()
    return {host,warmFrames,lean:dev.stage.lean,arenaMeshes,blades,drift,arenaChanged:difference(six,full),arenaRestored:difference(six,restored),
      cutout,inverted,alternateUV,cleave,crumble,unmasked:halves(c),movedReference,warpDiff,cardsChanged,halfChanged,offEndpoint,edges,gridDrift,gridInk,projectionDrift:difference(projected,shiftedProjection),restorePixels:difference(classic,back),activeAtZero,glError:gl.getError()}
  })
  console.log(JSON.stringify(report))
  assert.equal(report.host.structuralActive,true)
  if(process.env.CPU_GL) assert.equal(report.lean,true)
  assert.equal(report.arenaMeshes,2)
  assert.equal(report.blades,1)
  assert.ok(report.arenaChanged>5000)
  assert.equal(report.arenaRestored,0)
  assert.deepEqual(report.drift,[0,0,0,0],'Both modes keep their strokes on a static frame')
  for(const i of [0,3]){
    // During octave transitions a cell can have a native child and a
    // structural parent. Characters must still come from a single case at
    // either end of the fade. Measure the transition fraction independently.
    // The lens covers exactly 3 metres over 240 pixels. A non-zero
    // off-endpoint count is valid only where two octaves overlap.
    const {glyphScale:g,glyphAspect:[sx,sy]}=materials[i===0?5:299]
    const size=a=>Math.max(.12,Math.min(.264,a*g))
    const lod=Math.log2(Math.max(7/size(sx),8.5/size(sy))/80)
    const phase=lod-Math.floor(lod)
    if(phase<=.12 || phase>=.53)assert.equal(report.offEndpoint[i],0,'No blending outside the LOD transition')
    else assert.ok(report.offEndpoint[i]>0 && report.offEndpoint[i]<report.cardsChanged[i]*.35,'The two size bands transition independently')
    assert.ok(report.cardsChanged[i]>2000)
    assert.ok(report.halfChanged[i]>500 && report.halfChanged[i]<report.cardsChanged[i])
  }
  assert.equal(report.cardsChanged[1],0,'Unknown water keeps the original six-alphabet press')
  assert.ok(report.edges[1]>1000,'Unknown material is still printed')
  assert.equal(report.edges[2],0,'A mapped surface keeps its authored color')
  assert.ok(report.projectionDrift>1000,'The same shift moves the optional surface projection')
  assert.equal(report.gridDrift,0,'The grid ignores changes in world coordinates')
  assert.ok(report.gridInk>500,'The stationary grid still contains strokes')
  assert.equal(report.restorePixels,0)
  assert.equal(report.activeAtZero,false)
  assert.ok(report.movedReference>0)
  assert.equal(report.cleave[1],0,'Cleave must not print a protected texel')
  assert.ok(Math.abs(report.cleave[0]-report.movedReference)<=Math.ceil(report.movedReference*.015),
    'Displaced opening preserves its structural strokes despite subpixel light changes')
  for(const pair of [report.cutout,report.crumble]) {
    assert.ok(Math.abs(pair[0]-report.unmasked[0])<=Math.ceil(report.unmasked[0]*.015),'Mask edge glow cannot affect the whole exposed surface')
    assert.ok(pair[0]>125,'The opening keeps the original symbols behind it')
    assert.equal(pair[1],0,'The foreground keeps its authored pixels')
  }
  for(const pair of [report.inverted,report.alternateUV]){
    assert.equal(pair[0],0,'Transformed mask coverage')
    // A subpixel of bloom at an MSAA edge can push an adjacent ink sample
    // over the contrast threshold. Compare to the measured, uncovered panel.
    assert.ok(Math.abs(pair[1]-report.unmasked[1])<=Math.ceil(report.unmasked[1]*.015),'Transformed opening reproduces the same projected strokes')
    assert.ok(pair[1]>125,'Transformed mask opening')
  }
  assert.equal(report.warpDiff,0,'A radial smear has no single surface and cannot select a false material')
  assert.equal(report.glError,0)
  assert.deepEqual(errors,[])
  assert.deepEqual(requests,[])
  await writeFile(join(output,'combined.json'),JSON.stringify(report,null,2)+'\n')
} finally {
  await browser.close()
}
