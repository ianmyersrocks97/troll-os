// From the drawn world to the screen: titans become characters, light blooms, and the trip through hyperspace happens here.
// Ported from Ian's AsciiTitanPass.ts: one lookup per cell, no buffer copies, nothing PowerVR dislikes.
// Added: titans are hidden by what stands in front of them (the draft drew them over everything).
import * as THREE from 'spatial-three'

// Dark to light, then the broken ones, then what spells throw about.
export const RAMP = ' .:-=+*#%@', BROKEN = '01xF!#', LOOSE = '{}[]<>/\\&$?01+*'
const GLYPHS = RAMP + BROKEN + LOOSE, COLS = 8, ROWS = 4

/** All characters on one small picture, brightness only. */
export async function glyphAtlas() {
  await document.fonts.load('700 48px Glyph').catch(() => {})
  const c = document.createElement('canvas'), g = c.getContext('2d')
  c.width = COLS * 48; c.height = ROWS * 64
  g.fillStyle = '#000'; g.fillRect(0, 0, c.width, c.height)
  g.fillStyle = '#fff'; g.font = '700 54px Glyph, monospace'; g.textAlign = 'center'; g.textBaseline = 'middle'
  ;[...GLYPHS].forEach((ch, i) => g.fillText(ch, (i % COLS + .5) * 48, (Math.floor(i / COLS) + .53) * 64))
  const t = new THREE.CanvasTexture(c)
  t.generateMipmaps = false; t.minFilter = THREE.LinearFilter; t.flipY = false
  return t
}
export const GLYPH = /* glsl */`
uniform sampler2D tAtlas;
float glyph(float i,vec2 q){vec2 c=vec2(mod(i,${COLS}.),floor(i/${COLS}.));return textureLod(tAtlas,(c+clamp(q,.02,.98))/vec2(${COLS}.,${ROWS}.),0.).r;}`
export const looseGlyph = n => RAMP.length + BROKEN.length + Math.floor(n * LOOSE.length)

const quad = 'varying vec2 vUv;void main(){vUv=uv;gl_Position=vec4(position.xy,0.,1.);}'
export function createPost(renderer, {lean, atlas, shared}) {
  const type = THREE.HalfFloatType, target = (o = {}) => new THREE.WebGLRenderTarget(4, 4, {type, depthBuffer: false, ...o})
  const scene = target({depthBuffer: true, samples: lean ? 0 : 4, depthTexture: new THREE.DepthTexture(4, 4, THREE.UnsignedIntType)})
  const titans = target({depthBuffer: true})
  const LEVELS = lean ? 3 : 5, down = Array.from({length: LEVELS}, () => target()), up = Array.from({length: LEVELS - 1}, () => target())
  const uRes = {value: new THREE.Vector2()}
  const pass = (fragmentShader, uniforms, extra) => new THREE.ShaderMaterial({vertexShader: quad, fragmentShader, uniforms, depthTest: false, depthWrite: false, ...extra})
  const bright = pass(`varying vec2 vUv;uniform sampler2D t;uniform vec2 px;uniform float first;
void main(){vec3 c=texture2D(t,vUv).rgb*.25;for(int i=0;i<4;i++){vec2 o=vec2(i<2?-1.:1.,mod(float(i),2.)*2.-1.);c+=texture2D(t,vUv+o*px).rgb*.1875;}
if(first>.5){c=min(c,vec3(12.));float l=max(c.r,max(c.g,c.b));c*=smoothstep(.85,1.9,l);}gl_FragColor=vec4(c,1.);}`, {t: {value: null}, px: {value: new THREE.Vector2()}, first: {value: 0}})
  const spread = pass(`varying vec2 vUv;uniform sampler2D t,below;uniform vec2 px;
void main(){vec3 c=texture2D(below,vUv).rgb*4.;for(int x=-1;x<=1;x++)for(int y=-1;y<=1;y++)if(x!=0||y!=0)c+=texture2D(below,vUv+vec2(x,y)*px).rgb*(x==0||y==0?2.:1.);
gl_FragColor=vec4(c/16.*.85+texture2D(t,vUv).rgb*.6,1.);}`, {t: {value: null}, below: {value: null}, px: {value: new THREE.Vector2()}})
  const {uTime, uDomain, uDomainColor} = shared
  const look = {uWarp: {value: 0}, uHeat: {value: 0}, uHaze: {value: 0}, uSlow: {value: 0}, uFlash: {value: 0}, uCell: {value: new THREE.Vector2(8, 13)}, uSplit: {value: new THREE.Vector4(0, 0, 0, 0)}}
  const final = pass(GLYPH + /* glsl */`
varying vec2 vUv;uniform sampler2D tScene,tTitan,tGlow;uniform vec2 uRes,uCell;uniform float uTime,uWarp,uHeat,uHaze,uSlow,uFlash,uDomain;uniform vec3 uDomainColor;uniform vec4 uSplit;
float h(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
float n2(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h(i),h(i+vec2(1,0)),f.x),mix(h(i+vec2(0,1)),h(i+vec2(1,1)),f.x),f.y);}
vec3 tone(vec3 x){x*=.82;return clamp((x*(2.51*x+.03))/(x*(2.43*x+.59)+.14),0.,1.);}
void main(){
 vec2 mid=vUv-.5,uv=vUv,asp=vec2(uRes.x/uRes.y,1.);float r=length(mid*asp);
 // A cleave: the picture itself is cut and slips along the line.
 if(uSplit.w>.001){float s=dot(mid*asp,uSplit.xy)-uSplit.z;uv+=vec2(-uSplit.y,uSplit.x)/asp*sign(s)*uSplit.w*.05;}
 // Coming down through the air, everything shakes.
 uv+=(vec2(n2(vec2(uTime*31.,3.)),n2(vec2(7.,uTime*29.)))-.5)*.022*uHeat;
 vec3 c=vec3(0.);
 if(uWarp>.001){for(int i=0;i<10;i++){float k=1.-uWarp*.085*float(i)*(.6+r);c+=texture2D(tScene,.5+(uv-.5)*k).rgb;}c*=.1;}
 else c=texture2D(tScene,uv).rgb;
 vec2 px=uv*uRes,id=floor(px/uCell),q=fract(px/uCell);vec4 t=texture2D(tTitan,(id+.5)*uCell/uRes);
 if(t.a>.4){float lum=max(t.r,max(t.g,t.b)),broken=clamp((1.-t.a)*2.,0.,1.);vec3 tint=t.rgb/max(lum,.001);
  float ink=h(id+floor(uTime*3.+h(id)*7.));float level=pow(clamp(lum,0.,1.),.7)*${RAMP.length - 1}.;float pick=clamp(floor(level+ink*.7),1.,${RAMP.length - 1}.);
  if(ink>.975-broken*.7)pick=${RAMP.length}.+floor(h(id+.7)*${BROKEN.length}.);
  float g=glyph(pick,vec2(q.x,1.-q.y));c=mix(c*.06+tint*(.012+lum*.1),tint*(.22+lum*2.6),g*step(broken,h(id+3.3)+.12));}
 c+=texture2D(tGlow,uv).rgb*.42;
 if(uWarp>.001){float a=atan(mid.y*asp.y,mid.x*asp.x),k=a*70.;float id2=floor(k),s=h(vec2(id2,1.)),v=fract(s*7.-uTime*(1.2+s*2.)*uWarp+log(r+.02)*.35);
  float line=smoothstep(.5,.0,abs(fract(k)-.5))*step(.35,s)*smoothstep(.0,.35,v)*smoothstep(1.,.5,v)*smoothstep(.02,.3,r);
  vec3 hue=mix(vec3(.55,.75,1.),mix(vec3(1.,.6,.9),vec3(.5,1.,.85),h(vec2(id2,4.))),.6);c=mix(c,c*.25,uWarp)+hue*line*uWarp*2.6+vec3(.75,.85,1.)*pow(max(0.,1.-r*2.2),3.)*uWarp*1.6;}
 if(uHeat>.001){float a=atan(mid.y,mid.x),f=n2(vec2(a*5.,r*5.-uTime*7.))*.6+n2(vec2(a*13.,r*9.-uTime*13.))*.4;float edge=smoothstep(.22,.75,r+f*.3*uHeat);
  vec3 fire=mix(vec3(.55,.1,.03),vec3(1.,.52,.12),smoothstep(.2,.6,f));fire=mix(fire,vec3(1.,.86,.45),smoothstep(.55,.85,f));c=mix(c,fire*1.7,edge*uHeat*.9);}
 c=mix(c,vec3(.95,.85,.76)*1.5,uHaze);
 float grey=dot(c,vec3(.3,.55,.15));c=mix(c,mix(vec3(grey),c,.55)*vec3(.86,.93,1.22),uSlow*.7);
 c*=1.-smoothstep(.45,1.05,r)*(.42+uSlow*.3);c+=uFlash*vec3(1.,.95,.88);
 c=tone(c);c=mix(c*12.92,1.055*pow(c,vec3(1./2.4))-.055,step(.0031308,c));
 gl_FragColor=vec4(c+(h(px+fract(uTime))-.5)/180.,1.);}`,
  {tScene: {value: scene.texture}, tTitan: {value: titans.texture}, tGlow: {value: (up[0] ?? down[0]).texture}, tAtlas: {value: atlas}, uRes, uTime, uDomain, uDomainColor, ...look})
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), final), flat = new THREE.Scene(), eye = new THREE.Camera()
  mesh.frustumCulled = false
  flat.add(mesh)
  function draw(material, into) { mesh.material = material; renderer.setRenderTarget(into); renderer.render(flat, eye) }
  const clear = new THREE.Color(0, 0, 0)
  return {
    look, depth: scene.depthTexture, size: uRes,
    resize(w, h, ratio) {
      uRes.value.set(w, h)
      look.uCell.value.set(Math.round((lean ? 7 : 6.5) * ratio), Math.round((lean ? 11 : 10.5) * ratio))
      scene.setSize(w, h); titans.setSize(Math.ceil(w / 2), Math.ceil(h / 2))
      down.forEach((t, i) => t.setSize(Math.max(2, w >> i + 1), Math.max(2, h >> i + 1)))
      up.forEach((t, i) => t.setSize(Math.max(2, w >> i + 1), Math.max(2, h >> i + 1)))
    },
    render(world, monsters, camera, into = null) {
      renderer.setRenderTarget(scene); renderer.setClearColor(clear, 1); renderer.clear(); renderer.render(world, camera)
      renderer.setRenderTarget(titans); renderer.setClearColor(clear, 0); renderer.clear()
      if (monsters.children.some(m => m.visible)) renderer.render(monsters, camera)
      let from = scene.texture, w = uRes.value.x, h = uRes.value.y
      down.forEach((t, i) => { Object.assign(bright.uniforms.t, {value: from}); bright.uniforms.px.value.set(1 / w, 1 / h); bright.uniforms.first.value = i ? 0 : 1; draw(bright, t); from = t.texture; w = t.width; h = t.height })
      for (let i = up.length - 1; i >= 0; i--) {
        const below = i === up.length - 1 ? down[i + 1] : up[i + 1]
        spread.uniforms.t.value = down[i].texture; spread.uniforms.below.value = below.texture; spread.uniforms.px.value.set(1 / below.width, 1 / below.height)
        draw(spread, up[i])
      }
      draw(final, into)
    },
    dispose() { for (const t of [scene, titans, ...down, ...up]) t.dispose(); scene.depthTexture.dispose(); for (const m of [bright, spread, final]) m.dispose(); mesh.geometry.dispose() },
  }
}
