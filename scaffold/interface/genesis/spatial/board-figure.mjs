// A guide's own board drawing, standing in the 3D room. The drawing is cut from its
// black ground and swelled into a shallow relief, so it turns with the camera.
// Used where no admitted 3D pack exists; the plinth of the local sculpture stays.
import {poseRect} from './boards.mjs'

const HEIGHT=3.62,COLS=44,ROWS=52
// 1 inside the figure, 0 outside. Dark cloth inside the outline is kept: only black that
// reaches the top or a side of the crop is background.
export function silhouette(data,w,h,floor=22){
  const n=w*h,light=new Float32Array(n),soft=new Float32Array(n),out=new Uint8Array(n)
  for(let i=0;i<n;i++)light[i]=Math.max(data[i*4],data[i*4+1],data[i*4+2])
  const R=2
  for(let y=0;y<h;y++)for(let x=0;x<w;x++){
    let sum=0,c=0
    for(let v=Math.max(0,y-R);v<=Math.min(h-1,y+R);v++)for(let u=Math.max(0,x-R);u<=Math.min(w-1,x+R);u++){sum+=light[v*w+u];c++}
    soft[y*w+x]=sum/c
  }
  const stack=[],visit=i=>{if(!out[i]&&soft[i]<floor){out[i]=1;stack.push(i)}}
  for(let x=0;x<w;x++)visit(x)
  for(let y=0;y<h;y++){visit(y*w);visit(y*w+w-1)}
  while(stack.length){
    const i=stack.pop(),x=i%w
    if(x)visit(i-1);if(x<w-1)visit(i+1);if(i>=w)visit(i-w);if(i<n-w)visit(i+w)
  }
  return Uint8Array.from(out,v=>1-v)
}
// City-block distance to the outline, in pixels.
export function depthOf(mask,w,h){
  const d=Float32Array.from(mask,v=>v?1e4:0)
  for(let i=0;i<d.length;i++)if(d[i])d[i]=Math.min(d[i],1+(i%w?d[i-1]:0),1+(i>=w?d[i-w]:0))
  for(let i=d.length-1;i>=0;i--)if(d[i])d[i]=Math.min(d[i],1+(i%w<w-1?d[i+1]:0),1+(i<d.length-w?d[i+w]:1e4))
  return d
}

// The nearest hit the viewer can really see: three.js also reports hidden meshes and the clear parts of a cut-out.
export const firstShown=hits=>hits.find(({object,uv})=>{
  for(let o=object;o;o=o.parent)if(!o.visible)return false
  return object.userData.solid?.(uv)??true
})

export function createBoardFigure(THREE,{guide,image}){
  const root=new THREE.Group(),poses=new Map()
  root.name='Board figure'
  function build(emotion){
    const [sx,sy,w,h]=poseRect(guide,emotion)
    const canvas=document.createElement('canvas');canvas.width=w;canvas.height=h
    const c=canvas.getContext('2d',{willReadFrequently:true})
    c.drawImage(image,sx,sy,w,h,0,0,w,h)
    const px=c.getImageData(0,0,w,h),mask=silhouette(px.data,w,h),depth=depthOf(mask,w,h)
    // Half-length drawings dissolve into the plinth instead of ending in a straight cut.
    for(let i=0;i<mask.length;i++)px.data[i*4+3]=mask[i]?255*Math.min(1,depth[i]/2,(h-1-(i/w|0))/14):0
    c.putImageData(px,0,0)
    const map=new THREE.CanvasTexture(canvas)
    map.colorSpace=THREE.SRGBColorSpace
    const geometry=new THREE.PlaneGeometry(HEIGHT*w/h,HEIGHT,COLS,ROWS),at=geometry.attributes.position,uv=geometry.attributes.uv
    for(let i=0;i<at.count;i++){
      const x=Math.min(w-1,uv.getX(i)*w|0),y=Math.min(h-1,(1-uv.getY(i))*h|0)
      at.setZ(i,.46*Math.sqrt(Math.min(1,depth[y*w+x]/(w*.2))))
    }
    const material=new THREE.MeshBasicMaterial({map,transparent:true,alphaTest:.08})
    material.color.setScalar(1.5)
    const mesh=new THREE.Mesh(geometry,material)
    mesh.userData.solid=({x,y})=>px.data[(Math.min(h-1,(1-y)*h|0)*w+Math.min(w-1,x*w|0))*4+3]>=255*material.alphaTest
    mesh.position.set(0,.26+HEIGHT/2,.1)
    root.add(mesh)
    return mesh
  }
  return {root,image,
    pose(emotion){
      if(!poses.has(emotion))poses.set(emotion,build(emotion))
      for(const [key,mesh] of poses)mesh.visible=key===emotion
    },
    dispose(){
      for(const mesh of poses.values()){mesh.geometry.dispose();mesh.material.map.dispose();mesh.material.dispose()}
      poses.clear();root.removeFromParent()
    }}
}
