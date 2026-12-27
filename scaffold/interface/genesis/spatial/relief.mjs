// The theatre has a far painted cyclorama, a middle astrolabe and a front
// proscenium. In a still projection all planes share a fixed viewpoint. An
// oblique view moves them independently, without distorting a face or pose.
import {drawPose,poseRect} from './boards.mjs'
import {reliefRect} from './relief-pack.mjs'

const TAU=Math.PI*2
const gold='#e5b371',copper='#8c5740'
function dice(seed){
  let v=seed
  return ()=>((v=Math.imul(1664525,v)+1013904223>>>0)/4294967296)
}
function arc(c,x,y,r,s,col,width=1.5,a=0,b=TAU){
  c.beginPath()
  c.ellipse(x,y,r,s,0,a,b)
  c.strokeStyle=col;c.lineWidth=width;c.stroke()
}
function star(c,x,y,size,tint){
  c.fillStyle=tint
  c.beginPath();c.moveTo(x-size,y);c.lineTo(x-size*.16,y-size*.2)
  c.lineTo(x,y-1.6*size);c.lineTo(x+size*.16,y-size*.2)
  c.lineTo(x+size,y);c.lineTo(x+size*.16,y+size*.2)
  c.lineTo(x,y+1.6*size);c.lineTo(x-size*.16,y+size*.2)
  c.closePath();c.fill()
}
function glow(c,x,y,r,col){
  const g=c.createRadialGradient(x,y,0,x,y,r)
  g.addColorStop(0,col);g.addColorStop(1,col.slice(0,7)+'00')
  c.fillStyle=g;c.fillRect(x-r,y-r,2*r,2*r)
}

export function drawHorizon(c,{guide,scene,images,focus},u=0,v=0,gl=false){
  c.save()
  const sky=c.createLinearGradient(0,0,0,660)
  sky.addColorStop(0,'#090617');sky.addColorStop(.42,guide.shadow+'4a')
  sky.addColorStop(.72,guide.light+'80');sky.addColorStop(1,'#0b0718')
  c.fillStyle='#060411';c.fillRect(0,0,1200,675)
  c.fillStyle=sky;c.fillRect(0,0,1200,675)
  c.translate(-u*32,-v*16)
  if(images){
    const {uv}=guide.frames[scene-1]
    const span=gl?452:473
    const left=600-span*uv[2]/uv[3]/2
    c.globalAlpha=gl?.86:.77
    c.drawImage(images.panorama,...uv,left,gl?62:70,1200-left*2,span)
    if(gl&&focus!=='scenes'){             // behind the lit temple a scene needs more light to be told from the next one
      c.globalCompositeOperation='lighter';c.globalAlpha=.55
      c.drawImage(images.panorama,...uv,left,62,1200-left*2,span)
      c.globalCompositeOperation='source-over'
    }
    c.globalAlpha=1
  }
  const night=c.createLinearGradient(0,0,0,675)
  night.addColorStop(0,'#070415');night.addColorStop(.27,'#08021712')
  night.addColorStop(.55,'#0a061100');night.addColorStop(.82,'#090412ec')
  night.addColorStop(1,'#04040a')
  c.fillStyle=night;c.fillRect(-50,-30,1300,750)
  glow(c,648,314,328,guide.shadow+'37')
  const rand=dice(1271+scene*72)
  for(let i=0;i<380;i++){
    const x=rand()*1280-40,y=rand()*(gl?375:445),s=rand()
    if(s>.975)star(c,x,y,rand()*4+2,'#ffdca1')
    else{c.fillStyle=s>.73?'#daaff5':'#9777b6';c.fillRect(x,y,s*2+1,s*2+1)}
  }
  c.restore()
}

function orrery(c,x,y,r,col){
  c.save();c.translate(x,y)
  const d=dice(182)
  for(const i of [.70,.77,.935,.97,1])arc(c,0,0,i*r,i*r,i===.97?gold:col+'a8',i===.77?3:1.5)
  for(let i=0;i<96;i++){
    c.rotate(TAU/96)
    c.fillStyle=i%8===0?'#fed990':i%4===0?'#cc905b':'#ad8c7a'
    c.fillRect(-1.35,-r*.969,2.7,r*(i%8===0?.143:i%4===0?.087:.041))
    if(i%8===0)star(c,0,-r*1.01,i%24===0?10:6,gold)
    if(i%8===4){
      const phase=d()*3+3
      arc(c,0,-r*.85,phase,phase,'#dfaf7b',2)
    }
  }
  c.restore()
}

// The hundreds of small leaf glows belong to a single plane. Reuse just
// this guide's plane while the camera, expression, or backdrop changes.
const treePlanes=new WeakMap()
function livingTree(c,x,y,scale,guide){
  let plane=treePlanes.get(c)
  if(plane?.guide!==guide){
    const image=document.createElement('canvas')
    image.width=800;image.height=600
    const pen=image.getContext('2d',{willReadFrequently:true})
    pen.translate(400,500)
    paintTree(pen,guide)
    plane={guide,image}
    treePlanes.set(c,plane)
  }
  c.drawImage(plane.image,x-400*scale,y-500*scale,800*scale,600*scale)
}
function paintTree(c,guide){
  c.save()
  const random=dice(49)
  glow(c,5,-204,210,guide.shadow+'54')
  orrery(c,0,-200,192,guide.light)
  c.lineCap='round'
  function branch(x0,y0,angle,len,level){
    const x1=x0+Math.cos(angle)*len,y1=y0+Math.sin(angle)*len
    const sway=(random()-.5)*len*.69
    c.beginPath();c.moveTo(x0,y0)
    c.quadraticCurveTo((x0+x1)*.5+sway,(y0+y1)*.5+sway*.33,x1,y1)
    c.strokeStyle=level>4?'#4a253e':'#7b4b61'
    c.lineWidth=1.2+level*level*.47;c.stroke()
    c.strokeStyle=level>3?'#b98255':'#fac980';c.lineWidth=1.5+level*.68;c.stroke()
    if(level===0){
      glow(c,x1,y1,21,guide.shadow+'40')
      for(let i=0;i<5;i++){
        c.save()
        c.translate(x1+random()*31-15,y1+random()*25-14)
        c.rotate(random()*2.7-.1)
        c.fillStyle=[guide.shadow,'#71449b','#bb81d3','#9255a7','#f7ad87'][random()*5|0]
        c.beginPath();c.ellipse(0,0,2+random()*3,6+random()*6,0,0,TAU);c.fill();c.restore()
      }
      if(random()<.25)star(c,x1,y1,4+random()*5,'#ffe4a7')
    }else{
      branch(x1,y1,angle-.25-random()*.67,len*(.65+random()*.17),level-1)
      branch(x1,y1,angle+.25+random()*.62,len*(.69+random()*.14),level-1)
    }
  }
  branch(0,0,-1.75,101,6)
  branch(7,-66,-1.31,95,5)
  branch(5,-81,-.8,77,4)
  for(let k=0;k<16;k++){
    c.strokeStyle=k%2?'#b27b67':'#744865'
    c.lineWidth=3+random()*4
    c.beginPath();c.moveTo(-8+random()*13,-54)
    c.quadraticCurveTo(0,-7,random()*111-57,random()*12);c.stroke()
  }
  c.restore()
}

function stand(c,x,y,w,h){
  const g=c.createLinearGradient(x-w,0,x+w,0)
  for(const [p,v] of [[0,'#271638'],[.25,'#68425b'],[.65,'#281935'],[1,'#110e20']])g.addColorStop(p,v)
  c.fillStyle=g;c.fillRect(x-w*.64,y,w*1.28,h)
  for(const s of [1,.63]){
    c.fillStyle=g;c.beginPath();c.ellipse(x,y+h,w*s,w*s*.21,0,0,TAU);c.fill()
    arc(c,x,y+h,w*s,w*s*.21,copper,3)
  }
  for(let i=-4;i<5;i++){
    c.fillStyle=i%2?'#865744':'#3b2243'
    c.fillRect(x+i*w*.135,y,4,h)
  }
  for(const inc of [18,6,0]){
    c.fillStyle=g;c.beginPath();c.ellipse(x,y+inc,w,w*.21,0,0,TAU);c.fill()
    arc(c,x,y+inc,w,w*.21,inc===0?gold:copper,2.8)
  }
  arc(c,x,y,w*.87,w*.16,copper,2)
}

function book(c,x,y){
  c.save();c.translate(x,y)
  glow(c,0,-14,93,'#eba85863')
  for(const s of [-1,1]){
    c.save();c.scale(s,1)
    for(let k=3;k>=0;k--){
      c.beginPath();c.moveTo(0,k*3);c.quadraticCurveTo(25,-11+k*3,52,-4+k*3)
      c.lineTo(45,-34+3*k);c.quadraticCurveTo(22,-43+3*k,0,-29+3*k);c.closePath()
      c.fillStyle=['#ffdc99','#94512e','#ce9054','#60264d'][k];c.fill()
    }
    for(let i=0;i<4;i++){
      c.beginPath();c.moveTo(6,-26+i*5);c.quadraticCurveTo(24,-34+i*5,39,-29+i*5)
      c.strokeStyle='#6f452e';c.lineWidth=2.2;c.stroke()
    }
    c.restore()
  }
  star(c,0,3,9,'#fff7b0');c.restore()
}

function portrait(c,images,guide,emotion,x,y,height){
  const uv=poseRect(guide,emotion)
  const w=height*uv[2]/uv[3]
  c.save()
  glow(c,x,y-height*.55,height*.66,guide.shadow+'56')
  c.beginPath();c.ellipse(x,y-height*.43,w*.49,height*.51,0,0,TAU)
  c.fillStyle='#05030dd9';c.fill()
  if(images){
    c.globalCompositeOperation='screen'
    drawPose(c,images.portrait,guide,emotion,x-w/2,y-height,w,height)
    c.globalAlpha=.41
    drawPose(c,images.portrait,guide,emotion,x-w/2,y-height,w,height)
  }else{
    // No external asset recovery. A broken board leaves a named constellation.
    orrery(c,x,y-height*.55,height*.27,guide.light)
    star(c,x,y-height*.55,height*.17,guide.light)
  }
  c.restore()
}

function relic(c,state,x,y,scale){
  const {guide,images}=state
  c.save();c.translate(x,y);c.scale(scale,scale)
  glow(c,0,0,156,guide.light+'31')
  orrery(c,0,0,119,guide.shadow)
  if(images){
    const [sx,sy,sw,sh]=guide.relic
    const fit=190/Math.max(sw,sh)
    c.save()
    c.beginPath();c.ellipse(0,0,105,105,0,0,TAU);c.clip()
    c.fillStyle='#06040c';c.fillRect(-107,-107,214,214)
    c.globalCompositeOperation='screen'
    c.drawImage(images.panorama,sx,sy,sw,sh,-sw*fit/2,-sh*fit/2,sw*fit,sh*fit)
    c.restore()
  }else star(c,0,0,55,gold)
  c.restore()
}

// The still edition is laid out like the frontispiece of a star atlas.
// All four stops occupy the same territories as the walkable stage.
function drawPlate(c,state,extreme){
  const {guide,scene,emotion,images}=state
  const rand=dice(6711+scene)
  c.save()
  c.fillStyle='#080510';c.fillRect(0,0,1200,675)
  if(images){
    const uv=guide.frames[scene-1].uv
    c.globalAlpha=extreme?.69:.94
    c.drawImage(images.panorama,...uv,0,0,1200,253)
    const tint=c.createLinearGradient(0,0,0,255)
    tint.addColorStop(0,'#090416bb');tint.addColorStop(.75,'#09041613');tint.addColorStop(1,'#080510')
    c.globalAlpha=1;c.fillStyle=tint;c.fillRect(0,0,1200,255)
  }
  const line=(x1,y1,x2,y2,color,width=1.6)=>{
    c.beginPath();c.moveTo(x1,y1);c.lineTo(x2,y2);c.strokeStyle=color;c.lineWidth=width;c.stroke()
  }
  // Fine ruled lines, registration marks and the profile's ten scene notches.
  for(const y of [32,638])for(const d of [0,7])line(34,y+d,1166,y+d,d?'#7e4b57':gold,d?1:2)
  for(let i=0;i<10;i++){
    const x=915+i*22
    if(scene===i+1)star(c,x,616,8,'#ffe3a1')
    else arc(c,x,616,3,3,'#a47473',2.1)
  }
  for(let j=0;j<265;j++){
    const x=rand()*1200,y=rand()*657,size=rand()
    if(size>.92)star(c,x,y,1+size*4,'#ffd1a3')
    else{c.fillStyle=size>.55?'#a17bb6':'#63375e';c.fillRect(x,y,1+size*2,1+size*2)}
  }
  const gx=extreme?274:266
  c.fillStyle='#0a0613'
  c.beginPath();c.ellipse(gx,319,232,270,0,0,TAU);c.fill()
  orrery(c,gx,309,225,guide.shadow)
  if(extreme){
    // Copper-hatched aureole, with individual rays chosen from a fixed seed.
    for(let i=0;i<170;i++){
      const a=i*TAU/170,inner=181+rand()*31,outer=228+rand()*52
      line(gx+inner*Math.cos(a),309+inner*Math.sin(a),gx+outer*Math.cos(a),309+outer*Math.sin(a),
        i%4===0?'#e7ab60':i%3?'#a474af':'#593768',i%7?1.1:3)
    }
  }
  portrait(c,images,guide,emotion,gx,566,extreme?510:484)
  c.fillStyle='#0a0613'
  c.beginPath();c.ellipse(673,327,190,202,0,0,TAU);c.fill()
  livingTree(c,673,488,.875,guide)
  for(const y of [493,498,505])line(541,y,810,y,'#a8755d')
  for(const x of [955,1003,1051])line(x,41,x,208+Math.abs(1003-x),x===1003?gold:'#925681',2.45)
  relic(c,state,1003,318,1.12)
  for(const x of [563,789,1003]){
    line(x,516,x,579,'#915270',1.6)
    star(c,x,577,5,gold)
  }
  c.save()
  c.translate(636,561);c.scale(1.35,1.35);book(c,0,0);c.restore()
  c.restore()
  return {guide:[gx/1200,.818],tree:[.56,.535],book:[.53,.84],prop:[.836,.665]}
}

export function drawRelief(c,state,tilt,layout){
  const {guide,scene,images,emotion,style}=state
  const layered=style==='2.5D'
  const x=layered?tilt.x:0,y=layered?tilt.y:0
  const extreme=style==='Extreme ASCII'
  if(!layered&&layout==='home')return drawPlate(c,state,extreme)
  drawHorizon(c,state,x,y)
  // A fan of concentric reflections converges at the floor.
  c.save()
  c.translate(x*21,y*9)
  for(let i=1;i<15;i++){
    const r=40+i*52
    arc(c,632,559,r,r*.219,i%4===0?'#b98861':'#663d78',i%4===0?2.4:1)
  }
  for(let k=0;k<24;k++){
    const t=k*TAU/24
    c.beginPath();c.moveTo(632+Math.cos(t)*252,559+Math.sin(t)*55)
    c.lineTo(632+Math.cos(t)*754,559+Math.sin(t)*171)
    c.strokeStyle='#532d5c';c.lineWidth=1.5;c.stroke()
  }
  if(layout==='overview'){
    stand(c,600,571,205,96)
    livingTree(c,600,566,1.19,guide)
    c.restore()
    return {}
  }
  const treeX=678,treeY=496
  glow(c,treeX,treeY-195,305,'#060419d9')
  stand(c,treeX,treeY,161,118)
  livingTree(c,treeX,treeY,.94,guide)
  if(layered){
    for(let j=0;j<2;j++){
      const dx=70+1050*j
      c.fillStyle='#170f26';c.fillRect(dx-14,69,28,446)
      c.fillStyle='#64426a'
      for(let k=0;k<4;k++)c.fillRect(dx-13+k*8,79,3,424)
      for(let k=0;k<5;k++){
        const w=38+k*3
        c.fillStyle=k%2===0?'#714365':'#c58654'
        c.fillRect(dx-w/2,79-k*6,w,5);c.fillRect(dx-w/2,499+k*6,w,5)
      }
      arc(c,dx+100*(1-j*2),105,100,84,'#9a6958',6,Math.PI,TAU)
    }
  }
  c.restore()
  c.save()
  c.translate(x*42,y*17)
  stand(c,1003,487,100,115)
  relic(c,state,1003,314,1)
  book(c,611,533)
  c.restore()
  c.save()
  c.translate(x*60,y*20)
  const px=279
  orrery(c,px,289,195,guide.shadow)
  stand(c,px,561,155,78)
  if(state.relief&&!images){
    const [sx,sy,sw,sh]=reliefRect(guide,state.heldPose??emotion)
    const scale=534/sh,w=sw*scale
    c.fillStyle='#020206da';c.beginPath();c.ellipse(px,559,146,27,0,0,TAU);c.fill()
    glow(c,px,298,307,'#0d0515fc')
    c.globalCompositeOperation='screen'
    c.drawImage(state.relief,sx,sy,sw,sh,px-w/2,41+(state.lift??0),w,534)
  }else portrait(c,images,guide,state.heldPose??emotion,px,551+(state.lift??0),475)
  c.restore()
  c.save()
  c.translate(x*75,y*33)
  const noise=dice(48)
  for(let i=0;i<36;i++){
    const sx=noise()*1320-60,sy=noise()*535
    const col=noise()<.6?'#b881e9':'#ffbd78'
    star(c,sx,sy,1+noise()*4,col)
  }
  c.restore()
  return {
    guide:[(px+x*60)/1200,(548+y*20)/675],
    tree:[(treeX+x*21)/1200,(295+y*9)/675],
    prop:[(1003+x*42)/1200,(414+y*17)/675],
    book:[(611+x*42)/1200,(552+y*17)/675]
  }
}
