// DrGirlfriend's measured graph-paper board. The supplied drawing remains the sheet's source art.
import * as THREE from 'three';
import {boardLayout} from './portal-board-layout.mjs';

const ART='/pod/worlds/boards/paper/graph-guide.png';
const FRAME={x0:17/768,y0:17/1344,x1:751/768,y1:1094/1344};
const clamp=(v,a=0,b=1)=>Math.max(a,Math.min(b,v));
const ease=t=>t*t*(3-2*t);
export const PAPER_SECRET={startX:.20,startY:.78,endX:.92,endY:.08,splitMs:850};
export const paperSecretInit=()=>({phase:'idle',id:null,claimId:null,x0:0,y0:0,x:0,y:0,progress:0});
export function paperSeam(s){if(!s||s.phase!=='drag'||s.progress<=0)return null;return {x:s.x-.035,y:s.y+.035,progress:clamp(s.progress)};}
export function paperScissorsAnchor(face,s){
 const progress=s?.phase==='drag'?s.progress:s?.phase==='split'||s?.phase==='done'?1:0;
 const tx=s?.phase==='drag'?s.x:progress?PAPER_SECRET.endX:.03,ty=s?.phase==='drag'?s.y:progress?PAPER_SECRET.endY:.97;
 const angle=.15+Math.abs(Math.sin(progress*10*Math.PI))*.36,reach=face.width/768*1.2*138;
 const targetX=face.left+tx*face.width,targetY=face.top+ty*face.height;
 return {x:targetX-reach*Math.sin(Math.PI/4+angle),y:targetY+reach*Math.cos(Math.PI/4+angle),progress,targetX,targetY,angle};
}
// Face-normalized coordinates. A started scissors pull owns its pointer through release, even if aborted.
export function paperSecret(s,e){
 s=s||paperSecretInit();
 if(e.type==='reset')return paperSecretInit();
 if(s.phase==='split'||s.phase==='done')return s;
 if(e.type==='cancel')return {...paperSecretInit(),claimId:s.claimId};
 if(e.type==='down')return s.phase==='idle'&&e.x<=PAPER_SECRET.startX&&e.y>=PAPER_SECRET.startY?
  {phase:'drag',id:e.id,claimId:e.id,x0:e.x,y0:e.y,x:e.x,y:e.y,progress:0}:s.phase==='idle'?{...s,claimId:null}:s;
 if(e.id!==s.id)return s;
 if(e.type==='move'&&s.phase==='drag'){
  const dx=e.x-s.x0,dy=s.y0-e.y;
  return {...s,x:e.x,y:e.y,progress:clamp(Math.min(dx/(PAPER_SECRET.endX-s.x0),dy/(s.y0-PAPER_SECRET.endY)))};
 }
 if(e.type==='up'&&s.phase==='drag')return s.progress>=.98?{...s,phase:'split',id:null,claimId:e.id}: {...paperSecretInit(),claimId:e.id};
 return s;
}
export const paperLayout=boardLayout;
const polygon=(c,pts)=>{c.beginPath();pts.forEach(([x,y],i)=>c[i?'lineTo':'moveTo'](x,y));c.closePath();};
const zigzag=(n=28)=>Array.from({length:n+1},(_,i)=>{const t=i/n,z=(i%2?1:-1)*.012;return [clamp(t+z),clamp(1-t+z)];});
const ZIG=zigzag();

function imageReady(){return new Promise(resolve=>{const i=new Image();i.onload=()=>resolve(i);i.onerror=()=>resolve(null);i.src=ART;});}
function note(c,x,y,s,size=12){c.font=`${size}px "Courier New", monospace`;c.fillText(s,x,y);}
function annotations(c,f){
 const {left:x,top:y,width:w,height:h}=f,kx=w/768,ky=h/1344;
 c.save();c.translate(x,y);c.scale(kx,ky);c.strokeStyle='rgba(46,56,63,.84)';c.fillStyle='#37434a';c.lineWidth=1.4;c.lineCap='round';
 const line=(a,b,d,e)=>{c.beginPath();c.moveTo(a,b);c.lineTo(d,e);c.stroke();};
 const arrow=(a,b,d,e)=>{line(a,b,d,e);const q=Math.atan2(e-b,d-a);for(const [px,py,angle] of [[a,b,q+Math.PI],[d,e,q]]){line(px,py,px-8*Math.cos(angle-.45),py-8*Math.sin(angle-.45));line(px,py,px-8*Math.cos(angle+.45),py-8*Math.sin(angle+.45));}};
 // Draftsman's scale marks and dimension arrows outside the source drawing's main outlines.
 arrow(38,1134,730,1134);note(c,244,1124,'WIDTH  22.0 cm  +/- 0.2',17);
 c.globalAlpha=.55;arrow(37,34,37,1081);c.save();c.translate(59,934);c.rotate(-Math.PI/2);note(c,0,0,'HEIGHT  31.0 cm  +/- 0.2',16);c.restore();c.globalAlpha=1;
 for(let i=0;i<=20;i++){const xx=38+i*34.6;line(xx,1140,xx,1140+(i%5===0?13:7));}
 line(70,1110,70,1164);line(698,1110,698,1164);
 note(c,41,1191,'FIG. 01 / PORTAL GEOMETRY',19);
 note(c,41,1217,'ellipse: x^2/a^2 + y^2/b^2 = 1',16);
 note(c,41,1242,'A = pi a b    |    scale 1:2',16);
 note(c,41,1275,'2 H2 + O2 -> 2 H2O  [balanced]',16);
 note(c,41,1300,'illustrative reaction',15);
 note(c,41,1324,'yield = actual/theory x 100% = 9/10 x 100% = 90%',13);
 c.restore();
}
function paintScissors2D(c,x,y,k,travel,onlySide=null){
 c.save();c.translate(x,y);c.rotate(-3*Math.PI/4);c.scale(k,k);c.shadowColor='#192632';c.shadowBlur=9;c.shadowOffsetY=4;
 const a=.15+Math.abs(Math.sin(travel*10*Math.PI))*.36;
 for(const side of (onlySide===null?[-1,1]:[onlySide])){
  c.save();c.rotate(side*a);c.fillStyle=side<0?'#aebdc4':'#dce8ed';c.strokeStyle='#667985';c.lineWidth=1.5;
  polygon(c,[[0,0],[side*7,10],[side*3,123],[0,136],...Array.from({length:12},(_,i)=>[side*(i%2?-.8:-4),126-i*9]),[-side*2,15]]);c.fill();c.stroke();
  c.fillStyle='#224753';c.beginPath();c.ellipse(side*20,-52,18,26,side*.2,0,Math.PI*2);c.fill();
  c.fillStyle='#dce9e9';c.beginPath();c.ellipse(side*20,-52,10,17,side*.2,0,Math.PI*2);c.fill();c.restore();
 }
 c.fillStyle='#d8b27b';c.beginPath();c.arc(0,0,7,0,Math.PI*2);c.fill();c.fillStyle='#61717b';c.beginPath();c.arc(0,0,2,0,Math.PI*2);c.fill();c.restore();
}
export function makeScissors(){
 const group=new THREE.Group(),steel=new THREE.MeshStandardMaterial({color:0xb9c9d0,metalness:.83,roughness:.22,side:THREE.DoubleSide}),edge=new THREE.MeshStandardMaterial({color:0xe8f2f4,metalness:.75,roughness:.18,side:THREE.DoubleSide}),grip=new THREE.MeshStandardMaterial({color:0x214754,metalness:.18,roughness:.44}),screw=new THREE.MeshStandardMaterial({color:0xc59e68,metalness:.72,roughness:.29});
 const blades=[];
 for(const side of [-1,1]){
  const arm=new THREE.Group();group.add(arm);blades.push(arm);
  const shape=new THREE.Shape();shape.moveTo(0,0);shape.lineTo(side*7,10);shape.lineTo(side*3,124);shape.lineTo(0,138);
  for(let n=0;n<12;n++)shape.lineTo(side*(n%2?-.8:-4),126-n*9); // decorative pinking teeth along the cutting edge
  shape.lineTo(-side*2,12);shape.closePath();
  const blade=new THREE.Mesh(new THREE.ExtrudeGeometry(shape,{depth:2.6,bevelEnabled:true,bevelThickness:.8,bevelSize:.8,bevelSegments:2}),side<0?edge:steel);blade.position.z=side<0?4:1;arm.position.z=side<0?1:-48;arm.add(blade); // left blade rides above; opposing blade sits behind the paper
  const spine=new THREE.Mesh(new THREE.BoxGeometry(3,71,4),steel);spine.position.set(side*1,-30,side<0?4:1);arm.add(spine);
  const ring=new THREE.Mesh(new THREE.TorusGeometry(19,7,8,30),grip);ring.scale.set(side<0?.88:1,side<0?1.15:1.32,1);ring.position.set(side*20,-54,5);ring.rotation.z=side*.14;arm.add(ring);
  const ferrule=new THREE.Mesh(new THREE.CylinderGeometry(6,7,12,12),steel);ferrule.rotation.x=Math.PI/2;ferrule.position.set(side*5,-13,5);arm.add(ferrule);
 }
 const rivet=new THREE.Mesh(new THREE.CylinderGeometry(6,6,3,20),screw);rivet.rotation.x=Math.PI/2;rivet.position.z=9;group.add(rivet);
 const slot=new THREE.Mesh(new THREE.BoxGeometry(5,1,1),steel);slot.position.z=11;group.add(slot);
 group.rotation.z=-Math.PI/4;
 group.userData={blades,materials:[steel,edge,grip,screw]};return group;
}

export async function createPaperBoard(host,{flat=false}={}){
 const art=await imageReady();
 const canvas=document.createElement('canvas');canvas.className='portal-board-canvas';canvas.setAttribute('aria-hidden','true');canvas.style.cssText='position:absolute;inset:0;display:block;width:100%;height:100%';
 const sheet=document.createElement('canvas'),sc=sheet.getContext('2d');let g=null,renderer=null,scene=null,camera=null,texture=null,plane=null,scissors=null;
 if(flat)g=canvas.getContext('2d');
 else{
  renderer=new THREE.WebGLRenderer({canvas,alpha:true,antialias:true,powerPreference:'low-power'});renderer.setPixelRatio(Math.min(devicePixelRatio||1,1.5));renderer.setClearColor(0,0);
  scene=new THREE.Scene();camera=new THREE.OrthographicCamera(0,1,0,-1,.1,1000);camera.position.z=400;
  scene.add(new THREE.HemisphereLight(0xffffff,0x51616b,2));const lamp=new THREE.DirectionalLight(0xffffff,2);lamp.position.set(-100,150,250);scene.add(lamp);
  texture=new THREE.CanvasTexture(sheet);texture.colorSpace=THREE.SRGBColorSpace;texture.minFilter=THREE.LinearFilter;
  plane=new THREE.Mesh(new THREE.PlaneGeometry(1,1),new THREE.MeshBasicMaterial({map:texture,transparent:true,alphaTest:.01,depthWrite:true,depthTest:true}));plane.position.z=-15;plane.renderOrder=1;scene.add(plane);
  scissors=makeScissors();scissors.position.z=15;scene.add(scissors);
 }
 host.append(canvas);
 let width=1,height=1,face=paperLayout(1,1),raf=0,disposed=false,paused=false,cutState=null,hole=null,secret=paperSecretInit(),splitAt=0,awarded=false;
 const fingers=new Map(),glue=[];
 const rect=()=>{const b=host.getBoundingClientRect(),f=paperLayout(b.width,b.height);return {left:b.left+f.left,top:b.top+f.top,width:f.width,height:f.height};};
 const norm=(x,y)=>{const r=rect();return {x:(x-r.left)/r.width,y:(y-r.top)/r.height};};
 const path=(poly,f)=>poly.map(([u,v])=>[f.left+u*f.width,f.top+v*f.height]);
 function sheetContent(c){
  if(art)c.drawImage(art,face.left,face.top,face.width,face.height);
  else{c.fillStyle='#fafaf4';c.fillRect(face.left,face.top,face.width,face.height);c.strokeStyle='#b9d5e1';for(let x=face.left;x<face.left+face.width;x+=face.width/24){c.beginPath();c.moveTo(x,face.top);c.lineTo(x,face.top+face.height);c.stroke();}for(let y=face.top;y<face.top+face.height;y+=face.width/24){c.beginPath();c.moveTo(face.left,y);c.lineTo(face.left+face.width,y);c.stroke();}}
  annotations(c,face);
 }
 function drawGlue(c,now){
  for(let i=glue.length-1;i>=0;i--){const p=glue[i],age=now-p.t;if(age>2700){glue.splice(i,1);continue;}
   const alpha=(1-age/2700)*.92,x=face.left+p.x*face.width,y=face.top+p.y*face.height,r=Math.max(3,face.width*.009);
   c.save();c.globalAlpha=alpha;c.shadowColor='#798a9b';c.shadowBlur=r*.9;c.shadowOffsetY=r*.55;c.fillStyle='#f4f6f1';c.beginPath();c.arc(x,y,r,0,Math.PI*2);c.fill();
   c.shadowBlur=0;c.shadowOffsetY=0;c.fillStyle='#fff';c.beginPath();c.ellipse(x-r*.28,y-r*.3,r*.42,r*.22,-.5,0,Math.PI*2);c.fill();c.restore();
  }
 }
 function drawCut(c,now){
  if(!cutState)return;
  const {poly,color,t0,ms}=cutState,p=clamp((now-t0)/ms),pts=path(poly,face);
  // A soft approaching shadow precedes the colored paper, then the piece settles and opens the tunnel.
  if(p>=.83)return;
  c.save();polygon(c,pts);c.shadowColor='#1e2530';c.shadowBlur=18*(1-p)+5;c.shadowOffsetX=9*(1-p);c.shadowOffsetY=16*(1-p);c.fillStyle='rgba(20,24,30,.34)';c.fill();c.restore();
  if(p>=.17&&p<.83){c.save();c.translate(0,-(1-ease(clamp((p-.17)/.66)))*Math.min(110,face.height*.16));polygon(c,pts);c.fillStyle=color||'#d47296';c.shadowColor='#222';c.shadowBlur=12;c.shadowOffsetY=7;c.fill();c.strokeStyle='rgba(255,255,255,.65)';c.lineWidth=2;c.stroke();c.restore();}
 }
 function sheetDraw(now){
  if(!sc)return;sc.setTransform(1,0,0,1,0,0);sc.clearRect(0,0,sheet.width,sheet.height);const scale=sheet.width/width;sc.setTransform(scale,0,0,scale,0,0);
  const split=secret.phase==='split'||secret.phase==='done';
  if(split){
   const q=ease(clamp((now-splitAt)/PAPER_SECRET.splitMs)),gap=q*face.width*.12,edge=path(ZIG,face);
   for(const [side,poly,shift] of [[-1,[[0,0],[1,0],...ZIG.slice().reverse()],[-gap,-gap*.35]],[1,[[0,1],...ZIG,[1,1]],[gap,gap*.35]]]){
    sc.save();sc.translate(...shift);polygon(sc,path(poly,face));sc.clip();sheetContent(sc);sc.restore();
   }
   sc.save();sc.strokeStyle='#f9fbef';sc.lineWidth=2;sc.setLineDash([3,4]);polygon(sc,edge);sc.stroke();sc.restore();
  }else{
   sheetContent(sc);
  }
  drawGlue(sc,now);drawCut(sc,now);
  if(secret.phase==='drag'&&secret.progress>0){
   const seam=paperSeam(secret),steps=Math.max(2,Math.ceil(seam.progress*48));
   sc.save();sc.beginPath();for(let i=0;i<=steps;i++){const t=i/steps,z=i&&i<steps?(i%2?1:-1)*.004:0,u=secret.x0+(seam.x-secret.x0)*t+z,v=secret.y0+(seam.y-secret.y0)*t+z;const x=face.left+u*face.width,y=face.top+v*face.height;i?sc.lineTo(x,y):sc.moveTo(x,y);}
   sc.strokeStyle='#38342d';sc.lineWidth=Math.max(2.5,face.width*.011);sc.lineCap='round';sc.lineJoin='round';sc.stroke();sc.translate(0,-1);sc.strokeStyle='#fff9e8';sc.lineWidth=Math.max(1,face.width*.003);sc.stroke();sc.restore();
  }
  const opening=hole||(cutState&&now>=cutState.t0+cutState.ms*.83?cutState.poly:null);
  if(opening&&!split){sc.save();sc.globalCompositeOperation='destination-out';polygon(sc,path(opening,face));sc.fill();sc.restore();}
 }
 function scissorsPose(now){
  const {x,y,progress:p,angle}=paperScissorsAnchor(face,secret),k=face.width/768*1.2;
  if(scissors){scissors.position.set(x,-y,0);scissors.scale.set(k,k,1);scissors.userData.blades[0].rotation.z=-angle;scissors.userData.blades[1].rotation.z=angle;scissors.visible=secret.phase!=='done'&&!cutState&&!hole;}
  else if(g&&!cutState&&!hole){paintScissors2D(g,x,y,k,p,1);}
 }
 function render(now=performance.now()){
  raf=0;if(disposed||paused)return;
  const awardNow=secret.phase==='split'&&now-splitAt>=PAPER_SECRET.splitMs&&!awarded;
  if(awardNow){secret={...secret,phase:'done'};awarded=true;}
  sheetDraw(now);
  if(g){g.setTransform(1,0,0,1,0,0);g.clearRect(0,0,canvas.width,canvas.height);if(secret.phase!=='done'&&!cutState&&!hole){g.save();g.scale(canvas.width/width,canvas.height/height);const {x,y,progress:p}=paperScissorsAnchor(face,secret),k=face.width/768*1.2;paintScissors2D(g,x,y,k,p,-1);g.restore();}g.drawImage(sheet,0,0);g.save();g.scale(canvas.width/width,canvas.height/height);scissorsPose(now);g.restore();}
  else{texture.needsUpdate=true;scissorsPose(now);renderer.render(scene,camera);}
  if(cutState&&now>=cutState.t0+cutState.ms){hole=cutState.poly;cutState.resolve();cutState=null;}
  if(awardNow)window.dispatchEvent(new CustomEvent('myr5:portal-secret',{detail:{board:'paper'}}));
  if(glue.length||cutState||secret.phase==='split'||secret.phase==='drag')wake();
 }
 function wake(){if(!raf&&!disposed&&!paused)raf=requestAnimationFrame(render);}
 function layout(box={width:host.clientWidth,height:host.clientHeight}){
  if(!box.width||!box.height)return;width=box.width;height=box.height;face=paperLayout(width,height);
  const s=Math.min(devicePixelRatio||1,1.5);sheet.width=Math.max(1,Math.round(width*s));sheet.height=Math.max(1,Math.round(height*s));
  if(g){canvas.width=sheet.width;canvas.height=sheet.height;}else{renderer.setSize(width,height,false);camera.left=0;camera.right=width;camera.top=0;camera.bottom=-height;camera.updateProjectionMatrix();plane.scale.set(width,height,1);plane.position.set(width/2,-height/2,-15);}
  for(const [key,value] of Object.entries(face))host.style.setProperty('--face-'+key,value+'px');wake();
 }
 const observer=new ResizeObserver(entries=>layout(entries.at(-1).contentRect));observer.observe(host);layout();
 function press(id,x,y){if(disposed||paused)return;const p=norm(x,y),old=fingers.get(id);if(!old){fingers.set(id,p);secret=paperSecret(secret,{type:'down',id,...p});}
  else{fingers.set(id,p);secret=paperSecret(secret,{type:'move',id,...p});if(secret.id!==id){const dist=Math.hypot((p.x-old.x)*face.width,(p.y-old.y)*face.height),steps=Math.min(30,Math.max(1,Math.ceil(dist/Math.max(3,face.width*.008))));for(let i=1;i<=steps;i++)glue.push({x:old.x+(p.x-old.x)*i/steps,y:old.y+(p.y-old.y)*i/steps,t:performance.now()});}}
  if(glue.length>700)glue.splice(0,glue.length-700);wake();
 }
 function release(id){fingers.delete(id);const before=secret.phase;secret=paperSecret(secret,{type:'up',id});if(before==='drag'&&secret.phase==='split')splitAt=performance.now();wake();}
 function cut(poly,color,ms=867){
  if(cutState)cutState.resolve();
  if(!Array.isArray(poly)||poly.length<3)return Promise.resolve();
  if(ms<=0){hole=poly;cutState=null;wake();return Promise.resolve();}
  return new Promise(resolve=>{cutState={poly,color,t0:performance.now(),ms,resolve};wake();});
 }
 function heal(){if(cutState){cutState.resolve();cutState=null;}hole=null;glue.length=0;secret=paperSecretInit();splitAt=0;fingers.clear();wake();}
 function pause(){paused=true;cancelAnimationFrame(raf);raf=0;fingers.clear();if(secret.phase==='drag'||secret.phase==='split'){secret=paperSecretInit();splitAt=0;}if(cutState){cutState.resolve();cutState=null;}}
 function resume(){paused=false;wake();}
 function dispose(){if(disposed)return;pause();disposed=true;observer.disconnect();canvas.remove();if(renderer){plane.geometry.dispose();plane.material.dispose();texture.dispose();scissors.traverse(o=>o.geometry?.dispose?.());scissors.userData.materials.forEach(m=>m.dispose());renderer.dispose();}}
 return {canvas,glContext:renderer?.getContext()||null,background:'#202d35',ink:false,faceRect:rect,patternRect:()=>{const r=rect();return {left:r.left+FRAME.x0*r.width,top:r.top+FRAME.y0*r.height,width:(FRAME.x1-FRAME.x0)*r.width,height:(FRAME.y1-FRAME.y0)*r.height};},press,release,cancel(id){fingers.delete(id);secret=paperSecret(secret,{type:'cancel',id});wake();},claims:id=>secret.claimId===id,cut,heal,pause,resume,dispose};
}
