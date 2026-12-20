// Every link leads to a view. These strings are closed Genesis panel IDs,
// never names supplied by a pack. Destructive or unavailable operations have
// no binding here. A separate, explicit user gesture opens the native panel.
export const HOME='slot:place:P01'
export const MEMORY='slot:place:P05'
const names=Object.freeze({
  above:['Crown','Home and results'],center:['Trunk','Work and memory'],
  below:['Roots','Storage and resources'],edge:['Boundary','Permissions']
})
const routes={
  P01:['settings','phone','clock','messages'],
  P02:['workorders','planning'], P03:['docs','learning'],
  P04:['forge','photo2','pipeline3d','audio','mediagen','gameforge','avatarstudio','motionstudio','teachstudio'],
  P05:['docs','memory','files'], P06:['work','control'],P07:['holding'],
  P08:[], P09:['learning'],P10:['controls'],P11:['sensors'],
  P12:['resources','models'],P13:['inspect'],P14:['projection','coverage'],
  D01:['photo2','nle','audio','mediagen'],D02:['work','office'],D03:['docs','files'],
  D04:['docs','learning'],D05:['gameforge','skills'],D06:['utils'],
  D07:['planning'],D08:['forge','pipeline3d','studio3d'],D09:['messages','comms','voice']
}
const titles={
  P01:'The desk, the four launch menus and the live channel.',
  P02:'Review work in progress and scheduled routines.',
  P03:'Follow a question to a document or a research workspace.',
  P04:'Choose a craft or follow a branch into its studio.',
  P05:'Review a source and its saved quote side by side.',
  P06:'Review outputs and the controls for an existing task.',
  P07:'See which items are still available for recovery.',
  P08:'Permanent removal is unavailable from this view. Nothing has been erased.',
  P09:'Review the learning workspace and its sandbox checks.',
  P10:'Check the access rules that govern the current workspace.',
  P11:'Review open requests. Selecting this place grants no access.',
  P12:'Inspect resources and the limits on local work.',
  P13:'See what the system can learn in the background.',
  P14:'Review completed checks and the evidence behind them.',
  D01:'Work with local photos, recordings and footage.',
  D02:'Draft text or inspect documents in Office.',
  D03:'Find a passage in Notes or look for a local file.',
  D04:'Compare sources, prepare a checklist or study a topic.',
  D05:'Review a project or explore available development skills.',
  D06:'Open the local calculators and conversion tools.',
  D07:'Review projects, milestones and recurring work.',
  D08:'Try materials or inspect a 3D project.',
  D09:'Open a conversation or the local voice controls.'
}
export const keyOf=id=>id.split(':').at(-1)
export const routesFor=id=>routes[keyOf(id)]??[]
export const description=id=>titles[keyOf(id)]??''
export const labelFor=region=>names[region]?.[0]
export const regionNote=region=>names[region]?.[1]
export const allSlots=w=>[...w.places,...w.domains]
export const recordFor=(world,id)=>allSlots(world).find(p=>p.id===id)
export const parentOf=(world,id)=>recordFor(world,id)?.parent??id

// A workspace visits one of the objects already in the room. Its camera
// bearing is bound to a slot, never to the current guide or translated title.
const shots={
  P02:['book',-.21],P03:['tree',.14],P04:['prop',-.23],P05:['book',.16],
  P06:['guide',-.14],P07:['book',.32],P08:['book',-.34],P09:['tree',-.24],
  P10:['prop',.25],P11:['guide',-.27],P12:['tree',.32],P13:['tree',-.34],
  P14:['guide',.24],D01:['prop',.09],D02:['book',.03],D03:['book',-.09],
  D04:['tree',.02],D05:['prop',-.11],D06:['tree',-.12],D07:['book',.26],
  D08:['prop',.36],D09:['guide',.04]
}
export function workspaceShot(id){
  const spec=shots[keyOf(id)]
  return spec?{target:spec[0],orbit:spec[1]}:null
}

// Keep a touch target inside the stage as the camera moves. Only displace
// a label when its measured box would obscure another touch target.
export function placeMarkers(items,width,height){
  const placed=[]
  const within=(n,h,edge)=>Math.max(h+2,Math.min(edge-h-2,n))
  for(const {point,w,h} of items){
    const tx=point[0]*width,ty=point[1]*height+h/2-11
    const halfW=w/2,halfH=h/2
    const xs=[tx],ys=[ty]
    for(const p of placed){
      xs.push(p.x-p.hw-halfW-4,p.x+p.hw+halfW+4)
      ys.push(p.y-p.hh-halfH-4,p.y+p.hh+halfH+4)
    }
    let cost=Infinity,best
    for(const cx of xs)for(const cy of ys){
      const x=within(cx,halfW,width),y=within(cy,halfH,height)
      let value=(x-tx)**2+(y-ty)**2
      for(const p of placed){
        const dx=Math.max(0,halfW+p.hw+3-Math.abs(x-p.x))
        const dy=Math.max(0,halfH+p.hh+3-Math.abs(y-p.y))
        value+=dx*dy*10000
      }
      if(value<cost){best={x,y,hw:halfW,hh:halfH};cost=value}
    }
    placed.push(best)
  }
  return placed
}

// The four named roots have fixed angles. The stable numeric place ID sets
// its angle within the region even if a restricted edition omits a sibling.
const angles={above:-90,center:180,below:90,edge:0}
export function branchLayout(world,region=null){
  const nodes=world.regions.filter(r=>world.places.some(p=>p.region===r))
  const pos=(a,r=1)=>{
    const rad=a*Math.PI/180
    return [.5+r*.33*Math.cos(rad),.496+r*.326*Math.sin(rad)]
  }
  if(region===null)return nodes.map(r=>({id:r,title:labelFor(r),hint:regionNote(r),
    slots:world.places.filter(p=>p.region===r),point:pos(angles[r])}))
  return world.places.filter(p=>p.region===region).map(p=>{
    const index=Number(keyOf(p.id).slice(1))
    // Every stop has a durable bearing. Theme or edition cannot rotate it.
    const angle=[0,-151,-90,-21,40,135,29,-148,-71,-12,-160,20,71,147,201][index]
    return {id:p.id,title:p.title,hint:keyOf(p.id),slots:world.domains.filter(d=>d.parent===p.id),point:pos(angle)}
  })
}

export function drawLinks(c,nodes,tilt){
  const points={}
  c.save()
  c.fillStyle='#0804179e';c.fillRect(0,0,1200,675)
  const center=[600+tilt.x*20,335+tilt.y*10]
  for(const {point:[px,py],id,slots} of nodes){
    const k=1.0+(py-.5)*.28
    const x=px*1200+tilt.x*25*k,y=py*675+tilt.y*10*k
    points[id]=[x/1200,y/675]
    const middleX=(x+center[0])*.5,middleY=(y+center[1])*.5
    for(let i=-1;i<=1;i++){
      c.beginPath()
      c.moveTo(...center)
      c.bezierCurveTo(middleX-26*i,center[1]+i*55,middleX+i*86,middleY,x,y)
      c.lineWidth=i===0?4:1.8;c.strokeStyle=i===0?'#fcc477':'#ae71e0'
      c.stroke()
    }
    for(let i=0;i<slots.length;i++){
      const a=(i-(slots.length-1)/2)*.35
      const bearing=Math.atan2(y-center[1],x-center[0])+a
      const xx=x+Math.cos(bearing)*102,yy=y+Math.sin(bearing)*73
      c.beginPath();c.moveTo(x,y);c.lineTo(xx,yy)
      c.lineWidth=2;c.strokeStyle='#bf7cea';c.stroke()
      c.beginPath();c.arc(xx,yy,5,0,Math.PI*2);c.fillStyle='#fee3a9';c.fill()
    }
    c.beginPath();c.arc(x,y,41,0,Math.PI*2);c.lineWidth=2.5;c.strokeStyle='#fac675';c.stroke()
  }
  c.restore()
  return points
}
