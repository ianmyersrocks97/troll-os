import type {Vec3} from '../network/HiveGoreReceiver.ts'
import {torsoScale} from './DummyProfile.mjs'

export function makeDummy(T:any,scene:any,position:Vec3) {
  const root=new T.Group()
  root.position.set(...position)
  root.name='Gore demonstration dummy'
  const shell=new T.MeshStandardMaterial({color:'#694057',roughness:.73})
  const joint=new T.MeshStandardMaterial({color:'#39293f',roughness:.59})
  const eyes=new T.MeshBasicMaterial({color:'#f49394'})
  const unit=new T.BoxGeometry()
  const bulb=new T.IcosahedronGeometry(.5,1)
  function part(name:string,size:Vec3,at:Vec3,material=shell,geometry=unit) {
    const mesh=new T.Mesh(geometry,material)
    mesh.name=name
    mesh.scale.set(...size)
    mesh.position.set(...at)
    mesh.castShadow=true
    mesh.receiveShadow=true
    root.add(mesh)
    return mesh
  }
  const torso=part('dummy torso',[...torsoScale],[0,1.16,0])
  const limbs=[
    {id:'torso',object:torso,size:[...torsoScale] as Vec3,fixed:true},
    {id:'head',object:part('dummy head',[.56,.49,.5],[0,1.79,0],joint,bulb),size:[.56,.49,.5] as Vec3,
      parent:'torso',anchor:[position[0],position[1]+1.55,position[2]] as Vec3}
  ]
  for(const side of [-1,1]) {
    const label=side<0?'left':'right'
    const arm=part(label+' arm',[.25,.65,.3],[side*.6,1.16,.025])
    const leg=part(label+' leg',[.3,.68,.39],[side*.23,.45,0],joint)
    limbs.push({id:label+'Arm',object:arm,size:[.25,.65,.3],parent:'torso',
      anchor:[position[0]+side*.48,position[1]+1.43,position[2]]})
    limbs.push({id:label+'Leg',object:leg,size:[.3,.68,.39],parent:'torso',
      anchor:[position[0]+side*.23,position[1]+.78,position[2]]})
    const eye=new T.Mesh(unit,eyes)
    eye.scale.set(.14,.11,.09)
    eye.position.set(side*.18,.05,.45)
    limbs[1].object.add(eye)
  }
  scene.add(root)
  root.updateMatrixWorld(true)
  let disposed=false
  return {
    root,mesh:torso,limbs,
    dispose() {
      if(disposed) return
      disposed=true
      root.removeFromParent()
      unit.dispose(); bulb.dispose()
      shell.dispose(); joint.dispose(); eyes.dispose()
    }
  }
}
