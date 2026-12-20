// Ten measured panels form a rotating exhibition drum. The same frame index
// drives the camera-facing 2.5D plates, the flat view, and the original room.
const step=Math.PI/5
const radius=3.39
export const reelIndex=(selected,delta)=>1+((selected-1+delta)%10+10)%10
export const reelDistance=(from,to)=>((to-from+15)%10)-5

// The projection is drawn into a sample buffer with a non-square pixel ratio.
// Correct the frame proportions against the visible stage, not the buffer.
export function drawReel(c,s,tilt){
  const layered=s.style==='2.5D'
  const hits={}
  const unit=Math.min(113,1200/(5.65*s.aspect))
  const height=unit*675*s.aspect/1200
  c.save()
  c.fillStyle='#080510';c.fillRect(0,0,1200,675)
  if(!s.images){c.restore();return hits}
  for(const side of [-1,1]){
    const x=600+side*unit*5.05
    c.fillStyle='#68465c';c.fillRect(x-1,0,3,675)
    for(let i=0;i<33;i++){
      c.fillStyle=i%4?'#98624d':'#e2b681'
      c.fillRect(x-2,18+20*i,i%4?5:9,i%4?3:4)
    }
  }
  for(const off of [-2,2,-1,1,0]){
    const slot=reelIndex(s.scene,off)
    const {print:uv}=s.guide.frames[slot-1]
    const depth=Math.abs(off+s.turn)
    const scale=layered?1-.128*depth:1
    const w=unit*9.78*scale,h=height*9.78*uv[3]/uv[2]*scale
    const x=600+(layered?tilt.x*(41-depth*23):0)
    const y=337.5+height*(off+s.turn)*(layered?1.95:2.06)+(layered?tilt.y*(19-depth*23):0)
    const l=x-w/2,t=y-h/2
    hits['scene:'+slot]=[x/1200,y/675,w/2400,h/1350]
    c.save()
    c.globalAlpha=1-.45*Math.min(1,depth)
    c.fillStyle='#261827';c.fillRect(l-11,t-10,w+22,h+20)
    c.strokeStyle='#9b644d';c.lineWidth=4;c.strokeRect(l-8,t-7,w+16,h+14)
    c.strokeStyle='#f7ce8e';c.lineWidth=2;c.strokeRect(l-3,t-3,w+6,h+6)
    c.drawImage(s.images.prints,...uv,l,t,w,h)
    for(const x0 of [l-7,l+w+7])for(const y0 of [t-6,t+h+6]){
      c.fillStyle='#ffe0a5';c.beginPath();c.arc(x0,y0,5,0,Math.PI*2);c.fill()
    }
    c.restore()
  }
  c.restore()
  return hits
}

// One texture from the already-decoded local sheet. UVs exclude the sheet
// borders and captions. Each brass case is a physical mesh behind its print.
export function createReel(THREE,guide,image){
  const scene=new THREE.Scene()
  const camera=new THREE.PerspectiveCamera(33,1.7,.1,55)
  const drum=new THREE.Group()
  drum.position.z=-radius
  scene.add(drum)
  const sheet=new THREE.Texture(image)
  sheet.colorSpace=THREE.SRGBColorSpace
  sheet.generateMipmaps=false
  sheet.minFilter=sheet.magFilter=THREE.LinearFilter
  sheet.needsUpdate=true
  const faces=[],casings=[]
  const brass=new THREE.MeshStandardMaterial({color:0xc38e5e,metalness:.36,roughness:.52})
  // Hide the bright backs of the opposite cases between adjacent frames.
  const core=new THREE.Mesh(new THREE.CylinderGeometry(radius-.3,radius-.3,10.04,40),
    new THREE.MeshStandardMaterial({color:0x211327,roughness:.9}))
  core.rotation.z=Math.PI/2
  drum.add(core)
  const handle=new THREE.CylinderGeometry(.235,.235,11.65,16)
  const axle=new THREE.Mesh(handle,brass)
  axle.rotation.z=Math.PI/2
  drum.add(axle)
  const end=new THREE.CylinderGeometry(.43,.43,.21,16)
  for(const side of [-1,1]){
    const hub=new THREE.Mesh(end,brass)
    hub.rotation.z=Math.PI/2
    hub.position.x=side*5.48
    drum.add(hub)
  }
  for(const frame of guide.frames){
    const [x,y,w,h]=frame.print
    const angle=(frame.index-1)*step
    const mount=new THREE.Group()
    mount.position.set(0,-radius*Math.sin(angle),radius*Math.cos(angle))
    mount.rotation.x=angle
    drum.add(mount)
    const print=new THREE.PlaneGeometry(10,10*h/w)
    const uv=print.attributes.uv
    for(let k=0;k<uv.count;k++){
      uv.setXY(k,(x+.5+uv.getX(k)*(w-1))/image.width,
        1-(y+.5+(1-uv.getY(k))*(h-1))/image.height)
    }
    const face=new THREE.Mesh(print,new THREE.MeshBasicMaterial({map:sheet}))
    const casing=new THREE.Mesh(new THREE.BoxGeometry(10.16,10*h/w+.14,.105),brass)
    casing.position.z=-.058
    face.userData.slot=frame.index
    mount.add(casing,face)
    faces.push(face);casings.push(casing)
  }
  const fill=new THREE.HemisphereLight(0xffe7d5,0x644485,1.16)
  const key=new THREE.DirectionalLight(0xffce99,2.64)
  key.position.set(-1.5,3,4)
  scene.add(fill,key)
  const ray=new THREE.Raycaster()
  return {
    image,
    draw(renderer,s,tilt){
      camera.aspect=s.aspect
      const distance=Math.max(5.65,11.36/s.aspect)/(2*Math.tan(Math.PI*33/360))
      const yaw=tilt.x*.255
      camera.position.set(Math.sin(yaw)*distance,tilt.y*-1.65,Math.cos(yaw)*distance+s.entrance*1.5)
      camera.lookAt(0,0,0)
      camera.updateProjectionMatrix()
      drum.rotation.x=(1-s.scene+s.turn)*step
      for(const face of faces){
        const depth=Math.abs(reelDistance(s.scene,face.userData.slot)+s.turn)
        face.material.color.setScalar(1.42-1.04*Math.min(1,depth))
      }
      renderer.render(scene,camera)
    },
    pick(x,y){
      ray.setFromCamera({x:x*2-1,y:1-2*y},camera)
      const hit=ray.intersectObjects(faces,false)[0]
      return hit?'scene:'+hit.object.userData.slot:null
    },
    dispose(){
      for(const face of faces){face.geometry.dispose();face.material.dispose()}
      for(const casing of casings)casing.geometry.dispose()
      core.geometry.dispose();core.material.dispose()
      handle.dispose();end.dispose();brass.dispose();sheet.dispose();scene.clear()
    }
  }
}
