// The same sealed embedded geometry on the desktop and the spatial surface.
// A CPU depth buffer also works on a kiosk with WebGL disabled. No asset URLs,
// scripts, decoders, object metadata, or external resources are ever resolved.
import {button,el,row} from './controls.mjs'

function requireMesh(ok) { if(!ok)throw Error('This model needs a different preview. The verified file is still available to save.') }

export function readGeometry(bytes) {
  requireMesh(bytes instanceof Uint8Array && bytes.length>=28 && bytes.length<=32*1024*1024)
  const view=new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength), u=i=>view.getUint32(i,true)
  const n=u(12),start=n+28
  requireMesh(u(0)===0x46546c67&&u(4)===2&&u(8)===bytes.length&&u(16)===0x4e4f534a&&
    n<=4*1024*1024&&start<bytes.length&&u(24+n)===0x004e4942&&start+u(20+n)===bytes.length)
  const doc=JSON.parse(new TextDecoder().decode(bytes.subarray(20,20+n)))
  requireMesh(doc.buffers?.length===1&&!doc.buffers[0].uri&&!doc.images?.length&&
    doc.meshes?.length>0&&doc.meshes.length<=256&&!doc.nodes?.some(t=>t.matrix||t.rotation||t.translation||t.scale))
  function accessor(index,shape) {
    const a=doc.accessors?.[index],v=doc.bufferViews?.[a?.bufferView]
    const Type=({5121:Uint8Array,5123:Uint16Array,5125:Uint32Array,5126:Float32Array})[a?.componentType]
    const lanes={SCALAR:1,VEC3:3,VEC4:4}[a?.type]
    requireMesh(Type&&lanes&&shape.includes(a.type)&&Number.isSafeInteger(a.count)&&a.count>0&&!a.sparse&&v?.buffer===0)
    const at=v.byteOffset??0,delta=a.byteOffset??0,step=lanes*Type.BYTES_PER_ELEMENT,size=step*a.count
    requireMesh([at,delta,v.byteLength,size].every(v=>Number.isSafeInteger(v)&&v>=0)&&
      (!v.byteStride||v.byteStride===step)&&delta+size<=v.byteLength&&start+at+v.byteLength<=bytes.length)
    return {data:new Type(bytes.buffer,bytes.byteOffset+start+at+delta,a.count*lanes),lanes,count:a.count}
  }
  let vertices=0,triangles=0
  const parts=[],min=[Infinity,Infinity,Infinity],max=[-Infinity,-Infinity,-Infinity]
  const flower=doc.meshes.some(m=>/^Petal-\d+$/.test(m.name))
  for(const mesh of doc.meshes)for(const prim of mesh.primitives) {
    requireMesh((prim.mode??4)===4&&parts.length<300)
    const points=accessor(prim.attributes.POSITION,['VEC3']), faces=accessor(prim.indices,['SCALAR'])
    requireMesh(points.data instanceof Float32Array&&!(faces.data instanceof Float32Array)&&faces.count%3===0)
    vertices+=points.count;triangles+=faces.count/3
    requireMesh(vertices<=550000&&triangles<=400000)
    const rgb=doc.materials?.[prim.material]?.pbrMetallicRoughness?.baseColorFactor??[.65,.55,.34,1]
    const colors=prim.attributes.COLOR_0===undefined?null:accessor(prim.attributes.COLOR_0,['VEC3','VEC4'])
    requireMesh(!colors||colors.count===points.count)
    const pos=new Float32Array(points.data.length),pigment=new Uint8ClampedArray(pos.length)
    for(let i=0;i<pos.length;i++){
      const axis=i%3, v=points.data[i]  // The exporters already converted the mesh to glTF Y-up.
      requireMesh(Number.isFinite(v))
      min[axis]=Math.min(min[axis],v);max[axis]=Math.max(max[axis],v);pos[i]=v
      const c=colors?colors.data[Math.floor(i/3)*colors.lanes+axis]:rgb[axis]
      pigment[i]=colors?.data instanceof Uint8Array?c:255*Math.pow(Math.max(0,c),1/2.2)
    }
    for(const index of faces.data)requireMesh(index<points.count)
    parts.push({pos,pigment,indices:faces.data,screen:new Float32Array(pos.length)})
  }
  const center=min.map((a,i)=>(a+max[i])/2)
  let radius=0
  for(const {pos} of parts) {
    for(let i=0;i<pos.length;i++)pos[i]-=center[i%3]
    for(let i=0;i<pos.length;i+=3)radius=Math.max(radius,pos[i]**2+pos[i+1]**2+pos[i+2]**2)
  }
  requireMesh(triangles&&radius>0&&Number.isFinite(radius))
  return {parts,triangles,radius:Math.sqrt(radius),flower,flat:max[1]-min[1]<.35*(max[0]-min[0])}
}

// Draw on demand, including on machines without a GPU. Bound pixel work for
// pathological geometry, and never allocate based on an untrusted image size.
export function project(scene,w,h,yaw,pitch,zoom,perspective){
  const rgba=new Uint8ClampedArray(w*h*4),depth=new Float32Array(w*h).fill(-Infinity)
  const sy=Math.sin(yaw),cy=Math.cos(yaw),sp=Math.sin(pitch),cp=Math.cos(pitch)
  const scale=.44*Math.min(w,h)*zoom,inv=1/scene.radius
  let budget=24_000_000
  for(const {pos,pigment,indices,screen:v} of scene.parts){
    for(let i=0;i<pos.length;i+=3){
      const x=pos[i]*inv,y=pos[i+1]*inv,z=pos[i+2]*inv
      const rx=x*cy+z*sy,rz=z*cy-x*sy,ry=y*cp-rz*sp,d=rz*cp+y*sp
      const size=perspective?scale/(1-.2*d):scale
      v[i]=w*.5+rx*size;v[i+1]=h*.5-ry*size;v[i+2]=d*scale
    }
    for(let i=0;i<indices.length;i+=3){
      const a=indices[i]*3,b=indices[i+1]*3,c=indices[i+2]*3
      const x=v[a],y=v[a+1],z=v[a+2],dx=v[b]-x,dy=v[b+1]-y,dz=v[b+2]-z
      const ex=v[c]-x,ey=v[c+1]-y,ez=v[c+2]-z
      const nx=dy*ez-dz*ey,ny=dz*ex-dx*ez,nz=dx*ey-dy*ex
      if(Math.abs(nz)<1e-6)continue
      const left=Math.max(0,Math.floor(Math.min(x,v[b],v[c]))),right=Math.min(w-1,Math.ceil(Math.max(x,v[b],v[c])))
      const top=Math.max(0,Math.floor(Math.min(y,v[b+1],v[c+1]))),bottom=Math.min(h-1,Math.ceil(Math.max(y,v[b+1],v[c+1])))
      if(left>right||top>bottom)continue
      budget-=(right-left+1)*(bottom-top+1)
      requireMesh(budget>=0)
      const len=Math.sign(nz)/Math.hypot(nx,ny,nz)
      const light=Math.max(0,(-.39*nx-.64*ny+.66*nz)*len)
      const rim=Math.pow(1-Math.min(1,nz*len),3)*80
      const lit=.43+.73*light, shine=35*light**8+rim
      const r=lit*(pigment[a]+pigment[b]+pigment[c])/3+shine
      const g=lit*(pigment[a+1]+pigment[b+1]+pigment[c+1])/3+shine*.95
      const blue=lit*(pigment[a+2]+pigment[b+2]+pigment[c+2])/3+shine*.85
      for(let j=top;j<=bottom;j++)for(let k=left;k<=right;k++){
        const sx=k+.5-x,sy=j+.5-y,u=(sx*ey-sy*ex)/nz,t=(dx*sy-dy*sx)/nz
        if(u<0||t<0||u+t>1)continue
        const p=j*w+k,d=z+u*dz+t*ez
        if(d<=depth[p])continue
        depth[p]=d
        rgba[4*p]=r;rgba[4*p+1]=g;rgba[4*p+2]=blue;rgba[4*p+3]=255
      }
    }
  }
  return rgba
}

export function modelView(bytes) {
  const scene=readGeometry(bytes)
  const canvas=el('canvas',{className:'modelView',width:680,height:420,tabIndex:0,
    'aria-label':'Model preview. Drag to turn, use arrow keys to rotate, plus and minus to zoom.'})
  const ctx=canvas.getContext('2d')
  let yaw=-.6,pitch=.51,zoom=1,mode='3D',drag=null,raf=0
  const caption=el('small',{className:'quiet'},scene.triangles.toLocaleString()+' triangles · Drag to rotate')
  function draw(){
    raf=0
    try{
      const pixels=project(scene,canvas.width,canvas.height,yaw,pitch,zoom,mode==='3D')
      ctx.putImageData(new ImageData(pixels,canvas.width,canvas.height),0,0)
    }catch{caption.textContent='This model is too complex to preview. Save the verified file to keep it.'}
  }
  const paint=()=>{if(!raf)raf=requestAnimationFrame(draw)}
  const buttons=['2D','2.5D','3D'].map(name=>button(name,()=>select(name)))
  function select(name){
    mode=name;zoom=scene.flower&&name==='3D'?1.14:1;yaw=name==='2D'?0:-.6
    pitch=name==='2D'?(scene.flat?Math.PI/2:0):name==='2.5D'?.616:scene.flower?.88:.51
    for(const b of buttons)b.setAttribute('aria-pressed',String(b.textContent===mode))
    paint()
  }
  function rotate(x,y){yaw+=x;pitch=Math.min(1.56,Math.max(-1.56,pitch+y));paint()}
  function resize(v){zoom=Math.max(.5,Math.min(2.6,zoom*v));paint()}
  canvas.onpointerdown=e=>{drag=[e.clientX,e.clientY];canvas.setPointerCapture(e.pointerId)}
  canvas.onpointermove=e=>{
    if(!drag)return
    rotate((e.clientX-drag[0])*.012,(e.clientY-drag[1])*.012)
    drag=[e.clientX,e.clientY]
  }
  canvas.onlostpointercapture=canvas.onpointercancel=canvas.onpointerup=()=>{drag=null}
  canvas.onkeydown=e=>{
    const cmd={ArrowLeft:()=>rotate(-.15,0),ArrowRight:()=>rotate(.15,0),ArrowDown:()=>rotate(0,.15),
      ArrowUp:()=>rotate(0,-.15),'+':()=>resize(1.2),'-':()=>resize(.833),Home:()=>select(mode)}[e.key]
    if(cmd){e.preventDefault();e.stopPropagation();cmd()}
  }
  select(mode)
  return el('div',{className:'modelTools'},canvas,row(...buttons,button('−',()=>resize(.833)),button('+',()=>resize(1.2)),button('Reset view',()=>select(mode))),caption)
}
