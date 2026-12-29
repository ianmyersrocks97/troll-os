import * as T from 'spatial-three'
import kit from '../../src/world/suite/kit-bundled.glsl?raw'
import {cloudAtlas, cloudLayout} from '../../src/world/suite/cloud-layout.js'
import {cloudOptics, cloudCompose, cloudTargetSize, cloudShaftSteps, createClouds, shaftsFragment} from '../../src/world/suite/clouds.js'

const vertexShader = `
  out vec2 uvScreen;
  void main() { uvScreen = position.xy*.5+.5; gl_Position=vec4(position.xy,0.0,1.0); }
`

// A bounded, front-to-back Beer–Lambert integrator. The clouds share the production
// placement, optical atlas, lighting, depth, shafts and final composition.
const volume = kit + cloudOptics + `
  in vec2 uvScreen;
  out vec4 cloud;
  uniform vec2 projectionScale;
  uniform vec3 centers[COUNT], extents[COUNT], styles[COUNT], sunDirection;
  uniform mat3 viewToWorld;
  uniform sampler2D zBuffer;
  uniform float nearPlane, farPlane, depthFade, clockTime;
  void main() {
    vec3 ray=vec3((uvScreen*2.0-1.0)*projectionScale,-1.0);
    vec3 worldRay=normalize(viewToWorld*ray);
    float z=texture(zBuffer,uvScreen).r;
    float hit=nearPlane*farPlane/max(nearPlane,farPlane-z*(farPlane-nearPlane));
    vec4 pixel=vec4(0.0);
    for(int bank=0;bank<COUNT;bank++) {
      vec3 center=centers[bank];
      vec3 extent=extents[bank];
      vec3 style=styles[bank];
      float mid=-center.z;
      float halfDepth=extent.z*.49;
      float entry=max(nearPlane,mid-halfDepth), exit=min(hit,mid+halfDepth);
      vec2 local=(ray.xy*mid-center.xy)/extent.xy;
      vec2 reach=abs(ray.xy)*halfDepth/extent.xy;
      if(exit<=entry || any(greaterThan(abs(local),vec2(1.04)+reach))) continue;
      float lengthStep=(exit-entry)/float(MARCH);
      float dt=lengthStep/extent.z;
      float jitter=hash12(gl_FragCoord.xy+style.x)*.56+.22;
      float trans=1.0;
      vec3 lighting=vec3(0.0);
      for(int i=0;i<MARCH;i++) {
        float t=entry+(float(i)+jitter)*lengthStep;
        vec2 p=(ray.xy*t-center.xy)/extent.xy;
        p.x*=style.z;
        float D=(mid-t)/halfDepth;
        float erosion=gradientNoise(vec3(p*4.7+style.x,D*1.35+clockTime*.018));
        p+=vec2(erosion*.032,erosion*.025);
        if (max(abs(p.x),abs(p.y))>=1.0) continue;
        vec4 cell=texture(bankAtlas,atlasUV(p,style.y));
        float alpha=cloudAlpha(cell);
        if(alpha<.0035) continue;
        float sigma=-log(max(.02,1.0-alpha));
        float distribution=.74+.37*(1.0-D*D)+erosion*.18;
        float opacity=1.0-exp(-sigma*distribution*dt*smoothstep(0.0,depthFade,hit-t));
        vec3 tint=cloudLighting(cell,p.y,erosion*.39,.67*smoothstep(-.36,.63,p.y),dot(worldRay,sunDirection));
        lighting+=tint*opacity*trans;
        trans*=1.0-opacity;
        if(trans<.035) break;
      }
      pixel=vec4(lighting+pixel.rgb*trans,1.0-(1.0-pixel.a)*trans);
    }
    cloud=pixel;
  }
`

globalThis.cloudBenchmark = function cloudBenchmark({width, height, lean}) {
  const renderer = new T.WebGLRenderer({antialias:false, alpha:false, powerPreference:'high-performance'})
  const gl = renderer.getContext()
  renderer.setSize(width,height)
  renderer.autoClear = false
  document.body.append(renderer.domElement)
  const scene = new T.Scene(), camera = new T.PerspectiveCamera(52,width/height,.08,160)
  scene.background = new T.Color('#6598cb')
  const box = new T.BoxGeometry()
  function block(name, color, x, y, z, w, h, d) {
    const part = new T.Mesh(box,new T.MeshStandardMaterial({color}))
    part.name = name
    part.position.set(x,y,z)
    part.scale.set(w,h,d)
    scene.add(part)
    return part
  }
  block('meadow','#67944a',0,-.14,0,90,.25,68)
  block('field cottage','#b27152',-2.0,1.1,.4,2.8,2.2,2)
  block('slate eaves','#4d5268',-2.0,2.3,.4,3.15,.26,2.3).rotation.z=.12
  block('masonry tower','#ac9080',3.2,1.55,-1.1,1.6,3.1,1.7)
  scene.add(new T.HemisphereLight('#f2e8cf','#6b6277',2.15))
  const world = new T.WebGLRenderTarget(width,height,{depthTexture:new T.DepthTexture(width,height,T.UnsignedIntType)})
  const output = new T.WebGLRenderTarget(width,height,{depthBuffer:false})
  const [w,h] = cloudTargetSize(lean,width,height)
  const volumeTarget = new T.WebGLRenderTarget(w,h,{depthBuffer:false})
  const shaftsTarget = new T.WebGLRenderTarget(Math.max(1,w>>1),Math.max(1,h>>1),{depthBuffer:false})
  const triangle = new T.BufferGeometry()
  triangle.setAttribute('position',new T.Float32BufferAttribute([-1,-1,0,3,-1,0,-1,3,0],3))
  const fs = new T.Mesh(triangle,null), quad = new T.Scene(), ortho = new T.Camera()
  fs.frustumCulled = false
  quad.add(fs)
  const atlas = cloudAtlas(T,lean)
  const layout = cloudLayout(lean)
  const reach = Math.min(1,camera.far/120)
  const centers = layout.map(() => new T.Vector3())
  const extents = layout.map(b => new T.Vector3(b.width,b.height,b.depth).multiplyScalar(reach))
  const styles = layout.map(b => new T.Vector3(b.seed,b.variant,b.turn))
  const sun = new T.Vector3(-.14,.32,-.93).normalize()
  const v = value => ({value})
  const common = {
    nearPlane:v(camera.near),farPlane:v(camera.far),ortho:v(false),clockTime:v(2),
    depthFade:v(4),sunDirection:v(sun),sunUV:v(new T.Vector2()),sunVisible:v(1),zBuffer:v(world.depthTexture),
    cloudSize:v(new T.Vector2(w,h)),resolution:v(new T.Vector2(width,height)),bankAtlas:v(atlas.texture),atlasTexel:v(atlas.texel),
    projectionScale:v(new T.Vector2(1/camera.projectionMatrix.elements[0],1/camera.projectionMatrix.elements[5])),
    viewToWorld:v(new T.Matrix3()),centers:v(centers),extents:v(extents),styles:v(styles),
    source:v(world.texture),cloudMap:v(null),shafts:v(null),encodeColor:v(true),debugMode:v(0),
  }
  function pass(name,fragmentShader,defines={}) {
    return new T.ShaderMaterial({name,vertexShader,fragmentShader,defines,uniforms:common,glslVersion:T.GLSL3,
      depthTest:false,depthWrite:false,toneMapped:false,blending:T.NoBlending})
  }
  function draw(mat,target) {
    fs.material=mat
    renderer.setRenderTarget(target)
    renderer.render(quad,ortho)
  }
  const mesh = createClouds(T,renderer,lean,common,pass)
  const meshTextures = [common.cloudMap.value,common.shafts.value]
  const raymarch = pass('Bounded screened cloud raymarch',volume,{COUNT:layout.length,MARCH:lean?16:28})
  const shafts = pass('Same shadow mask integration',shaftsFragment,{STEPS:cloudShaftSteps(lean)})
  const composite = pass('Same cloud composition',cloudCompose)
  const temp = new T.Vector3(), rotation = new T.Matrix3()

  function view(yaw) {
    camera.position.set(0,1.9,8)
    camera.lookAt(Math.sin(yaw)*12,2.02,8-Math.cos(yaw)*12)
    camera.updateMatrixWorld(true)
    rotation.setFromMatrix4(camera.matrixWorldInverse)
    common.viewToWorld.value.copy(rotation).transpose()
    const now=common.clockTime.value
    layout.forEach((bank,i)=>{
      const drift = now*.014+bank.seed
      centers[i].set(bank.x*reach+Math.sin(drift)*1.1,bank.y*reach+Math.sin(drift*.51)*.52,bank.z*reach+Math.cos(drift)*.61).applyMatrix3(rotation)
    })
    const p = temp.copy(camera.position).addScaledVector(sun,20*reach).project(camera)
    common.sunUV.value.set(.5+.5*p.x,.5+.5*p.y)
    const edge = Math.max(Math.abs(p.x),Math.abs(p.y))
    const facing = camera.getWorldDirection(temp).dot(sun)
    common.sunVisible.value = facing>.04 && edge<1.6 ? Math.min(1,(1.6-edge)*2.5) : 0
    renderer.setRenderTarget(world)
    renderer.clear()
    renderer.render(scene,camera)
  }

  function render(which, depth = false, target = output) {
    common.debugMode.value = depth ? 6 : 0
    if (which === 'mesh') {
      common.cloudMap.value = meshTextures[0]
      common.shafts.value = meshTextures[1]
      mesh.render(camera,width,height,draw)
    } else {
      common.cloudMap.value = volumeTarget.texture
      common.shafts.value = shaftsTarget.texture
      draw(raymarch,volumeTarget)
      if (common.sunVisible.value>0) draw(shafts,shaftsTarget)
      else { renderer.setRenderTarget(shaftsTarget); renderer.clear() }
    }
    draw(composite,target)
  }

  function coverage(which) {
    render(which,true)
    const image = new Uint8Array(width*height*4)
    renderer.readRenderTargetPixels(output,0,0,width,height,image)
    let covered = 0, opacity = 0
    for(let i=0;i<image.length;i+=4) {
      if(image[i]>25) covered++
      opacity += image[i]/255
    }
    return [covered/(width*height),opacity/(width*height)]
  }

  function dispose() {
    mesh.dispose()
    for (const owned of [triangle,world,output,volumeTarget,shaftsTarget,raymarch,shafts,composite,atlas.texture,box]) owned.dispose()
    scene.traverse(o => { if(o.isMesh) o.material.dispose() })
    renderer.dispose()
    renderer.domElement.remove()
  }
  return {renderer,gl,render,view,coverage,dispose,passSize:[w,h],shaftSize:[Math.max(1,w>>1),Math.max(1,h>>1)],steps:lean?16:28}
}
