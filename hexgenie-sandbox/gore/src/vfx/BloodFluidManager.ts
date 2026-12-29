import {FluidSimulation} from 'three-fluid-fx'
import {FluidV3Material} from '../vendor/FluidV3Material.ts'

const TINT=0x8a0303
const FLOOR_TRACKERS=28
const STROKES=14
const SATELLITES=21
const QUAD='varying vec2 p; void main(){ p=uv;gl_Position=vec4(position.xy,0.,1.); }'
const PAINT=/* glsl */`
varying vec2 p;
uniform sampler2D ink, source;
uniform float veil;
uniform bool blendSource, encodedSource;
uniform vec2 inkTexel;
uniform vec4 satellites[${SATELLITES}];
uniform vec2 satelliteScale;
void main(){
  float mass=max(0.,texture2D(ink,p).b);
  float east=texture2D(ink,p+vec2(inkTexel.x,0.)).b;
  float west=texture2D(ink,p-vec2(inkTexel.x,0.)).b;
  float north=texture2D(ink,p+vec2(0.,inkTexel.y)).b;
  float south=texture2D(ink,p-vec2(0.,inkTexel.y)).b;
  vec2 gradient=vec2(east-west,north-south);
  // Ballistic droplets share this draw, so they don't each require a pair
  // of pressure-field splat passes through the fluid solver.
  for(int i=0;i<${SATELLITES};i++) {
    vec4 drop=satellites[i];
    vec2 d=(p-drop.xy)*satelliteScale;
    if(drop.w<=0. || max(abs(d.x),abs(d.y))>=drop.z) continue;
    float rr=drop.z*drop.z;
    float core=max(0.,1.-dot(d,d)/rr);
    float density=drop.w*core*core;
    if(density>mass) {
      mass=density;
      gradient=-8.*drop.w*core*d*inkTexel*satelliteScale/rr;
    }
  }
  vec3 normal=normalize(vec3(-gradient*2.4,.28));
  float spec=pow(max(dot(normal,normalize(vec3(-.54,.46,.66))),0.),13.);
  float lip=smoothstep(.028,.21,length(gradient))*smoothstep(.022,.11,mass)*(1.-smoothstep(.57,1.02,mass));
  float a=smoothstep(.024,.23,mass)*.81*veil;
  vec3 c=mix(vec3(.24,.008,.025),vec3(.067,.002,.012),smoothstep(.095,.64,mass));
  c+=vec3(.56,.24,.19)*spec*lip;
  vec4 original=blendSource?texture2D(source,p):vec4(0.);
  gl_FragColor=blendSource?vec4(mix(original.rgb,c,a),original.a):vec4(c,a);
  if (!encodedSource) {
    #include <colorspace_fragment>
  }
}
`

type Stroke={x:number,y:number,vx:number,vy:number,life:number,seed:number}
type Satellite={x:number,y:number,vx:number,vy:number,life:number,radius:number,strength:number}
const DROPLETS:[number,number,number,number][]=[
  [-.092,.024,.00010,.47],[-.054,.062,.00016,.65],[.024,.085,.00008,.54],
  [.069,.045,.00019,.72],[.108,-.009,.000085,.51],[.063,-.062,.00012,.63],[-.031,-.073,.00013,.59]
]

export class BloodFluidManager {
  T:any
  renderer:any
  group:any
  camera:any
  enabled:boolean
  floorY:number
  floorSize:number
  size:number
  screen:FluidSimulation|null=null
  floor:FluidV3Material|null=null
  floorMesh:any=null
  tracks=new Map<any,number>()
  drops:Stroke[]=Array.from({length:STROKES},()=>({x:0,y:0,vx:0,vy:0,life:0,seed:0}))
  satellites:Satellite[]=Array.from({length:SATELLITES},()=>({x:0,y:0,vx:0,vy:0,life:0,radius:0,strength:0}))
  satelliteHead=0
  dripHead=0
  dropHead=0
  pendingBursts=0
  demoPrimed=false
  warmScreenPresent=false
  tickets:{object:any,life:number}[]=[]
  handTargets=new Map<string,any>()
  veil=0
  floorLife=0
  floorClock=0
  floorX=0
  floorZ=0
  viewTime=0
  screenCamera:any
  screenScene:any
  screenMesh:any
  screenMaterial:any
  uv:any
  dimensions:any

  constructor(T:any,renderer:any,group:any,camera:any,{
    floorY=0,floorSize=20,quality='balanced'
  }:{floorY?:number,floorSize?:number,quality?:string}={}) {
    this.T=T; this.renderer=renderer; this.group=group; this.camera=camera
    this.floorY=floorY; this.floorSize=Math.min(80,Math.max(4,floorSize))
    this.size=quality==='lean' ? 96 : 144
    this.enabled=Boolean(renderer?.getContext()?.getExtension('EXT_color_buffer_float'))
    this.uv=new T.Vector3()
    this.dimensions=new T.Vector2()
  }
  ensureScreen() {
    if(!this.enabled || this.screen) return
    this.screen=new FluidSimulation(this.renderer,{
      simResolution:this.size,dyeResolution:this.size*2,pressureIterations:6,
      densityDissipation:.983,velocityDissipation:.915,curlStrength:9,
      enableVorticity:true,bfecc:false,reflectWalls:false
    })
    this.screenCamera=new this.T.Camera()
    this.screenScene=new this.T.Scene()
    this.screenMaterial=new this.T.ShaderMaterial({vertexShader:QUAD,fragmentShader:PAINT,
      uniforms:{source:{value:null},ink:{value:null},veil:{value:1},blendSource:{value:false},encodedSource:{value:false},
        inkTexel:{value:new this.T.Vector2(1/(this.size*2),1/(this.size*2))},satelliteScale:{value:new this.T.Vector2(1,1)},
        satellites:{value:Array.from({length:SATELLITES},()=>new this.T.Vector4())}},
      depthWrite:false,depthTest:false,toneMapped:false,transparent:true})
    this.screenMesh=new this.T.Mesh(new this.T.PlaneGeometry(2,2),this.screenMaterial)
    this.screenMesh.frustumCulled=false
    this.screenScene.add(this.screenMesh)
  }
  ensureFloor() {
    if(!this.enabled || this.floor) return
    this.floor=new FluidV3Material(this.renderer,this.size,this.size,FLOOR_TRACKERS)
    this.floor.flatSize=new this.T.Vector2(this.floorSize,this.floorSize)
    this.floor.pressureIterations=5
    this.floor.densityDissipation=.018
    this.floor.velocityDissipation=.66
    this.floor.splatThickness=.021
    this.floor.splatForce=.44
    this.floor.swirlIntensity=10
    this.floor.roughness=.26
    this.floor.depthWrite=false
    this.floorMesh=new this.T.Mesh(new this.T.PlaneGeometry(this.floorSize,this.floorSize,24,24).rotateX(-Math.PI/2),this.floor)
    this.floorMesh.position.set(this.floorX,this.floorY+.016,this.floorZ)
    this.floorMesh.visible=false
    this.floorMesh.userData.preserveTexture=true
    this.floorMesh.renderOrder=10
    this.floorMesh.name='Tracked blood puddle'
    this.group.add(this.floorMesh)
  }
  prepareDemo() {
    if(!this.enabled || this.demoPrimed) return
    this.ensureScreen()
    this.ensureFloor()
    const r=this.renderer
    const target=r.getRenderTarget(), face=r.getActiveCubeFace(), mip=r.getActiveMipmapLevel(), auto=r.autoClear
    const tiny=new this.T.WebGLRenderTarget(2,2,{depthBuffer:false})
    const blank=new this.T.DataTexture(new Uint8Array(4),1,1)
    blank.needsUpdate=true
    try {
      this.resizeScreen()
      for(let i=0;i<2;i++) this.screen!.addSplat(.5,.5,0,0,{radius:.0001,color:[0,0,0]})
      this.screen!.step(1/60)
      this.floor!.update(1/30,this.floorMesh)
      this.composite({source:blank,target:tiny})
      r.setRenderTarget(null)
      r.compile(this.screenScene,this.screenCamera)
      const floorScene=new this.T.Scene(), floor=new this.T.Mesh(this.floorMesh.geometry,this.floor)
      floor.frustumCulled=false
      floorScene.add(floor)
      const world=this.group.parent
      floorScene.environment=world.environment
      r.compile(floorScene,this.camera,world)
      // The first ordinary dummy frame can now populate the host's own draw
      // path using transparent dye and a zero-alpha overlay.
      this.floorMesh.visible=true
      this.warmScreenPresent=true
      this.demoPrimed=true
    } finally {
      r.setRenderTarget(target,face,mip)
      r.autoClear=auto
      tiny.dispose()
      blank.dispose()
    }
  }
  resizeScreen() {
    this.renderer.getDrawingBufferSize(this.dimensions)
    const w=Math.max(1,this.dimensions.x), h=Math.max(1,this.dimensions.y)
    this.screen!.resize(Math.min(w,h*4),Math.min(h,w*4))
    this.screenMaterial.uniforms.satelliteScale.value.set(w/h,1)
  }
  track(object:any,ratio=1,color=TINT) {
    if(!this.enabled || this.tracks.has(object)) return false
    this.ensureFloor()
    if(this.tracks.size>=FLOOR_TRACKERS) return false
    this.floor!.track(object,ratio,color)
    this.tracks.set(object,ratio)
    this.floorLife=Math.max(this.floorLife,1.5)
    return true
  }
  untrack(object:any) {
    if(!this.tracks.delete(object)) return
    this.floor?.untrack(object)
  }
  setFloorCenter(x:number,z:number) {
    if(!Number.isFinite(x) || !Number.isFinite(z)) return
    this.floorX=x
    this.floorZ=z
    if(!this.floorMesh) return
    this.floorMesh.position.x=x
    this.floorMesh.position.z=z
  }
  setHands(hands:{id:string,pinching:boolean,position:[number,number,number]}[]) {
    if(!this.floor) return
    const active=new Set<string>()
    for(const hand of hands.slice(0,4)) {
      if(!hand?.pinching || !hand.position?.every(Number.isFinite) ||
         hand.position[1]>this.floorY+1.1 || hand.position[1]<this.floorY-.3) continue
      active.add(hand.id)
      let object=this.handTargets.get(hand.id)
      if(!object) {
        object=new this.T.Object3D()
        this.handTargets.set(hand.id,object)
        this.track(object,.76,TINT)
      }
      object.position.set(...hand.position)
      object.position.y=Math.max(object.position.y,this.floorY+.09)
    }
    for(const [id,object] of this.handTargets) if(!active.has(id)) {
      this.untrack(object)
      this.handTargets.delete(id)
    }
  }
  splatter(position:any,normal:any,force:number) {
    if(!this.enabled) return false
    this.ensureScreen()
    const model=position.clone().applyMatrix4(this.camera.matrixWorldInverse)
    if(model.z < 0) {
      const uv=this.uv.copy(position).project(this.camera)
      const x=(uv.x+1)*.5,y=(uv.y+1)*.5
      if(x>=0 && x<=1 && y>=0 && y<=1 && this.pendingBursts<3) {
        this.pendingBursts++
        const intensity=Math.min(1.5,.38+force*.045)
        const angle=normal.x*.37+normal.z*.21+(this.dropHead%5)*.19
        const co=Math.cos(angle), si=Math.sin(angle)
        for(let i=0;i<3;i++) {
          const t=i-1
          if(i!==1) this.screen!.addSplat(x+t*.011,y+t*.009+t*t*.004,
            (t*.63+normal.x)*intensity*24, (t*.28-.73)*intensity*23,
            {radius:.00055+i*.00011,color:[0,0,intensity]})
          const d=this.drops[this.dropHead++%STROKES]
          Object.assign(d,{x:x+t*.019,y:y+t*.012,vx:t*.016,vy:-.063-i*.023,life:.6+i*.45,seed:i})
        }
        for(const [dx,dy,radius,weight] of DROPLETS) {
          const ox=dx*co-dy*si, oy=dx*si+dy*co
          const u=x+ox, v=y+oy
          if(u<0 || u>1 || v<0 || v>1) continue
          const spot=this.satellites[this.satelliteHead++%SATELLITES]
          Object.assign(spot,{x:u,y:v,vx:ox*.32,vy:oy*.19-.018,life:1.5+weight,
            radius:Math.sqrt(radius)*1.08,strength:intensity*weight})
        }
        this.veil=6
      }
    }
    this.ensureFloor()
    const marker=new this.T.Object3D()
    marker.position.copy(position)
    marker.position.y=Math.max(this.floorY+.1,Math.min(this.floorY+1.2,marker.position.y))
    if(this.track(marker,Math.min(2,.26+force*.052),TINT)) this.tickets.push({object:marker,life:.25})
    return true
  }
  update(dt:number) {
    if(!this.enabled || dt<=0) return
    const previous=this.renderer.getRenderTarget(), face=this.renderer.getActiveCubeFace(), mip=this.renderer.getActiveMipmapLevel()
    const auto=this.renderer.autoClear
    try {
      this.viewTime=this.screen && this.veil>0 ? this.viewTime+dt : 0
      const burstFrame=this.pendingBursts>0
      if(this.screen && this.viewTime>=1/60) {
        this.resizeScreen()
        for(const d of this.drops) {
          if(d.life<=0) continue
          d.life-=this.viewTime
          d.vy-=this.viewTime*.125
          d.y+=d.vy*this.viewTime
          d.x+=(d.vx+Math.sin(d.life*4+d.seed)*.008)*this.viewTime
          if(d.y<0) { d.life=0; continue }
        }
        for(let i=0;i<SATELLITES;i++) {
          const d=this.satellites[i], uniform=this.screenMaterial.uniforms.satellites.value[i]
          if(d.life>0) {
            d.life-=this.viewTime
            d.vy-=this.viewTime*.066
            d.x+=d.vx*this.viewTime
            d.y+=d.vy*this.viewTime
            uniform.set(d.x,d.y,d.radius,d.y>0 ? d.strength*Math.max(0,Math.min(d.life,1)) : 0)
          } else uniform.w=0
        }
        if(!burstFrame) for(let i=0;i<STROKES;i++) {
          const d=this.drops[this.dripHead++%STROKES]
          if(d.life<=0) continue
          this.screen.addSplat(d.x,d.y,d.vx*33,d.vy*41,{radius:.00010+d.seed*.000035,color:[0,0,.071]})
          break
        }
        this.screen.step(this.viewTime)
        this.pendingBursts=0
        this.veil=Math.max(0,this.veil-this.viewTime)
        this.viewTime=0
      }
      for(let i=this.tickets.length-1;i>=0;i--) {
        const t=this.tickets[i]
        t.life-=dt
        if(t.life<=0) { this.untrack(t.object); this.tickets.splice(i,1) }
      }
      this.floorClock+=dt
      if(this.floor && !(this.demoPrimed && burstFrame) && (this.floorLife>0 || this.tracks.size) && this.floorClock>=1/30) {
        this.floorMesh.updateWorldMatrix(true,false)
        this.floor.update(Math.min(this.floorClock,1/25),this.floorMesh)
        this.floorMesh.visible=true
        this.floorLife=Math.max(0,this.floorLife-this.floorClock)
        this.floorClock=0
      }
    } finally {
      this.renderer.setRenderTarget(previous,face,mip)
      this.renderer.autoClear=auto
    }
  }
  composite({source=null,target=null,encoded=false}:{source?:any,target?:any,encoded?:boolean}={}) {
    const blend=Boolean(source)
    if(!this.screen || (!this.veil && !blend && !this.warmScreenPresent)) return false
    if(target?.texture===source) throw new Error('Gore composite requires distinct source and output textures')
    const {renderer:r}=this
    const before=r.getRenderTarget(),face=r.getActiveCubeFace(),mip=r.getActiveMipmapLevel(),auto=r.autoClear
    try {
      const u=this.screenMaterial.uniforms
      u.source.value=source
      u.ink.value=this.screen.densityTexture
      u.blendSource.value=blend
      u.encodedSource.value=blend && encoded
      const texture=this.screen.densityTexture.image
      u.inkTexel.value.set(1/texture.width,1/texture.height)
      u.veil.value=Math.min(1,this.veil/.8)
      r.autoClear=false
      r.setRenderTarget(target)
      r.render(this.screenScene,this.screenCamera)
      this.warmScreenPresent=false
      return true
    } finally {
      r.setRenderTarget(before,face,mip)
      r.autoClear=auto
    }
  }
  clear() {
    this.tracks.clear()
    this.handTargets.clear()
    this.tickets.length=0
    for(const drop of this.drops) drop.life=0
    for(const spot of this.satellites) spot.life=0
    this.veil=this.floorLife=this.floorClock=this.viewTime=0
    this.pendingBursts=0
    this.demoPrimed=false
    this.warmScreenPresent=false
    this.screen?.dispose()
    this.screen=null
    this.screenMesh?.geometry.dispose()
    this.screenMaterial?.dispose()
    this.screenScene=this.screenCamera=this.screenMesh=this.screenMaterial=null
    this.floor?.dispose()
    this.floor=null
    if(this.floorMesh) {
      this.floorMesh.removeFromParent()
      this.floorMesh.geometry.dispose()
      this.floorMesh=null
    }
  }
}
