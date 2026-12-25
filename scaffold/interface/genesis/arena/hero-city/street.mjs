// What the town looks like up close: walls with rooms behind the windows, wet streets that carry the lights, all worked out in the shader
// from where a point is. Night colours after MOM Inc.'s city (city-pin-b42edd3/src/world/city/towers.ts, street.ts).
import * as THREE from 'spatial-three'
import {N, CELL, ROAD, EDGE, KERB} from './maze.mjs'
import {RING, patch, shadowOf} from './kit.mjs'

const f = x => Number(x).toFixed(3)
const DRESS = RING + /* glsl */`
varying vec4 vWall;flat varying vec4 vLook;flat varying vec3 vNo,vSize,vSkin;varying vec3 vUnit;flat varying float vInner;uniform float uTime;
vec3 gBase,gGlow;float gRough,gMetal;
vec3 hueOf(float h){return .55+.45*cos(6.2832*(h+vec3(0.,.33,.67)));}
float band(float x,float a,float b,float w){return smoothstep(a-w,a+w,x)*(1.-smoothstep(b-w,b+w,x));}
void dress(){
 float seed=vLook.x,style=floor(vLook.y+.5);bool sideways=abs(vNo.x)>abs(vNo.z);float across=sideways?vSize.z:vSize.x;
 vec2 m=vec2(vWall.x*across,vWall.y*vSize.y);float halfW=vWall.z*across,top=vWall.w*vSize.y;
 gGlow=vec3(0.);gRough=.82;gMetal=0.;
 if(vInner>.5&&vInner<1.5){vec3 u=vUnit*vSize;float fl=fract(u.y/3.5);float grit=rh(floor(u.xz*2.5)+floor(u.y*2.5));
  gBase=mix(vec3(.15,.13,.16),vec3(.36,.32,.33),1.-smoothstep(.1,.13,fl))*(.65+.6*grit);gGlow=vec3(1.,.36,.1)*1.6*step(.965,grit)*step(.13,fl);return;}
 if(vInner>1.5||abs(vNo.y)>.5){vec3 u=vUnit*vSize;gBase=vInner>1.5?vSkin*.75:vec3(.07,.065,.09)*(.7+.6*rh(floor(u.xz*1.2)+seed));
  gGlow+=vInner>1.5&&vUnit.y>1.05?vec3(0.):vec3(0.);
  if(vInner>1.5&&vUnit.y>1.085)gGlow=vec3(2.6,.12,.1)*(.35+.65*step(.5,fract(uTime*.6+seed)));gRough=.6;return;}
 bool shop=m.y<4.8;float want=shop?5.2:style<.5?2.5:style<1.5?3.6:style<2.5?2.9:2.2,rows=shop?4.8:3.5;
 float n=max(1.,floor(2.*halfW/want+.01)),w=2.*halfW/n;vec2 g=vec2((m.x+halfW)/w,shop?m.y/4.8:(m.y-4.8)/3.5),id=floor(g),c=g-id;
 vec2 aa=max(fwidth(m)/vec2(w,rows),.004);float far=smoothstep(.3,.9,max(aa.x,aa.y));
 float h=rh(id+seed*91.7+(sideways?17.3:0.)+(vNo.x+vNo.z>0.?5.1:0.)),h2=rh(id*1.7+seed*13.1+3.);
 // Walls: brick, ribbons, piers, glass.
 vec3 wall=vSkin*(.82+.3*ring(vAt.xz+vAt.y,.4));
 if(style<.5&&!shop){vec2 b=vec2(m.x/.6+step(.5,fract(m.y/.4))*.5,m.y/.2);vec2 q=fract(b);float near=1.-smoothstep(.0,.03,aa.x);wall*=1.-near*.3*max(step(q.x,.07),step(q.y,.13))+near*.14*(rh(floor(b))-.5);}
 vec4 hole=shop?vec4(.05,.95,.1,.7):style<.5?vec4(.24,.76,.2,.8):style<1.5?vec4(.015,.985,.26,.86):style<2.5?vec4(.27,.73,.08,.94):vec4(.035,.965,.05,.95);
 float pane=band(c.x,hole.x,hole.y,aa.x)*band(c.y,hole.z,hole.w,aa.y);pane=mix(pane,(hole.y-hole.x)*(hole.w-hole.z),far);
 if(!shop&&m.y>top-.9)pane=0.;
 if(style>1.5&&style<2.5&&!shop)wall*=.75+.5*band(c.x,.1,.17,aa.x)+.5*band(c.x,.83,.9,aa.x);
 if(!shop)wall*=1.-.35*band(c.y,-.02,.05,aa.y);
 float share=shop?.86:vLook.z,on=style>.5&&style<1.5?mix(h,rh(vec2(id.y,seed*7.)),.62):h;float lit=mix(smoothstep(1.-share-.02,1.-share+.02,on),share,far);
 vec3 lamp=h2<.62?vec3(1.,.6,.27):h2<.8?vec3(1.,.8,.55):h2<.93?vec3(.55,.8,1.):hueOf(h2*9.);
 if(style>.5&&style<1.5)lamp=mix(lamp,vec3(.7,.86,1.),.55);
 if(shop)lamp=mix(vec3(1.,.72,.42),hueOf(h2*3.+seed),.45);
 // A room behind the pane: where does the look land? Back wall, side walls, floor or ceiling.
 float room=.62;
 if(far<.99){vec3 v=normalize(vAt-cameraPosition);vec3 d=vec3(sideways?v.z:v.x,v.y,max(.06,-dot(v,normalize(vNo))));d.xy=mix(vec2(-1.),vec2(1.),step(vec2(0.),d.xy))*max(abs(d.xy),.0004);vec2 p=c*vec2(w,rows);float deep=2.6+3.*h2;
  float tx=((d.x>0.?w:0.)-p.x)/d.x,ty=((d.y>0.?rows:0.)-p.y)/d.y,tz=deep/d.z,t=min(min(tx,ty),tz);vec3 q=vec3(p,0.)+d*t;
  float s=tz<=min(tx,ty)?.8-.45*step(q.y,.7+1.1*rh(floor(q.xx*1.6)+h))*step(.3,h2):ty<tx?(d.y>0.?1.15:.3):.5;
  vec3 a=q-vec3(w*.5,rows*.85,deep*.5);s*=1.5/(1.+.22*dot(a,a));
  float drawn=!shop&&h2>.55&&h2<.8?1.:0.;s=mix(s,.5+.12*sin(c.x*w*22.),drawn*step(c.y,.95)*step(abs(c.x-.5),.5));
  if(shop&&tz<=min(tx,ty)){float row=floor(q.y/.55);vec2 g=vec2(floor(q.x*3.2),row);float has=step(.35,rh(g+h*50.))*step(.4,q.y)*step(q.y,2.6)*step(.18,fract(q.y/.55))*step(fract(q.y/.55),.45+.4*rh(g*3.1));lamp=mix(lamp,hueOf(rh(g+h*9.))*vec3(1.,.8,.7),has*.42);s=mix(s,.55,has*.5);}
  room=mix(s,.62,far);}
 gBase=mix(wall,vec3(.014,.016,.028),pane);gRough=mix(.85,.09,pane*(1.-far*.6));gMetal=pane*.25*(1.-lit);
 gGlow=lamp*lit*pane*room*(shop?1.9:1.45);
 if(shop){float sign=band(c.y,.75,.95,aa.y)*band(c.x,.06,.94,aa.x);vec3 tone=hueOf(h*2.+seed*3.);vec2 q=vec2(c.x*w*2.1,(c.y-.75)*5.);
  // Over a shop: a striped awning, a lit panel, or two tubes.
  float kind=floor(h*2.99),stripe=smoothstep(.45,.55,abs(fract(q.x*.6)-.5)*2.),fall=1.-q.y*.45;stripe=mix(stripe,.5,smoothstep(.1,.4,aa.x*w));
  vec3 cloth=mix(tone*.34,vec3(.5,.46,.42),stripe)*fall;float tubes=max(band(q.y,.22,.34,.06),band(q.y,.86,.98,.06));
  gBase=mix(gBase,kind<.5?cloth:vec3(.03),sign);gGlow+=sign*(kind<.5?cloth*vec3(1.,.72,.5)*.75:kind<1.5?tone*(.55+.35*band(q.x/(w*2.1),.08,.92,.02)):tone*tubes*1.9);}
 // Light from the street climbs the wall; tubes mark some edges and roofs.
 gGlow+=gBase*vec3(1.,.55,.3)*1.5*exp(-m.y/4.2)+gBase*vec3(.5,.35,.9)*.25*exp(-m.y/16.);
 if(vLook.w>0.){vec3 tube=hueOf(vLook.w*7.)*2.3;float t=max(fwidth(m.y),.05);gGlow+=tube*band(m.y,top-.62,top-.42,t);if(vLook.w>.5)gGlow+=tube*smoothstep(halfW-.42,halfW-.34,abs(m.x))*(1.-smoothstep(halfW-.24,halfW-.16,abs(m.x)))*step(5.,m.y);}
}`
const HEAD = `attribute vec4 wall;attribute float inner;varying vec4 vWall;flat varying vec4 vLook;flat varying vec3 vNo,vSize,vSkin;varying vec3 vUnit;flat varying float vInner;`                      // flat: a hash must not see what interpolation adds
const after = s => s.replace('#include <common>', '#include <common>\n' + DRESS).replace('#include <color_fragment>', 'dress();diffuseColor.rgb=gBase;')
  .replace('#include <roughnessmap_fragment>', 'float roughnessFactor=gRough;').replace('#include <metalnessmap_fragment>', 'float metalnessFactor=gMetal;')
  .replace('#include <emissivemap_fragment>', 'totalEmissiveRadiance+=gGlow;')

/** Standing houses: many copies of one shape. */
export function wallMaterial(kit, lean) {
  const head = HEAD + 'attribute vec4 look;attribute vec3 skin;', body = 'vWall=wall;vInner=inner;vUnit=position;vNo=normal;vLook=look;vSkin=skin;vSize=vec3(length(instanceMatrix[0].xyz),length(instanceMatrix[1].xyz),length(instanceMatrix[2].xyz));'
  return {main: kit.keep(patch(new THREE.MeshStandardMaterial(), 'wall', kit.uniforms, {head, body, after})), shadow: lean ? null : kit.keep(shadowOf('wall', kit.uniforms))}
}
export const PIECES = 20
/** One broken house: every corner follows its own piece. */
export function rubbleMaterial(kit, lean) {
  const own = {uPos: {value: Array.from({length: PIECES}, () => new THREE.Vector3())}, uRot: {value: Array.from({length: PIECES}, () => new THREE.Vector4(0, 0, 0, 1))}, uSize: {value: new THREE.Vector3(1, 1, 1)}, uLook: {value: new THREE.Vector4()}, uSkin: {value: new THREE.Color()}, uSink: {value: 0}}
  const uniforms = {...kit.uniforms, ...own}
  const move = `attribute float piece;attribute vec3 mid;uniform vec3 uPos[${PIECES}],uSize;uniform vec4 uRot[${PIECES}];uniform float uSink;vec3 spun(vec3 v,vec4 q){return v+2.*cross(q.xyz,cross(q.xyz,v)+q.w*v);}`
  const go = 'int k=int(piece+.5);transformed=uPos[k]+spun((position-mid)*uSize,uRot[k]);transformed.y-=uSink;'
  const make = (material, name, head, body, after) => {
    material.onBeforeCompile = s => {
      Object.assign(s.uniforms, uniforms)
      s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\nvarying vec3 vAt;' + move + head)
        .replace('#include <beginnormal_vertex>', 'vec3 objectNormal=spun(normal,uRot[int(piece+.5)]);').replace('#include <begin_vertex>', `vec3 transformed;${go}${body}vAt=transformed;`)
      if (after) s.fragmentShader = after(s.fragmentShader).replace('#include <common>', '#include <common>\nvarying vec3 vAt;')
    }
    material.customProgramCacheKey = () => 'hero-' + name
    return kit.keep(material)
  }
  return {uniforms: own, main: make(new THREE.MeshStandardMaterial(), 'rubble', HEAD + 'uniform vec4 uLook;uniform vec3 uSkin;', 'vWall=wall;vInner=inner;vUnit=position;vNo=normal;vLook=uLook;vSkin=uSkin;vSize=uSize;', after),
    shadow: lean ? null : make(new THREE.MeshDepthMaterial(), 'rubble-shadow', '', '', null)}
}

/** Asphalt, kerbs and pavements from one picture of the maze, ten by ten points. */
export function streetMaterial(kit, maze, {lean, mirror, wrap}) {
  const map = kit.keep(new THREE.DataTexture(new Uint8Array(maze.open), N, N, THREE.RedFormat))
  map.needsUpdate = true
  const uniforms = {...kit.uniforms, tMaze: {value: map}, tMirror: {value: mirror.texture}, uMirror: {value: mirror.matrix}, uSky: mirror.sky, uWet: {value: 1}}
  const inside = RING + /* glsl */`
uniform sampler2D tMaze,tMirror;uniform mat4 uMirror;uniform vec3 uSky;uniform float uTime,uWet;float gWet=0.,gUp=0.;
vec3 hue2(float h){return .55+.45*cos(6.2832*(h+vec3(0.,.33,.67)));}
bool opens(float bits,float k){return mod(floor(bits/exp2(k)),2.)>.5;}
float near(float x,float a,float w){return 1.-smoothstep(w,w+max(fwidth(x)*1.2,.02),abs(x-a));}
void street(out vec3 base,out vec3 glow){
 vec2 cell=floor(vAt.xz/${f(CELL)}+.5),q=vAt.xz-cell*${f(CELL)};float bits=floor(texelFetch(tMaze,ivec2(mod(cell,${f(N)})),0).r*255.+.5);
 vec2 a=abs(q);bool flat1=a.x>a.y;float along=max(a.x,a.y),b=flat1?q.y:q.x,arm=flat1?(q.x>0.?1.:3.):(q.y<0.?0.:2.),side=abs(b);bool open=opens(bits,arm);
 float ways=0.;for(int i=0;i<4;i++)ways+=opens(bits,float(i))?1.:0.;
 float rough=ring(vAt.xz,1.7),fine=ring(vAt.xz,7.),large=ring(vAt.xz,.07);glow=vec3(0.);
 if(vAt.y<${f(KERB * .6)}){
  base=vec3(.036,.034,.046)*(.7+.35*rough+.35*fine);
  // Tyres have polished two tracks in each lane.
  if(along>8.)base*=1.-.22*(near(side,2.3,.28)+near(side,4.6,.28));
  float wear=.55+.45*smoothstep(.25,.6,rough);
  if(along>8.&&open){vec3 paint=vec3(0.);
   if(along>13.5)paint+=vec3(.62,.4,.1)*max(near(side,.13,.05),0.);
   paint+=vec3(.42)*near(side,7.35,.06)*step(13.5,along);
   if(ways>2.5){paint+=vec3(.5)*step(9.1,along)*step(along,12.1)*step(side,7.4)*step(fract(b/1.25+.25),.5);
    float mine=flat1?-q.y*sign(q.x):q.x*sign(q.y);paint+=vec3(.5)*near(along,13.1,.2)*step(.25,-mine)*step(side,7.3);}
   base=mix(base,paint,min(1.,max(paint.r,paint.b)*1.8)*wear);}
  vec2 lid=mod(vAt.xz+vec2(7.,11.),30.)-15.;float r=length(lid);base*=1.-.5*near(r,.42,.04)-.35*step(r,.4)*step(.5,fract(lid.x*6.));
  gWet=smoothstep(.45,.74,large*.7+rough*.3+.06)*.8+.12;
 }else{gUp=1.;vec2 t=abs(fract(vAt.xz/1.5)-.5);float joint=smoothstep(.475,.49,max(t.x,t.y));
  base=mix(vec3(.105,.095,.125),vec3(.15,.135,.17),rh(mod(floor(vAt.xz/1.5),${f(N * CELL / 1.5)})))*(.75+.4*fine)*(1.-.45*joint);
  float rim=min(a.x,a.y)<${f(ROAD + .4)}&&open||max(a.x,a.y)<${f(ROAD + .4)}?1.:0.;base=mix(base,vec3(.25,.23,.27)*(.8+.4*fine),rim);
  // Shop windows throw their colours on the slabs.
  float shop=exp(-max(0.,${f(EDGE)}-side)/1.7)*step(${f(ROAD)},side);vec2 id=floor(vec2(along,arm)/vec2(4.,1.));glow+=base*mix(vec3(1.,.62,.32),hue2(rh(id+cell*3.)),.5)*shop*2.6*step(.25,rh(id+cell));
  gWet=.16+.25*smoothstep(.5,.75,large);}
 // Pools under the lamps: one on each side of every open arm, also those of the neighbour across the cell's edge.
 float pool=0.;for(int i=0;i<4;i++){if(!opens(bits,float(i)))continue;vec2 d=i==0?vec2(0.,-1.):i==1?vec2(1.,0.):i==2?vec2(0.,1.):vec2(-1.,0.),r=vec2(-d.y,d.x);
  vec2 l=q-d*20.-r*7.2,k=q-d*40.+r*7.2;pool+=exp(-dot(l,l)/34.)+exp(-dot(k,k)/34.);}
 glow+=(base+.012)*vec3(1.,.58,.27)*pool*3.4;}`
  const uniformsHead = 'varying vec4 vMirror;uniform mat4 uMirror;'
  const material = kit.keep(patch(new THREE.MeshStandardMaterial({roughness: .92}), 'street' + lean, uniforms, {wrap, head: uniformsHead, body: wrap ? 'vMirror=uMirror*(modelMatrix*wim*vec4(transformed,1.));' : '', after: s => s
    .replace('#include <common>', '#include <common>\nvarying vec4 vMirror;' + inside)
    .replace('#include <color_fragment>', 'vec3 gBase,gGlow;street(gBase,gGlow);diffuseColor.rgb=gBase*(1.-.45*gWet);')
    .replace('#include <emissivemap_fragment>', 'totalEmissiveRadiance+=gGlow;')
    .replace('#include <opaque_fragment>', `vec3 eye=normalize(cameraPosition-vAt);float facing=max(eye.y,0.),shine=(.05+.95*pow(1.-facing,4.))*gWet*uWet*(gUp>.5?.5:.8);
${lean ? 'outgoingLight=mix(outgoingLight,uSky*.6,shine*.6);' : `vec2 at=vMirror.xy/vMirror.w*.5+.5;float grain=ring(vAt.xz,5.)-.5,wave=ring(vAt.xz+uTime*.4,2.)-.5;float blur=mix(4.2,1.4,smoothstep(.4,.95,gWet));
at+=vec2(grain*.006,grain*.016+wave*.003)*(.4+gWet*.6);vec3 back=vec3(0.);for(int i=0;i<5;i++)back+=textureLod(tMirror,at+vec2(0.,(float(i)-2.)*.011*blur),blur).rgb*(i==2?.3:i==1||i==3?.22:.13);
outgoingLight=mix(outgoingLight,back*1.15,shine);`}
#include <opaque_fragment>`)}))
  if (!wrap) {                                   // the asphalt itself is one sheet that follows the viewer
    const first = material.onBeforeCompile
    material.onBeforeCompile = s => {
      first(s)
      s.vertexShader = s.vertexShader.replace('mat4 wim=instanceMatrix;', 'mat4 wim=mat4(1.);vMirror=uMirror*(modelMatrix*vec4(transformed,1.));')
    }
  }
  return material
}
