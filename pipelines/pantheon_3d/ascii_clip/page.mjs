// The new gods, moving, through HIVE's own room and engraved glyph press. Nothing here is part of the app.
import * as THREE from 'spatial-three'
import {GLTFLoader} from 'spatial-loader'
import {createTemple} from 'hive/spatial/temple.mjs'
import {createPress,sizeFor} from 'hive/spatial/ink.mjs'
import {drawHorizon} from 'hive/spatial/relief.mjs'
import {GUIDES} from 'hive/spatial/boards.mjs'

const SECONDS=3,W=1920,H=1080,SIZE=1.32,FLOOR=.18
const {sin,cos,PI,max}=Math
const ease=t=>t*t*(3-2*t),up=(a,b,t)=>ease(Math.min(1,Math.max(0,(t-a)/(b-a))))
// x, z, facing, act. Walkers cover ground at the speed of their stride.
const CAST={
  daedalus:[-3.8,1.75,.22,'inspect'],hermes:[-2.86,3.0,.14,'wave'],athena:[-1.66,1.8,.1,'walk','spear'],
  poseidon:[-.55,2.75,.02,'command','trident'],hera:[.62,2.35,-.04,'bless'],hephaestus:[1.72,2.75,-.12,'walk','hammer'],
  apollo:[2.78,2.2,-.16,'sing'],loki:[3.72,2.65,-.26,'scheme']}
const ACTS={          // seconds -> [left arm lower, left swing, left elbow bend, right arm lower, right swing, right elbow bend]; degrees
  walk:(t,s)=>[-38,22*s,-14,-34,-20-6*s,-62],
  command:t=>[25+62*up(.5,1.3,t)+5*sin(t*5),-10,-20,-28,-26,-66],
  wave:t=>[78,-8,-26+0*t,-40,10,-12,20*sin(t*11)],
  bless:t=>[-6+30*up(.2,1.5,t),-30,-24,-6+30*up(.2,1.5,t),-30,-24],
  inspect:t=>[-34,-34-8*sin(t*3),-70,-36,-24+9*sin(t*3),-62],
  sing:t=>[34+16*sin(t*3.2),-24,-22,-30+10*sin(t*3.2),-30,-60],
  scheme:t=>[-36,-38+4*sin(t*4),-88,-30+44*up(1,1.9,t),-20,-58]}
const rad=PI/180

function pose(god,t){
  const {bone,act,phase,root}=god,stride=act==='walk'||act==='command'?1:.42,s=sin(t*2*PI*.95+phase)
  const turn=(name,x=0,y=0,z=0)=>bone[name].rotation.set(x*rad,y*rad,z*rad)   // every bone rests unrotated, so these are plain body axes
  const [ll,ls,le,rl,rs,re,wag=0]=ACTS[act](t,s)
  turn('L_UpperArm',ls,0,ll);turn('R_UpperArm',rs,0,-rl)
  turn('L_LowerArm',le,0,(act==='wave'||act==='command')?28+wag:0);turn('R_LowerArm',re)
  const c=cos(t*2*PI*.95+phase)
  turn('L_UpperLeg',-20*stride*s-3);turn('R_UpperLeg',20*stride*s-3)
  turn('L_LowerLeg',4+30*stride*max(0,c));turn('R_LowerLeg',4+30*stride*max(0,-c))
  turn('L_Foot',8*stride*s-4);turn('R_Foot',-8*stride*s-4)
  turn('C_Hips',0,5*stride*s);bone.C_Hips.position.y=god.hip-.012-.02*stride*Math.abs(s)
  turn('C_Spine',2,-4*stride*s,1.5*c*stride);turn('C_Chest',1.5*sin(t*2.4+phase),-3*stride*s)
  turn('C_Neck',-2);turn('C_Head',-2+3*sin(t*2+phase),god.look*up(.3,1.4,t)+4*sin(t*1.6+phase))
  root.position.z=god.z+(stride===1?.62:.22)*t
  if(god.item){          // upright in the fist whatever the arm does
    root.updateMatrixWorld(true)
    const hand=bone.R_Hand.getWorldPosition(new THREE.Vector3())
    const fist=hand.clone().sub(bone.R_LowerArm.getWorldPosition(new THREE.Vector3())).setLength(.12*SIZE).add(hand)
    god.item.position.set(fist.x,fist.y-god.grip,fist.z)
    god.item.rotation.set(.05*s,god.root.rotation.y,.03*c)
  }
}

async function start(){
  await Promise.all([document.fonts.load('700 40px JetBrains')])
  const canvas=document.createElement('canvas');document.body.append(canvas)
  const press=createPress(canvas)
  const size=sizeFor(W,H,'3D','Fine');press.resize(size)
  const gl=document.createElement('canvas')
  const renderer=new THREE.WebGLRenderer({canvas:gl,alpha:true,antialias:true,preserveDrawingBuffer:true})
  renderer.setClearColor(0,0);renderer.setSize(size.cols*size.cw,size.rows*size.ch,false)
  const scene=new THREE.Scene(),room=createTemple(THREE,{god:'poseidon'});scene.add(room.root)
  const camera=new THREE.PerspectiveCamera(30,W/H,.12,70)
  // The room's own lights are aimed at one guide on the left: add the same warm key and lilac rim across the whole line.
  const key=new THREE.DirectionalLight(0xffe0c0,2.7);key.position.set(-2,5,9)
  const rim=new THREE.DirectionalLight(0xbfa1ff,3.6);rim.position.set(-3,5,-5)
  scene.add(key,rim)
  const loader=new GLTFLoader(),gods=[]
  await Promise.all(Object.entries(CAST).map(async([name,[x,z,face,act,item]],i)=>{
    const g=await loader.loadAsync('/glb/god_'+name+'.glb'),root=g.scene,bone={}
    root.traverse(o=>{if(o.isBone)bone[o.name.replace('J_Bip_','')]=o;if(o.isMesh)o.frustumCulled=false})
    root.scale.setScalar(SIZE);root.position.set(x,FLOOR,z);root.rotation.y=face;scene.add(root)
    const god={name,root,bone,act,z,phase:i*1.7,look:-x*4,hip:bone.C_Hips.position.y}
    if(item){
      god.item=(await loader.loadAsync('/glb/item_'+name+'_'+item+'.glb')).scene
      const [thin,long,grip]={trident:[.52,.95,1.12],spear:[.72,1,1.2],hammer:[.72,.72,.24]}[item]
      god.item.scale.set(SIZE*thin,SIZE*long,SIZE*thin);god.grip=grip;scene.add(god.item)
    }
    gods.push(god)
  }))
  const guide=GUIDES.find(g=>g.id==='poseidon'),a=new THREE.Vector3(),b=new THREE.Vector3()
  window.frame=(t,plain=false,save=true)=>{
    for(const god of gods)pose(god,t)
    const k=ease(t/SECONDS)
    camera.position.copy(a.set(-3.0,1.7,8.6)).lerp(b.set(.5,2.05,12.9),k)
    camera.lookAt(a.set(-1.55,1.85,2.3).lerp(b.set(0,1.95,2.3),k))
    renderer.render(scene,camera)
    const c=press.ctx
    c.setTransform(c.canvas.width/1200,0,0,c.canvas.height/675,0,0)
    drawHorizon(c,{guide,scene:1,images:null},(k-.5)*.6,0,true)
    c.drawImage(gl,0,0,1200,675)
    const info=press.print({palette:'Engraved',exposure:1.3})
    if(!save)return {info}
    return {info,url:(plain?c.canvas:canvas).toDataURL('image/png').slice(22)}
  }
  window.frame(0);window.ready=true
}
start().catch(e=>{window.failed=String(e.stack||e)})
