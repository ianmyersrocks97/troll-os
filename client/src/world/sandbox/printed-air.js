// Water, mist and clouds as loose symbols that lie in the world: every symbol is one point that stands upright, takes the light of
// the place and is pushed about. How many of them show does the shading; between them it is dark.
//   water: symbols ride on the surface, a ripple throws them outwards and leaves a gap behind it
//   mist:  symbols drift in banks near the ground and part round whoever walks through
//   cloud: the same, far up
// A blow, a spell or a footstep is one `stir`; the graphics card works out from its age where every symbol is now.
import {CLOTH_ALPHA} from '../../../../scaffold/interface/genesis/arena/realm-ascii-shader.mjs'
import {NOISE} from '../../../../scaffold/interface/genesis/arena/noise.mjs'
import {PRINT, onPrintMode} from './printed-body.js'

export const STIRS = 10, LAMPS = 16, POOLS = 4, WALKERS = 8

const COMMON = /* glsl */`
uniform vec4 uStir[${STIRS}],uLampAt[${LAMPS}],uWalk[${WALKERS}],uPrintGrid;uniform vec3 uLampCol[${LAMPS}];uniform float uTime,uPrintDev;
varying vec3 vInk;varying vec2 vTurn;varying float vGlyph;
${NOISE}
void put(vec3 at,float size,float turn,float heavy,vec3 ink){
 vec4 mv=viewMatrix*vec4(at,1.);gl_Position=projectionMatrix*mv;
 gl_PointSize=clamp(size*uPrintDev*projectionMatrix[1][1]/max(.05,-mv.z),2.,64.);
 vInk=ink;vTurn=vec2(cos(turn),sin(turn));vGlyph=clamp(floor(heavy*uPrintGrid.z),1.,uPrintGrid.z-1.);}
void none(){gl_Position=vec4(2.,2.,2.,1.);gl_PointSize=0.;vInk=vec3(0.);vTurn=vec2(1.,0.);vGlyph=1.;}
`
const FRAG = /* glsl */`
uniform sampler2D tPrint;uniform vec4 uPrintGrid;uniform float uRow,uPrintMode;varying vec3 vInk;varying vec2 vTurn;varying float vGlyph;
void main(){
 if(uPrintMode<.5){float r=length(gl_PointCoord-.5);if(r>.48)discard;float soft=smoothstep(.48,.06,r);float alpha=uRow<2.5?soft*.68:soft*.24;gl_FragColor=vec4(vInk,alpha);return;}
 vec2 q=gl_PointCoord-.5;q=vec2(q.x*vTurn.x-q.y*vTurn.y,q.x*vTurn.y+q.y*vTurn.x);q=q*vec2(1.6,1.)+.5;
 if(q.x<.03||q.y<.03||q.x>.97||q.y>.97)discard;
 float ink=min(1.,texture2D(tPrint,(vec2(vGlyph,uRow)+q)/uPrintGrid.xy).r*1.4);if(ink<.3)discard;
 gl_FragColor=vec4(vInk*ink,${CLOTH_ALPHA.toFixed(2)});}`

const WATER = COMMON + /* glsl */`
attribute float level;uniform vec4 uPool[${POOLS}];uniform float uPoolY[${POOLS}],uCell,uHalf,uNight;uniform vec3 low,high,glow;
void main(){
 float cell=uCell*exp2(level*.5);vec2 c=floor(cameraPosition.xz/cell+.5)*cell,id=floor(cameraPosition.xz/cell+.5)+position.xz;
 float h=h21(fract(id*.0137)*97.+level*3.1),h2=h21(fract(id.yx*.0171)*89.+level*5.7);
 vec2 p=c+(position.xz+(vec2(h,h2)-.5)*.8)*cell;
 float far=distance(p,cameraPosition.xz),reach=uHalf*cell*.96;
 // Each ring of the net is a little coarser than the one inside it, so symbols keep about one size on the glass.
 if(far>reach||(level>.5&&far<reach*.7071)){none();return;}
 float y=-1e4,edge=0.;
 for(int i=0;i<${POOLS};i++){vec4 q=uPool[i];if(q.z<=0.)continue;vec2 d=(p-q.xy)/q.z;float e=q.w>0.?max(abs(d.x),abs(p.y-q.y)/q.w):length(d);if(e<1.){y=uPoolY[i];edge=e;}}
 if(y<-9e3){none();return;}
 // The surface: slow swell, small chop.
 float sw=fbm(p*.5+vec2(uTime*.16,-uTime*.1)),ch=vnoise(p*2.6+vec2(-uTime*.7,uTime*.5));
 vec2 lean=vec2(sw-fbm((p+vec2(.25,0.))*.5+vec2(uTime*.16,-uTime*.1)),sw-fbm((p+vec2(0.,.25))*.5+vec2(uTime*.16,-uTime*.1)))*2.2+(ch-.5)*vec2(.10,.16);
 vec2 push=vec2(0.);float crest=0.,gap=0.;
 for(int i=0;i<${STIRS};i++){vec4 s=uStir[i];float age=uTime-s.z;if(age<0.||age>4.5||s.w<=0.)continue;vec2 d=p-s.xy;float r=length(d)+.001,front=age*(1.7+.5*min(s.w,3.)),k=min(s.w,3.)*exp(-age*1.05),w=.32+.16*age;
  float a=exp(-pow((r-front)/w,2.)),b=exp(-pow((r-front+w*2.1)/w,2.)),second=exp(-pow((r-front*.55)/w,2.))*.5;
  push+=d/r*(a-.45*b)*k*.5;crest+=(a+second)*k;gap+=b*k;}
 for(int i=0;i<${WALKERS};i++){vec4 s=uWalk[i];if(s.w<=0.)continue;vec2 d=p-s.xz;float r=length(d)+.001,k=smoothstep(s.w*1.7,s.w*.5,r)*step(abs(s.y-y),2.6);push+=d/r*k*.4;gap+=k*.8;crest+=smoothstep(.22,0.,abs(r-s.w*1.5))*.16*step(abs(s.y-y),2.6);}
 lean+=push*.9;p+=push;vec3 at=vec3(p.x,y+.02+(sw-.45)*.10+min(crest,2.)*.13,p.y);
 vec3 n=normalize(vec3(lean.x,1.,lean.y)),v=normalize(cameraPosition-at),r=reflect(-v,n);r.y=abs(r.y);
 float fres=pow(1.-max(dot(n,v),0.),2.6);
 vec3 sky=mix(low*1.2,high*1.1,smoothstep(0.,.55,r.y)),col=mix(mix(vec3(.05,.20,.34),vec3(.04,.11,.22),uNight),sky,.25+.6*fres);
 float tone=.24+.30*fres+.5*(sw-.42)+.18*(ch-.5);
 vec3 orb=normalize(vec3(-.14,.32,-.93)),orbCol=mix(vec3(1.,.8,.42),vec3(.80,.92,1.),uNight);float o=pow(max(dot(r,orb),0.),34.);
 tone+=o*.85;col+=orbCol*o*1.3;
 // Every lamp and every screen lies in the water as a broken column of its own colour.
 for(int i=0;i<${LAMPS};i++){vec4 l=uLampAt[i];if(l.w<=0.)continue;vec3 d=l.xyz-at;float len=length(d);d/=len;vec2 a=normalize(r.xz+1e-4),b=normalize(d.xz+1e-4);
  float side=1.-dot(a,b),k=exp(-side*140.)*exp(-pow((r.y-d.y)*2.1,2.))*l.w/(1.+len*len*.004)+.35*l.w/(1.+len*len*.35);tone+=k*.8;col+=uLampCol[i]*k*1.5;}
 tone+=min(crest,1.6)*.6-min(gap,1.4)*.75;col+=mix(vec3(.45,.74,.95),glow,.25)*min(crest,1.2)*.30;
 // Foam gathers along the bank.
 float bank=smoothstep(.93,.99,edge)*vnoise(p*1.6+uTime*.3);tone+=bank*.45;col+=vec3(.35,.52,.62)*bank*.35;
 // Seen flat, rows of symbols fall on top of each other: fewer of them then.
 float keep=clamp(v.y*2.6+.10,.16,1.);
 if(h2>keep||tone<h*.92){none();return;}
 float heavy=clamp(.18+tone*.55+.25*h2,0.,.95);
 col=col/(1.+.45*max(col.r,max(col.g,col.b)));
 put(at,cell*mix(1.7,2.4,1.-keep)*(.8+.35*min(tone,1.)),(h-.5)*.5+push.x*2.2,heavy,col*(.55+.85*min(tone,1.3)));}`

const MIST = COMMON + /* glsl */`
uniform vec3 uCentre,uBox,uMist,uMistLit;uniform vec4 uBank;uniform float uDense,uNight,uSize;
void main(){
 vec3 seed=position;float h=h21(seed.xz*91.7),h2=h21(seed.zy*57.3);
 vec2 wind=vec2(uTime*uBank.x,uTime*uBank.y);vec3 p;p.xz=uCentre.xz+mod(seed.xz*uBox.xz+wind-uCentre.xz,uBox.xz)-uBox.xz*.5;
 float up=seed.y*seed.y;p.y=uCentre.y+up*uBox.y;
 // Banks: thick here, nothing there, and slowly changing.
 vec2 q=p.xz*uBank.z-wind*.35*uBank.z;float bank=smoothstep(uBank.w,uBank.w+.24,fbm(q)+.16*(fbm(q*3.1+up*2.+uTime*.05)-.45));
 float near=distance(p,cameraPosition),rim=max(abs(p.x-uCentre.x)/uBox.x,abs(p.z-uCentre.z)/uBox.z)*2.;
 float dense=bank*uDense*(1.-up*.75)*smoothstep(1.,.75,rim)*smoothstep(2.5,10.,near);
 p.x+=sin(uTime*.5+h*40.)*.18;p.y+=sin(uTime*.7+h2*30.)*.10;p.z+=cos(uTime*.43+h2*50.)*.18;
 float torn=0.;
 for(int i=0;i<${WALKERS};i++){vec4 s=uWalk[i];if(s.w<=0.)continue;vec3 d=p-s.xyz;d.y*=.45;float r=length(d)+.001,R=s.w*2.6,k=smoothstep(R,0.,r);p.xz+=d.xz/r*k*R*.75;p.y+=k*.25;torn+=smoothstep(R*1.3,R*.6,r)*.5;}
 for(int i=0;i<${STIRS};i++){vec4 s=uStir[i];float age=uTime-s.z;if(age<0.||age>6.||s.w<=0.)continue;vec2 d=p.xz-s.xy;float r=length(d)+.001,R=1.6+s.w*1.5,k=smoothstep(R*2.,0.,r)*(1.-exp(-age*7.))*exp(-age*.6);p.xz+=d/r*k*R;p.y+=k*.8*h;torn+=k;}
 if(dense<h*.96+.02){none();return;}
 vec3 col=mix(uMist,uMistLit,.25+.5*bank*(1.-up));
 for(int i=0;i<${LAMPS};i++){vec4 l=uLampAt[i];if(l.w<=0.)continue;float d=distance(p,l.xyz);col+=uLampCol[i]*l.w*.9/(1.+d*d*.22);}
 float turn=(h-.5)*1.2+torn*(h2-.5)*7.+uTime*(h-.5)*.35;
 col=col/(1.+.5*max(col.r,max(col.g,col.b)));
 put(p,uSize*(.095+.07*h2)*(1.+near*.03),turn,.10+.40*h2+.3*dense,col*(.42+.8*dense)*(1.-.5*up));}`

const CLOUD = COMMON + /* glsl */`
uniform vec3 low,high,glow;uniform float uNight,uDense;
void main(){
 vec3 n=normalize(position);float h=h21(n.xz*173.1+n.y),h2=h21(n.zy*131.7);
 // The same clouds the sky itself draws, so the symbols lie on their light.
 vec2 p=n.xz/(abs(n.y)+.22);float f=fbm(p*1.7+vec2(uTime*.007,-uTime*.003)),w=smoothstep(.38,.76,f)*smoothstep(.02,.16,n.y);
 if(w*uDense<h*.9+.04){none();return;}
 float rim=smoothstep(.10,.0,f-.50),moon=pow(max(dot(n,normalize(vec3(-.14,.32,-.93))),0.),9.);
 vec3 col=mix(low*1.15,mix(vec3(.95,.97,1.),vec3(.52,.62,.88),uNight),.30+.35*w)+mix(vec3(1.,.8,.5),vec3(.7,.85,1.),uNight)*moon*(.35+.5*rim)+glow*.10*smoothstep(.35,.05,n.y);
 vec3 at=cameraPosition+n*330.;at.x+=sin(uTime*.2+h*30.)*.8;
 put(at,(3.6+2.4*h2)*(.8+.4*w),(h-.5)*.7,.16+.5*w+.2*h2,col*(.40+.6*w));}`

/** One for each place. centre: null follows the eye (city); otherwise the mist stays there (tree, realm). */
export function createPrintedAir({THREE, scene, time, sky, lean = false, pools = [], mist = null, clouds = true, fallback = null}) {
  const vec = (n, C) => Array.from({length: n}, () => new C()), group = new THREE.Group(); group.name = 'printed-air'; scene.add(group)
  const shared = {
    tPrint: PRINT.tPrint, uPrintGrid: PRINT.uPrintGrid, uPrintDev: PRINT.uPrintDev, uPrintMode: PRINT.uPrintMode, uTime: time,
    uStir: {value: vec(STIRS, THREE.Vector4)}, uLampAt: {value: vec(LAMPS, THREE.Vector4)}, uLampCol: {value: vec(LAMPS, THREE.Color)}, uWalk: {value: vec(WALKERS, THREE.Vector4)},
    low: sky.low, high: sky.high, glow: sky.glow, uNight: sky.uCelestialMode,
  }
  const owned = [], layers = []
  const applyMode = (mat, mesh, mode) => {
    const sym = mode >= 0.5
    mat.transparent = !sym
    mat.depthWrite = sym
    mat.needsUpdate = true
    mesh.renderOrder = sym ? 0 : 2
  }
  const draw = (geometry, vertexShader, uniforms, row, blending) => {
    const material = new THREE.ShaderMaterial({vertexShader, fragmentShader: FRAG, uniforms: {...shared, uRow: {value: row}, ...uniforms}})
    const m = new THREE.Points(geometry, material); m.frustumCulled = false; applyMode(material, m, PRINT.uPrintMode.value)
    layers.push([material, m]); owned.push(geometry, material); group.add(m); return m
  }
  const offMode = onPrintMode(mode => { for (const [mat, m] of layers) applyMode(mat, m, mode) })
  const points = (n, at) => { const g = new THREE.BufferGeometry(), a = new Float32Array(n * 3); for (let i = 0; i < n; i++) a.set(at(i), i * 3); g.setAttribute('position', new THREE.BufferAttribute(a, 3)); return g }
  let water = null, fog = null
  if (pools.length) {
    const side = lean ? 96 : 160, levels = lean ? 9 : 10, n = side * side * levels
    const g = points(n, i => [i % side - side / 2, 0, Math.floor(i / side) % side - side / 2]), l = new Float32Array(n)
    for (let i = 0; i < n; i++) l[i] = Math.floor(i / side / side)
    g.setAttribute('level', new THREE.BufferAttribute(l, 1))
    const at = vec(POOLS, THREE.Vector4), y = new Array(POOLS).fill(0)
    pools.forEach((p, i) => { at[i].set(p.x, p.z, p.r ?? p.w / 2, p.r ? 0 : p.d / 2); y[i] = p.y })
    water = draw(g, WATER, {uPool: {value: at}, uPoolY: {value: y}, uCell: {value: lean ? .055 : .032}, uHalf: {value: side / 2}}, 1)
  }
  if (mist) {
    const {centre = null, box = [56, 5, 56], colour = '#7f92b8', lit = '#c4d2ee', dense = .85, count = 60000, size = 1, wind = [.35, .12], scale = .11, bare = .37} = mist
    fog = draw(points(lean ? count >> 1 : count, () => [Math.random(), Math.random(), Math.random()]), MIST, {uCentre: {value: new THREE.Vector3(...(centre ?? [0, 0, 0]))}, uBox: {value: new THREE.Vector3(...box)},
      uMist: {value: new THREE.Color(colour)}, uMistLit: {value: new THREE.Color(lit)}, uBank: {value: new THREE.Vector4(...wind, scale, bare)}, uDense: {value: dense}, uSize: {value: size}}, 5)
    fog.userData.follows = !centre
  }
  if (clouds) draw(points(lean ? 8000 : 26000, i => { const a = i * 2.39996, y = .03 + .93 * ((i * .61803) % 1) ** 1.5; return [Math.cos(a) * Math.sqrt(1 - y * y), y, Math.sin(a) * Math.sqrt(1 - y * y)] }), CLOUD, {uDense: {value: 1}}, 5)
  let next = 0
  return {
    group, uniforms: shared,
    get fog() { return fog?.material.uniforms ?? null },
    /** Something strikes water or mist at (x, z). */
    stir(x, z, force = 1) { shared.uStir.value[next++ % STIRS].set(x, z, time.value, Math.min(3, Math.max(0, force))) },
    /** [{x, y, z, power, colour}]: what the water mirrors and what lights the mist. */
    lamps(list) { for (let i = 0; i < LAMPS; i++) { const l = list[i]; shared.uLampAt.value[i].set(l?.x ?? 0, l?.y ?? 0, l?.z ?? 0, l?.power ?? 0); if (l) shared.uLampCol.value[i].set(l.colour) } },
    /** Whoever stands in it: nearest first, {x, y, z, r}. */
    walkers(list) { shared.uWalk.value.forEach((v, i) => { const w = list[i]; w ? v.set(w.x, w.y, w.z, w.r) : v.set(0, 0, 0, 0) }) },
    /** What the mist looks like here: {colour, lit, dense, bare}. */
    weather({colour, lit, dense, bare} = {}) { const u = fog?.material.uniforms; if (!u) return; if (colour) u.uMist.value.set(colour); if (lit) u.uMistLit.value.set(lit); if (Number.isFinite(dense)) u.uDense.value = dense; if (Number.isFinite(bare)) u.uBank.value.w = bare },
    follow(x, ground, z) { if (fog?.userData.follows) fog.material.uniforms.uCentre.value.set(x, ground, z) },
    inPool: (x, z) => pools.some(p => p.r ? Math.hypot(x - p.x, z - p.z) < p.r : Math.abs(x - p.x) < p.w / 2 && Math.abs(z - p.z) < p.d / 2),
    dispose() { offMode(); group.removeFromParent(); for (const o of owned) o.dispose() },
  }
}

/** The body of the water under its symbols: dark, a little lighter towards the horizon, nothing printed on it. */
export function waterBed({THREE, sky, keepUniforms = {}}) {
  return new THREE.ShaderMaterial({side: THREE.DoubleSide, uniforms: {low: sky.low, high: sky.high, uNight: sky.uCelestialMode, uPrintMode: PRINT.uPrintMode, uPrintTime: PRINT.uPrintTime, ...keepUniforms},
    vertexShader: 'varying vec3 w;void main(){vec4 a=modelMatrix*vec4(position,1.);w=a.xyz;gl_Position=projectionMatrix*viewMatrix*a;}',
    fragmentShader: `varying vec3 w;uniform vec3 low,high;uniform float uNight,uPrintMode,uPrintTime;void main(){vec3 v=normalize(cameraPosition-w);float f=pow(1.-clamp(v.y,0.,1.),3.);
      if(uPrintMode<.5){float rip=sin(w.x*2.4+uPrintTime*1.8)*cos(w.z*2.1-uPrintTime*1.4)*.5+.5;vec3 deep=mix(vec3(.07,.24,.40),vec3(.03,.09,.20),uNight);vec3 surf=mix(deep,mix(low,high,.55)*1.15,.22+.58*f)+vec3(.14,.22,.28)*pow(rip,3.)*(.25+.45*(1.-uNight));gl_FragColor=vec4(surf,.88);return;}
      gl_FragColor=vec4(mix(mix(vec3(.012,.045,.085),vec3(.006,.018,.042),uNight),mix(low,high,.6)*.34,f*.7),${CLOTH_ALPHA.toFixed(2)});}`})
}
