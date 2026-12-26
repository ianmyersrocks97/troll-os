// The place itself: sky, ground that can be cut and mended, grass, blocks, water, light. Built from a seed, so another seed is another world.
import * as THREE from 'spatial-three'
import {createPieces, FIXED, MOVING} from './pieces.mjs'
import {tagClarityMaterial} from './brawler.mjs'
import {HALF, CELLS, EDGE, YARD, POND, LEAF, cityBlocks, meadowBlocks, groundOf} from './layout.mjs'
import {rng} from './clips.mjs'
import {NOISE} from './noise.mjs'
import {INK} from './ink.mjs'
export {NOISE}

const CAPACITY = 9000
// Dusk by default; a friend's world wears other light.
const LIGHTS = [
  {zenith: '#141033', high: '#3b2a63', low: '#c0668a', glow: '#ffb27a', sun: '#ffc48f', ambient: '#8c7ec8', soil: '#4a3a4c', fog: '#5b4476'},
  {zenith: '#081b33', high: '#1d4a68', low: '#78a7ad', glow: '#f4d9a3', sun: '#ffe0b0', ambient: '#7fa5c8', soil: '#3b3f4c', fog: '#3f5f78'},
  {zenith: '#200c22', high: '#5a1f3c', low: '#d46a4e', glow: '#ffcf70', sun: '#ffa871', ambient: '#b57f9c', soil: '#4c3036', fog: '#6d3a4b'},
  {zenith: '#0b0f2c', high: '#2b3080', low: '#7d6fd0', glow: '#c4e0ff', sun: '#cfd8ff', ambient: '#8a90dc', soil: '#383552', fog: '#454690'},
]

export function createWorld({lean = false, shared, embed = false, baseCutout = null}) {
  const group = new THREE.Group(), place = new THREE.Group(), owned = [], keep = x => { owned.push(x); return x }
  const {uTime, uDomain, uDomainColor} = shared
  let seed = 0, untouched = null, light = LIGHTS[0]
  const heights = new Float32Array(EDGE * EDGE), first = new Float32Array(EDGE * EDGE)
  const inCutout = (x, z, pad = 0) => Boolean(baseCutout && x >= baseCutout.x0 - pad && x <= baseCutout.x1 + pad && z >= baseCutout.z0 - pad && z <= baseCutout.z1 + pad)

  // ---- sky
  const skyUniforms = {uTime, uDomain, uDomainColor, uSun: {value: new THREE.Vector3(.42, .16, -.72).normalize()}, ...Object.fromEntries(['zenith', 'high', 'low', 'glow'].map(k => [k, {value: new THREE.Color()}]))}
  const sky = new THREE.Mesh(keep(new THREE.SphereGeometry(420, 32, 20)), keep(new THREE.ShaderMaterial({side: THREE.BackSide, depthWrite: false, fog: false, uniforms: skyUniforms,
    vertexShader: 'varying vec3 d;void main(){d=normalize(position);vec4 p=projectionMatrix*mat4(mat3(modelViewMatrix))*vec4(position,1.);gl_Position=p.xyww;}',
    fragmentShader: NOISE + /* glsl */`
varying vec3 d;uniform vec3 zenith,high,low,glow,uSun,uDomainColor;uniform float uTime,uDomain;
void main(){vec3 n=normalize(d);float y=max(n.y,0.);
 vec3 c=mix(low,high,smoothstep(0.,.32,y));c=mix(c,zenith,smoothstep(.2,.85,y));
 float s=max(dot(n,uSun),0.);c+=glow*(pow(s,7.)*.55+pow(s,240.)*2.4+smoothstep(.9994,.9997,s)*3.);
 vec2 p=n.xz/(n.y+.22);float cl=fbm(p*1.6+uTime*.006),wisps=smoothstep(.48,.85,cl)*smoothstep(.02,.2,y);
 c=mix(c,mix(low*1.15,glow,pow(s,3.)*.8),wisps*.62);
 vec2 g=n.xz/(1.+n.y)*150.;vec2 id=floor(g);float st=h21(id);vec2 o=fract(g)-.5;
 c+=step(.965,st)*smoothstep(.16,.0,length(o))*smoothstep(.15,.6,y)*(1.-wisps)*(.6+.4*sin(uTime*2.+st*90.))*vec3(.9,.92,1.);
 // A closed domain: rings of runes turning in a dark of its own colour.
 if(uDomain>.001){float a=atan(n.z,n.x),r=acos(clamp(n.y,-1.,1.));vec3 v=vec3(.012,.008,.03)+uDomainColor*.05;
  for(int i=0;i<5;i++){float f=float(i);float rr=.22+f*.3;float band=smoothstep(.055,.045,abs(r-rr));float k=a*(12.+f*8.)/6.2832+uTime*(mod(f,2.)*2.-1.)*.12;
   vec2 cell=vec2(fract(k),(r-rr)/.09+.5);float id2=h21(vec2(floor(k),f));vec2 q=floor(cell*5.);float on=step(.45,h21(q+id2*31.))*step(.1,cell.x)*step(cell.x,.9);
   v+=uDomainColor*band*on*(1.1-f*.14);v+=uDomainColor*smoothstep(.006,.0,abs(abs(r-rr)-.055))*.9;}
  v+=uDomainColor*pow(max(n.y,0.),6.)*.9+uDomainColor*fbm(n.xz*4.+uTime*.05)*.1;
  c=mix(c,v,smoothstep(0.,1.,clamp(uDomain*2.2-(1.-n.y)*.6,0.,1.)));}
 gl_FragColor=vec4(c,1.);}`})))
  sky.renderOrder = -10; sky.frustumCulled = false
  if (embed) group.add(place)
  else group.add(sky, place)          // the sky and the light stay when another place is shown under them

  // ---- light
  const sun = new THREE.DirectionalLight('#fff', 3.1), fill = new THREE.HemisphereLight('#fff', '#000', 1.5)
  sun.position.copy(skyUniforms.uSun.value).multiplyScalar(110).setY(62)
  sun.castShadow = !lean && !embed
  if (!lean && !embed) {
    sun.shadow.mapSize.set(2048, 2048)
    Object.assign(sun.shadow.camera, {left: -52, right: 52, top: 52, bottom: -52, near: 10, far: 260})
    sun.shadow.bias = -.0006; sun.shadow.normalBias = .06
  }
  if (!embed) group.add(sun, sun.target, fill)
  const fog = new THREE.FogExp2('#5b4476', .0062)

  // ---- ground
  const land = keep(new THREE.PlaneGeometry(HALF * 2, HALF * 2, CELLS, CELLS).rotateX(-Math.PI / 2))
  const wound = new Float32Array(EDGE * EDGE), heat = new Float32Array(EDGE * EDGE)
  land.setAttribute('wound', new THREE.BufferAttribute(wound, 1)); land.setAttribute('heat', new THREE.BufferAttribute(heat, 1))
  const soil = keep(new THREE.MeshStandardMaterial({roughness: .95}))
  const landUniforms = {uTime, uHeat: {value: new THREE.Color('#ff7a2c')}, uGrass: {value: new THREE.Color('#3f7055')}, uSoil: {value: new THREE.Color()}}
  soil.onBeforeCompile = s => {
    Object.assign(s.uniforms, landUniforms)
    s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\nattribute float wound,heat;varying float vWound,vHeat;varying vec3 vAt;')
      .replace('#include <begin_vertex>', '#include <begin_vertex>\nvWound=wound;vHeat=heat;vAt=(modelMatrix*vec4(position,1.)).xyz;')
    s.fragmentShader = s.fragmentShader.replace('#include <common>', '#include <common>\nuniform float uTime;uniform vec3 uHeat,uGrass,uSoil;varying float vWound,vHeat;varying vec3 vAt;' + NOISE)
      .replace('#include <color_fragment>', /* glsl */`
float n=fbm(vAt.xz*.35),n2=vnoise(vAt.xz*3.1);float slope=1.-normalize(cross(dFdx(vAt),dFdy(vAt))).y;slope=abs(slope);
vec3 grass=mix(uGrass*.72,uGrass*1.35,n)*(.86+.28*n2);grass=mix(grass,vec3(.47,.36,.42),smoothstep(.55,.8,vnoise(vAt.xz*.07+3.))*.35);
vec3 dirt=uSoil*(.75+.5*n2);vec3 rock=mix(vec3(.26,.24,.34),vec3(.4,.36,.44),n);
vec3 c=mix(grass,rock,smoothstep(.2,.5,slope));
// Paths worn between the places people go.
float path=smoothstep(1.7,.8,abs(vAt.z-6.-sin(vAt.x*.09)*5.*smoothstep(-20.,10.,vAt.x)))*step(-30.,vAt.x)*step(vAt.x,58.);
path=max(path,smoothstep(1.4,.6,abs(vAt.x+13.+sin(vAt.z*.12)*2.))*step(4.,vAt.z)*step(vAt.z,62.));
c=mix(c,vec3(.45,.36,.33)*(.8+.4*n2),path*(.65+.35*n));
// The city: paving, kerbs, and streets every 21 metres.
float town=smoothstep(-19.,-23.,vAt.x)*step(max(abs(vAt.x+62.)-44.,abs(vAt.z)-58.),0.);
if(town>0.){vec2 g=vec2(vAt.x+62.,vAt.z);vec2 slab=abs(fract(g/1.5)-.5);float joint=smoothstep(.47,.49,max(slab.x,slab.y));
 float plaza=smoothstep(.4,.0,max(abs(g.x)-19.,abs(g.y)-17.));vec2 street=abs(vec2(mod(g.x+10.5,21.)-10.5,mod(g.y+11.5,23.)-11.5));
 float lane=(1.-plaza)*step(8.4,max(street.x,street.y));float kerb=(1.-plaza)*smoothstep(.22,.1,abs(max(street.x,street.y)-8.3));
 vec3 pave=mix(vec3(.31,.28,.38),vec3(.38,.34,.44),h21(floor(g/1.5)))*(1.-joint*.4);
 vec3 road=vec3(.13,.12,.19)*(.8+.4*n2);float rad=length(g);
 pave=mix(pave,vec3(.7,.53,.3),plaza*max(smoothstep(.1,.03,abs(rad-7.)),smoothstep(.1,.03,abs(rad-11.))));
 float spoke=abs(fract(atan(g.y,g.x)/6.2832*12.)-.5);pave=mix(pave,vec3(.52,.4,.33),plaza*step(7.,rad)*step(rad,11.)*smoothstep(.44,.47,spoke));
 c=mix(c,mix(mix(pave,road,lane),vec3(.55,.5,.6),kerb),town);}
c=mix(c,mix(dirt,rock*.8,n2*.5),smoothstep(.15,.6,vWound));
diffuseColor.rgb=c;`)
      .replace('#include <emissivemap_fragment>', '#include <emissivemap_fragment>\nfloat veins=smoothstep(.42,.6,fbm(vAt.xz*1.3+uTime*.05));totalEmissiveRadiance+=uHeat*vHeat*(.35+veins*2.2);')
  }
  const terrain = new THREE.Mesh(land, soil)
  terrain.receiveShadow = !lean
  place.add(terrain)

  const at = (i, k) => k * EDGE + i
  function ground(x, z) {
    const u = Math.min(CELLS - .001, Math.max(0, x + HALF)), v = Math.min(CELLS - .001, Math.max(0, z + HALF)), i = Math.floor(u), k = Math.floor(v), a = u - i, b = v - k
    const p = at(i, k)
    return (heights[p] * (1 - a) + heights[p + 1] * a) * (1 - b) + (heights[p + EDGE] * (1 - a) + heights[p + EDGE + 1] * a) * b
  }
  function reshape(x0, z0, x1, z1) {             // new heights inside a box: positions, slopes, grass
    const pos = land.attributes.position, nor = land.attributes.normal
    const i0 = Math.max(0, Math.floor(x0 + HALF) - 1), i1 = Math.min(CELLS, Math.ceil(x1 + HALF) + 1), k0 = Math.max(0, Math.floor(z0 + HALF) - 1), k1 = Math.min(CELLS, Math.ceil(z1 + HALF) + 1)
    for (let k = k0; k <= k1; k++) for (let i = i0; i <= i1; i++) {
      const p = at(i, k), dx = heights[at(Math.min(CELLS, i + 1), k)] - heights[at(Math.max(0, i - 1), k)], dz = heights[at(i, Math.min(CELLS, k + 1))] - heights[at(i, Math.max(0, k - 1))], l = Math.hypot(dx, 2, dz)
      pos.array[p * 3 + 1] = heights[p]
      nor.array[p * 3] = -dx / l; nor.array[p * 3 + 1] = 2 / l; nor.array[p * 3 + 2] = -dz / l
    }
    for (const a of [pos, nor, land.attributes.wound, land.attributes.heat]) a.needsUpdate = true
    rootGrass(x0 - 1, z0 - 1, x1 + 1, z1 + 1)
  }

  // ---- grass
  const BLADES = lean ? 6000 : 90000
  const blade = keep(new THREE.InstancedBufferGeometry())
  blade.setAttribute('position', new THREE.BufferAttribute(new Float32Array([-.05, 0, 0, .05, 0, 0, -.035, .5, .05, .035, .5, .05, 0, 1, .16]), 3))
  blade.setIndex([0, 1, 2, 2, 1, 3, 2, 3, 4])
  const root = new Float32Array(BLADES * 4), tuft = new Float32Array(BLADES * 3)
  blade.setAttribute('root', new THREE.InstancedBufferAttribute(root, 4)); blade.setAttribute('tuft', new THREE.InstancedBufferAttribute(tuft, 3))
  const grass = new THREE.Mesh(blade, keep(new THREE.ShaderMaterial({side: THREE.DoubleSide, fog: true,
    uniforms: THREE.UniformsUtils.merge([THREE.UniformsLib.fog, {uGrass: {value: new THREE.Color()}, uTip: {value: new THREE.Color()}, uSun: {value: new THREE.Color()}, uTread: {value: Array.from({length: 4}, () => new THREE.Vector4())}}]),
    vertexShader: 'attribute vec4 root;attribute vec3 tuft;uniform float uTime;uniform vec4 uTread[4];varying float h;varying vec3 k;\n#include <fog_pars_vertex>\n' + NOISE + `
void main(){h=position.y;k=tuft;float c=cos(tuft.x*6.283),s=sin(tuft.x*6.283);vec3 p=position;p.y*=root.w*.74*smoothstep(.6,2.6,distance(root.xyz,cameraPosition));p.xz=mat2(c,s,-s,c)*p.xz*(.8+tuft.y);
 float gust=vnoise(root.xz*.09+uTime*vec2(.55,.3))*1.5-.4+sin(uTime*2.3+root.x*1.7+root.z)*.12;p.xz+=vec2(.8,.45)*gust*h*h*root.w*.55;
 for(int i=0;i<4;i++){vec2 away=root.xz-uTread[i].xz;float l=length(away);float r=uTread[i].w;if(l<r){float f=(1.-l/r)*h;p.xz+=away/max(l,.01)*f*.8;p.y*=1.-f*.7;}}
 vec4 mvPosition=viewMatrix*vec4(root.xyz+p,1.);gl_Position=projectionMatrix*mvPosition;
 #include <fog_vertex>
}`,
    fragmentShader: 'uniform vec3 uGrass,uTip,uSun;varying float h;varying vec3 k;\n#include <fog_pars_fragment>\nvoid main(){vec3 c=mix(uGrass*.5,mix(uGrass*1.5,uTip,k.y*k.y*.55),h);c=mix(c,vec3(.72,.42,.78),step(.965,k.z)*smoothstep(.6,.9,h));c=mix(c,vec3(1.,.8,.45),step(.985,k.z)*smoothstep(.6,.9,h));gl_FragColor=vec4(c*(uSun*.75+.35),1.);\n#include <fog_fragment>\ngl_FragColor.a=0.78;}'})))
  grass.material.uniforms.uTime = uTime
  grass.frustumCulled = false
  place.add(grass)
  function rootGrass(x0, z0, x1, z1) {
    for (let i = 0; i < BLADES; i++) {
      const o = i * 4, x = root[o], z = root[o + 2]
      if (x < x0 || x > x1 || z < z0 || z > z1) continue
      const p = at(Math.round(x + HALF), Math.round(z + HALF))
      root[o + 1] = ground(x, z) - .03
      root[o + 3] = wound[p] > .2 ? 0 : (.3 + tuft[i * 3 + 1] * .42) * (tuft[i * 3 + 2] > .965 ? 1.25 : 1)
    }
    blade.attributes.root.needsUpdate = true
  }
  function sow() {
    const r = rng(seed ^ 0x9e)
    const bare = (x, z) => x < -19 && Math.abs(z) < 60 || Math.hypot(x - POND.x, z - POND.z) < POND.r * .86 || Math.hypot(x - YARD.x, z - YARD.z) < 9 ||
      inCutout(x, z, 1.5) ||
      Math.abs(z - 6 - Math.sin(x * .09) * 5 * Math.min(1, Math.max(0, (x + 20) / 30))) < 1.2 && x < 58
    for (let i = 0; i < BLADES; i++) {
      let x, z
      // Thick where people walk, thin towards the hills.
      do { const near = r() < .72; x = near ? -18 + r() * 96 : -22 + r() * 118; z = near ? -44 + r() * 104 : -92 + r() * 184 } while (bare(x, z))
      root.set([x, 0, z, 1], i * 4); tuft.set([r(), r(), r()], i * 3)
    }
    blade.attributes.tuft.needsUpdate = true
  }

  // ---- blocks
  const pieces = createPieces(CAPACITY, ground)
  const box = keep(bevelled(.045)), puff = keep(new THREE.IcosahedronGeometry(.5, 2))
  { const p = puff.attributes.position, v = new THREE.Vector3()
    for (let i = 0; i < p.count; i++) { v.fromBufferAttribute(p, i); v.multiplyScalar(1 + .22 * Math.sin(v.x * 13 + 1) * Math.sin(v.y * 11 + 2) * Math.sin(v.z * 12)); p.setXYZ(i, v.x, v.y, v.z) }
    for (let i = 0; i < p.count; i++) { v.fromBufferAttribute(p, i).normalize(); puff.attributes.normal.setXYZ(i, v.x, v.y * .8 + .2, v.z) } }
  const kinds = new Float32Array(CAPACITY), lit = new Float32Array(CAPACITY)
  // loose: 0 a whole block, 1 one that flies and has come apart into its symbols; it closes again where it lands
  let cell = {value: 9}
  const loose = new Float32Array(CAPACITY), closing = new Set(), broken = [], ink = {tInk: {value: null}, uInkGrid: {value: new THREE.Vector4(1, 1, 2, 0)}, uInkCell: {get value() { return cell.value }}}
  const dress = keep(new THREE.MeshStandardMaterial({roughness: .82}))
  dress.onBeforeCompile = s => {
    Object.assign(s.uniforms, ink); s.uniforms.uTime = uTime
    s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\nattribute float kind,lit,loose;varying float vKind,vLit,vLoose;varying vec3 vBox,vFace,vScale;')
      .replace('#include <begin_vertex>', '#include <begin_vertex>\nvKind=kind;vLit=lit;vLoose=loose;vBox=position;vFace=normal;vScale=vec3(length(instanceMatrix[0].xyz),length(instanceMatrix[1].xyz),length(instanceMatrix[2].xyz));')
    s.fragmentShader = s.fragmentShader.replace('#include <common>', '#include <common>\nuniform float uTime;varying float vKind,vLit,vLoose;varying vec3 vBox,vFace,vScale;float glow=0.,sheen=0.;vec3 glowing=vec3(0.);' + NOISE + INK)
      .replace('#include <color_fragment>', /* glsl */`
#include <color_fragment>
vec3 af=abs(vFace);vec2 uv=af.x>.7?vBox.zy*vScale.zy:af.y>.7?vBox.xz*vScale.xz:vBox.xy*vScale.xy;vec2 half2=(af.x>.7?vScale.zy:af.y>.7?vScale.xz:vScale.xy)*.5;
float grain=vnoise(uv*7.+vLit*50.);diffuseColor.rgb*=.8+.34*grain+.12*(vLit-.5);float k=floor(vKind+.5);bool side=af.y<.7;
if(k==0.&&side){vec2 b=vec2(uv.x/.56+step(.5,fract(uv.y/.52))*.5,uv.y/.26);vec2 f=fract(b);float mortar=max(step(f.x,.05),step(f.y,.09));diffuseColor.rgb*=mix(.95+.30*h21(floor(b)+vLit*9.),.68,mortar);}
if(k==1.&&side){vec2 q=abs(uv)-half2*vec2(.56,.7);float in1=max(q.x,q.y);float frame=smoothstep(.0,.03,in1)*smoothstep(.17,.13,in1);
 if(in1<0.){float bars=min(abs(uv.x),abs(uv.y-half2.y*.15));float pane=smoothstep(.02,.045,bars);bool on=vLit>.34;
  // Mostly warm cozy apartment/office window light (70%), with selective cyan & crimson neon accents (30%)!
  vec3 winCol=vLit>.86?vec3(.12,.88,.96):vLit>.74?vec3(1.,.26,.46):vec3(1.,.82,.50);
  diffuseColor.rgb=mix(vec3(.14,.13,.18),vec3(.18,.22,.30),pane);sheen=pane*.85;if(on){glow=pane*(.68+.38*smoothstep(-half2.y,half2.y,uv.y))*(.8+.25*vnoise(uv*3.+vLit*20.));glowing=winCol;}}
 else{diffuseColor.rgb=mix(diffuseColor.rgb*1.08,vec3(.28,.25,.30),frame*.45);}}
if(k==2.){sheen=.62;float flute=side?smoothstep(.3,.5,abs(fract(uv.x*3.2)-.5)):0.;diffuseColor.rgb*=1.12-.32*flute;}
if(k==6.)diffuseColor.rgb*=.78+.75*vnoise(vBox.xy*9.+vLit*30.)+.28*vBox.y;
if(k==3.)diffuseColor.rgb*=.92+.5*vnoise(uv*2.3+vLit*30.);
if(k==4.)diffuseColor.rgb*=.88+.45*vnoise(vec2(uv.x*11.,uv.y*1.4)+vLit*30.);
if(k==5.){glow=1.65;glowing=vLit>.72?vec3(.15,.90,.96):vLit>.52?vec3(1.,.28,.48):vec3(1.,.84,.48);}
if(k==7.){diffuseColor.rgb*=.8+.3*step(.5,fract(uv.x*1.4))*.5;}`)
      .replace('#include <roughnessmap_fragment>', '#include <roughnessmap_fragment>\nroughnessFactor=mix(roughnessFactor,.28,sheen);')
      .replace('#include <emissivemap_fragment>', '#include <emissivemap_fragment>\ntotalEmissiveRadiance+=glowing*glow;')
      .replace('#include <opaque_fragment>', '#include <opaque_fragment>\nfloat mKind=floor(vKind+.5);gl_FragColor.a=mKind==6.?0.78:(sheen>.35||mKind==5.)?0.68:0.98;\nif(vLoose>.01)crumble(uv,vLoose,vLit);')
  }
  const draw = [box, puff].map(shape => {
    const mesh = new THREE.InstancedMesh(shape, dress, CAPACITY)
    mesh.castShadow = mesh.receiveShadow = !lean
    mesh.frustumCulled = false
    place.add(mesh)
    return mesh
  })
  box.setAttribute('loose', new THREE.InstancedBufferAttribute(loose, 1)); puff.setAttribute('loose', box.attributes.loose)
  box.setAttribute('kind', new THREE.InstancedBufferAttribute(kinds, 1)); box.setAttribute('lit', new THREE.InstancedBufferAttribute(lit, 1))
  puff.setAttribute('kind', box.attributes.kind); puff.setAttribute('lit', box.attributes.lit)
  const m = new THREE.Matrix4(), q = new THREE.Quaternion(), p3 = new THREE.Vector3(), s3 = new THREE.Vector3(), none = new THREE.Matrix4().makeScale(0, 0, 0), colour = new THREE.Color()
  const rise = new Map()                         // walls a spell raises: id -> seconds left under the ground
  function flush() {
    if (!pieces.dirty.size) return
    for (const i of pieces.dirty) {
      if (pieces.state[i] === FIXED) { if (loose[i]) { loose[i] = 0; box.attributes.loose.needsUpdate = true } closing.delete(i) }
      else if (pieces.moving.has(i) && !closing.has(i)) { if (pieces.state[i] === MOVING && broken.length < 600) broken.push(i); closing.add(i) }
      const o = i * 3, leaf = kinds[i] === LEAF, up = rise.get(i)
      m.compose(p3.fromArray(pieces.pos, o), q.fromArray(pieces.rot, i * 4), s3.fromArray(pieces.size, o))
      if (up) m.elements[13] -= up * up * pieces.size[o + 1] * 6
      draw[leaf ? 1 : 0].setMatrixAt(i, m); draw[leaf ? 0 : 1].setMatrixAt(i, none)
    }
    pieces.dirty.clear()
    for (const mesh of draw) { mesh.count = pieces.count; mesh.instanceMatrix.needsUpdate = true }
  }
  function build(blocks) {
    const ids = pieces.add(blocks)
    if (!ids) return []
    ids.forEach((id, n) => {
      kinds[id] = blocks[n].kind; lit[id] = Math.abs(Math.sin(id * 127.1 + blocks[n].x * 3.7)) % 1
      colour.set(blocks[n].tint); for (const mesh of draw) mesh.setColorAt(id, colour)
    })
    box.attributes.kind.needsUpdate = box.attributes.lit.needsUpdate = true
    for (const mesh of draw) mesh.instanceColor.needsUpdate = true
    return ids
  }

  // ---- the mill's sails, the pond, fireflies
  const sails = new THREE.Group(), cloth = tagClarityMaterial(keep(new THREE.MeshStandardMaterial({color: '#d9c7ae', roughness: .9, side: THREE.DoubleSide}))), timber = keep(new THREE.MeshStandardMaterial({color: '#5d4335', roughness: .9}))
  for (let i = 0; i < 4; i++) {
    const arm = new THREE.Group(), spar = new THREE.Mesh(keep(new THREE.BoxGeometry(.18, 6.6, .18)), timber), sheet = new THREE.Mesh(keep(new THREE.PlaneGeometry(1.35, 5, 3, 8)), cloth)
    spar.position.y = 3.3; sheet.position.set(.75, 3.9, .02); sheet.rotation.y = .22
    arm.add(spar, sheet)
    for (let j = 0; j < 6; j++) { const bar = new THREE.Mesh(spar.geometry, timber); bar.scale.set(.5, .21, .5); bar.rotation.z = Math.PI / 2; bar.position.set(.75, 1.7 + j * .88, 0); arm.add(bar) }
    arm.rotation.z = i * Math.PI / 2
    sails.add(arm)
  }
  const cap = new THREE.Mesh(keep(new THREE.ConeGeometry(3.1, 2.7, 16)), keep(new THREE.MeshStandardMaterial({color: '#59406b', roughness: .8})))
  sails.traverse(o => { if (o.isMesh) o.castShadow = !lean })
  cap.castShadow = !lean
  // ---- upgraded living reflecting water shader (Neon Cyberpunk reflections, Time-of-Day Sun/Moon shimmer, concentric ripples & matId=1!)
  const nowH = new Date().getHours() + new Date().getMinutes() / 60
  const waterUniforms = THREE.UniformsUtils.merge([THREE.UniformsLib.fog, {
    low: {value: new THREE.Color()},
    high: {value: new THREE.Color()},
    glow: {value: new THREE.Color()},
    uRippleCenter: {value: new THREE.Vector3(POND.x, -1.35, POND.z)},
    uRadius: {value: POND.r * 1.1},
    uCelestialMode: {value: (nowH < 6 || nowH >= 18.5) ? 1.0 : 0.0},
  }])
  const makeWaterMat = radius => {
    const u = THREE.UniformsUtils.clone(waterUniforms)
    u.uTime = uTime
    u.uRadius.value = radius
    return keep(new THREE.ShaderMaterial({
      transparent: false, fog: true, uniforms: u,
      vertexShader: 'varying vec3 w;varying vec2 vLocal;\n#include <fog_pars_vertex>\nvoid main(){vLocal=position.xz;vec4 a=modelMatrix*vec4(position,1.);w=a.xyz;vec4 mvPosition=viewMatrix*a;gl_Position=projectionMatrix*mvPosition;\n#include <fog_vertex>\n}',
      fragmentShader: 'uniform vec3 low,high,glow,uRippleCenter;uniform float uTime,uRadius,uCelestialMode;varying vec3 w;varying vec2 vLocal;\n#include <fog_pars_fragment>\n' + NOISE + /* glsl */`
void main(){
 vec2 p=w.xz*.65;
 float e=.10;
 float w1=fbm(p+vec2(uTime*.14,-uTime*.09)),w2=fbm(p*2.1+vec2(-uTime*.18,uTime*.12));
 float a=w1*.65+w2*.35;
 float b=fbm(p+vec2(e,0.)+vec2(uTime*.14,-uTime*.09))*.65+fbm((p+vec2(e,0.))*2.1+vec2(-uTime*.18,uTime*.12))*.35;
 float c=fbm(p+vec2(0.,e)+vec2(uTime*.14,-uTime*.09))*.65+fbm((p+vec2(0.,e))*2.1+vec2(-uTime*.18,uTime*.12))*.35;
 float pd=length(w.xz-uRippleCenter.xz);
 float treadRing=sin(pd*4.8-uTime*6.2)*exp(-pd*.22)*smoothstep(14.,0.,pd);
 float drop1=length(fract(w.xz*.075+vec2(.2,.6))-.5);
 float rainRing=sin(drop1*26.-uTime*4.5)*smoothstep(.45,.04,drop1)*.35;
 float rip=treadRing*.55+rainRing;
 vec3 n=normalize(vec3((a-b)*2.1+rip*.35,1.,(a-c)*2.1+rip*.35));
 vec3 v=normalize(cameraPosition-w);
 float fres=pow(1.-max(dot(n,v),0.),2.3);
 vec3 r=reflect(-v,n);
 float isNight=smoothstep(.2,.8,uCelestialMode);
 // Natural blue-teal mirror water reflecting Sky + Sun/Moon + warm buildings + subtle neon glints!
 vec3 sky=mix(low*1.25,high*1.15,smoothstep(0.,.55,max(r.y,0.)));
 vec3 deep=mix(vec3(.05,.18,.34),vec3(.04,.09,.20),isNight);
 vec3 col=mix(deep,sky,.38+.58*fres);
 vec3 orbDir=normalize(vec3(-.14,.32,-.93));
 float orbSpec=pow(max(dot(r,orbDir),0.),40.)*.95+pow(max(dot(r,orbDir),0.),150.)*1.15;
 float waveBreak=.52+.48*sin(w.z*7.5+w.x*1.2+uTime*3.2+w1*6.);
 vec3 orbTint=mix(vec3(1.,.78,.34),vec3(.78,.92,1.),isNight);
 col+=orbTint*orbSpec*waveBreak;
 // Subtle city window & neon reflections dancing across horizontal waves (not overwhelming!)
 float colWave=sin(w.x*.65+w1*2.8);
 float lightCols=pow(max(0.,abs(colWave)),6.)*smoothstep(.08,.68,fres)*(.58+.42*sin(w.z*4.8-uTime*2.6));
 vec3 cityRefl=mix(vec3(1.,.78,.42),mix(vec3(.15,.88,.96),vec3(1.,.26,.48),step(0.,colWave)),.45);
 col+=cityRefl*lightCols*.42;
 float crest=smoothstep(.18,.52,abs(rip));
 col+=mix(vec3(.55,.88,1.),glow,.35)*crest*.55;
 float shore=smoothstep(uRadius*.80,uRadius*.99,length(vLocal));
 col+=vec3(.38,.66,.86)*shore*(.22+.28*w2);
 gl_FragColor=vec4(col,1.);
 #include <fog_fragment>
 gl_FragColor.a=0.88;}`
    }))
  }
  const pond = new THREE.Mesh(keep(new THREE.CircleGeometry(POND.r * 1.12, 56).rotateX(-Math.PI / 2)), makeWaterMat(POND.r * 1.12))
  pond.position.set(POND.x, -1.35, POND.z)
  // City Reflecting Plaza Basin — shimmering dark-mirror water right inside the City Plaza so you immediately see reflections & ripples!
  const cityBasin = new THREE.Mesh(keep(new THREE.CircleGeometry(10.5, 48).rotateX(-Math.PI / 2)), makeWaterMat(10.5))
  cityBasin.position.set(-62, 0.05, 0)
  place.add(sails, cap, pond, cityBasin)

  let mark = null, cityTowers = []
  function dawn(next) {                          // a whole world from a number
    seed = next >>> 0
    light = LIGHTS[seed % LIGHTS.length]
    for (const k of ['zenith', 'high', 'low', 'glow']) skyUniforms[k].value.set(light[k])
    for (const k of ['low', 'high', 'glow']) {
      pond.material.uniforms[k].value.set(light[k])
      cityBasin.material.uniforms[k].value.set(light[k])
    }
    sun.color.set(light.sun); fill.color.set(light.ambient); fill.groundColor.set(light.soil); fog.color.set(light.fog)
    landUniforms.uSoil.value.set(light.soil)
    grass.material.uniforms.uGrass.value.copy(landUniforms.uGrass.value); grass.material.uniforms.uTip.value.set(light.glow).lerp(new THREE.Color('#9fd08a'), .55); grass.material.uniforms.uSun.value.set(light.sun)
    untouched = groundOf(seed)
    for (let k = 0; k < EDGE; k++) for (let i = 0; i < EDGE; i++) {
      const wx = i - HALF, wz = k - HALF
      let y = untouched(wx, wz)
      if (baseCutout) {
        const dx = wx < baseCutout.x0 ? baseCutout.x0 - wx : wx > baseCutout.x1 ? wx - baseCutout.x1 : 0
        const dz = wz < baseCutout.z0 ? baseCutout.z0 - wz : wz > baseCutout.z1 ? wz - baseCutout.z1 : 0
        const dist = Math.hypot(dx, dz)
        if (dist === 0) {
          const inset = Math.min(wx - baseCutout.x0, baseCutout.x1 - wx, wz - baseCutout.z0, baseCutout.z1 - wz)
          y = inset > 0.6 ? -0.18 : 0
        } else if (dist < 7) {
          const t = dist / 7
          y *= t * t * (3 - 2 * t)
        }
      }
      first[at(i, k)] = y
    }
    heights.set(first); wound.fill(0); heat.fill(0)
    pieces.rewind({count: 0, structures: 0}); rise.clear()
    const old = meadowBlocks(seed, ground)
    const keepCluster = list => !baseCutout || !list.some(b => inCutout(b.x, b.z, 2.2))
    cityTowers = []
    for (const b of cityBlocks(seed)) {
      const ids = build(b)
      if (b.length >= 24 && ids.length) {
        let minX = Infinity, maxX = -Infinity, minZ = Infinity, maxZ = -Infinity, maxY = -Infinity
        for (const blk of b) {
          minX = Math.min(minX, blk.x - blk.w / 2); maxX = Math.max(maxX, blk.x + blk.w / 2)
          minZ = Math.min(minZ, blk.z - blk.d / 2); maxZ = Math.max(maxZ, blk.z + blk.d / 2)
          if (blk.kind !== 5 && blk.kind !== 4) maxY = Math.max(maxY, blk.y + blk.h / 2)
        }
        if (maxY >= 5.5) cityTowers.push({cx: (minX + maxX) / 2, cz: (minZ + maxZ) / 2, w: maxX - minX, d: maxZ - minZ, topY: maxY, sampleIdx: ids[Math.floor(ids.length / 2)]})
      }
    }
    for (const b of old.blocks.filter(keepCluster)) build(b)
    mark = pieces.mark()
    cap.position.set(26, old.mill + 1.1, -42); sails.position.set(26, old.mill - .1, -38.9)
    sow()
    reshape(-HALF, -HALF, HALF, HALF)
    flush()
  }

  /** depth > 0 digs, < 0 raises. hot: how much it glows afterwards. */
  function carve(x, z, r, depth, hot = 0) {
    for (let k = Math.max(0, Math.floor(z - r + HALF)); k <= Math.min(CELLS, Math.ceil(z + r + HALF)); k++) for (let i = Math.max(0, Math.floor(x - r + HALF)); i <= Math.min(CELLS, Math.ceil(x + r + HALF)); i++) {
      const l = Math.hypot(i - HALF - x, k - HALF - z) / r
      if (l >= 1) continue
      const p = at(i, k), f = (1 - l * l) ** 1.5
      heights[p] = Math.max(first[p] - 9, Math.min(first[p] + 14, heights[p] - depth * f))
      wound[p] = Math.min(1, wound[p] + Math.abs(depth) * f * .5); heat[p] = Math.min(1, heat[p] + hot * f)
    }
  }
  function dig(from, to, r, depth, hot) {
    const l = Math.hypot(to[0] - from[0], to[1] - from[1]), n = Math.max(1, Math.ceil(l / (r * .5)))
    for (let i = 0; i <= n; i++) carve(from[0] + (to[0] - from[0]) * i / n, from[1] + (to[1] - from[1]) * i / n, r, depth * .42, hot * .5)
    const x0 = Math.min(from[0], to[0]) - r, x1 = Math.max(from[0], to[0]) + r, z0 = Math.min(from[1], to[1]) - r, z1 = Math.max(from[1], to[1]) + r
    reshape(x0, z0, x1, z1)
    pieces.wake((x0 + x1) / 2, (z0 + z1) / 2, Math.hypot(x1 - x0, z1 - z0) / 2)
  }
  const healing = []
  return {
    group, place, fog, pieces, ground, sun, heights: first, get seed() { return seed }, get light() { return light },
    dawn,
    dig: (from, to, r, depth, hot = 0) => dig(from, to, r, depth, hot),
    crater(x, z, r, depth, hot = 0) { carve(x, z, r, depth, hot); reshape(x - r, z - r, x + r, z + r); pieces.wake(x, z, r) },
    /** A baked piece of land: n x n heights over size metres. It becomes the untouched ground, so Reset keeps it. */
    patch(data, n, size, x, z) {
      const half = size / 2
      for (let k = 0; k < EDGE; k++) for (let i = 0; i < EDGE; i++) {
        const u = (i - HALF - x + half) / size * (n - 1), v = (k - HALF - z + half) / size * (n - 1)
        if (u < 0 || v < 0 || u >= n - 1 || v >= n - 1) continue
        const a = Math.floor(u), b = Math.floor(v), s = u - a, t = v - b, o = b * n + a
        const add = (data[o] * (1 - s) + data[o + 1] * s) * (1 - t) + (data[o + n] * (1 - s) + data[o + n + 1] * s) * t
        first[at(i, k)] += add; heights[at(i, k)] += add
      }
      reshape(x - half, z - half, x + half, z + half)
    },
    mend(x, z, r) { healing.push({x, z, r, left: 1.6}); return pieces.mend(x, z, r) },
    /** A ring or row of walls that comes up out of the ground and stays until Reset. */
    raise(blocks) { const ids = build(blocks); ids.forEach((id, i) => rise.set(id, .7 + i % 7 * .06)); return ids },
    reset() { pieces.rewind(mark); pieces.reset(); rise.clear(); healing.length = broken.length = 0; heights.set(first); wound.fill(0); heat.fill(0); reshape(-HALF, -HALF, HALF, HALF); flush() },
    tread(list) {
      grass.material.uniforms.uTread.value.forEach((v, i) => { const t = list[i]; t ? v.set(t.x, 0, t.z, t.r) : v.set(0, 0, 0, 0) })
      if (list[0]) {
        pond.material.uniforms.uRippleCenter.value.set(list[0].x, 0, list[0].z)
        cityBasin.material.uniforms.uRippleCenter.value.set(list[0].x, 0, list[0].z)
      }
    },
    update(dt, focus) {
      if (!embed) {
        sun.target.position.set(focus.x, 0, focus.z)
        sun.position.copy(skyUniforms.uSun.value).multiplyScalar(110).setY(70).add(sun.target.position)
      }
      sails.rotation.z -= dt * .38
      sails.visible = cap.visible = true
      if (pieces.moving.size) pieces.step(Math.min(dt, 1 / 30))
      for (const [id, left] of rise) { left > dt ? rise.set(id, left - dt) : rise.delete(id); pieces.dirty.add(id) }
      for (const h of healing) {
        h.left -= dt
        const k = 1 - Math.exp(-dt * 3.4)
        for (let j = Math.max(0, Math.floor(h.z - h.r + HALF)); j <= Math.min(CELLS, h.z + h.r + HALF); j++) for (let i = Math.max(0, Math.floor(h.x - h.r + HALF)); i <= Math.min(CELLS, h.x + h.r + HALF); i++) {
          if (Math.hypot(i - HALF - h.x, j - HALF - h.z) > h.r) continue
          const p = at(i, j)
          heights[p] += (first[p] - heights[p]) * k; wound[p] *= 1 - k; heat[p] *= 1 - k
        }
        reshape(h.x - h.r, h.z - h.r, h.x + h.r, h.z + h.r)
      }
      while (healing[0]?.left <= 0) healing.shift()
      flush()
      for (const i of closing) {                          // comes apart in a tenth of a second, closes in one
        const fly = pieces.moving.has(i)
        loose[i] = fly ? Math.min(1, loose[i] + dt * 9) : Math.max(0, loose[i] - dt)
        if (!fly && !loose[i]) closing.delete(i)
        box.attributes.loose.needsUpdate = true
      }
    },
    /** Blocks that broke since somebody last looked; the spell effects turn them into flying symbols and empty the list. */
    broken, tintOf: id => draw[0].getColorAt(id, colour) ?? colour,
    bindInk(sheet) { ink.tInk.value = sheet.tInk.value; ink.uInkGrid.value = sheet.uInkGrid.value; cell = sheet.uInkCell },
    stats: () => ({blocks: pieces.count, standing: pieces.standing(), moving: pieces.moving.size}),
    /** The two waters, for whoever draws their surface: flat meshes, y in this world. */
    waters: [pond, cityBasin],
    getCitySkyscrapers: () => cityTowers.map(t => ({...t})),
    setBiomeColors({grass: gCol, tip, soil: sCol, heat: hCol, fog: fCol, low: lCol, high: hiCol, glow: glCol} = {}) {
      if (gCol) { landUniforms.uGrass.value.set(gCol); grass.material.uniforms.uGrass.value.set(gCol) }
      if (tip) grass.material.uniforms.uTip.value.set(tip)
      if (sCol) landUniforms.uSoil.value.set(sCol)
      if (hCol) landUniforms.uHeat.value.set(hCol)
      if (fCol) fog.color.set(fCol)
      for (const wMesh of [pond, cityBasin]) {
        if (lCol) wMesh.material.uniforms.low.value.set(lCol)
        if (hiCol) wMesh.material.uniforms.high.value.set(hiCol)
        if (glCol) wMesh.material.uniforms.glow.value.set(glCol)
      }
    },
    setTimeOfDay(isNight) {
      const v = isNight ? 1.0 : 0.0
      pond.material.uniforms.uCelestialMode.value = v
      cityBasin.material.uniforms.uCelestialMode.value = v
    },
    dispose() { for (const o of owned) o.dispose(); for (const mesh of draw) mesh.dispose(); sun.shadow.map?.dispose(); group.removeFromParent() },
  }
}

// A cube whose edges catch the light.
function bevelled(b) {
  const g = new THREE.BoxGeometry(1, 1, 1, 3, 3, 3), p = g.attributes.position, n = g.attributes.normal, v = new THREE.Vector3(), c = new THREE.Vector3()
  for (let i = 0; i < p.count; i++) {
    v.fromBufferAttribute(p, i)
    const snap = x => Math.abs(x) > .4 ? x : Math.sign(x) * (.5 - b)
    v.set(snap(v.x), snap(v.y), snap(v.z))
    c.copy(v).clampScalar(-.5 + b, .5 - b)
    v.sub(c)
    if (v.lengthSq() > 1e-9) { v.normalize(); n.setXYZ(i, v.x, v.y, v.z); c.addScaledVector(v, b) }
    p.setXYZ(i, c.x, c.y, c.z)
  }
  g.deleteAttribute('uv')
  return g
}
