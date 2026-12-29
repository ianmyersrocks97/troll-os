import {STRUCTURAL_GLYPH} from './ascii/glyph.mjs'
import catalog from './ascii/semantic-catalog.json' with {type:'json'}

// Multi-material and depth-LOD ASCII shader source shared by
// scaffold/interface/genesis/arena/post.mjs (live WebGL2 pass) and client/src/world/realms/ascii-shader.js.
// Single source of truth so unit tests verify the exact live GLSL fragment compiled by post.mjs.
//
// Material IDs encoded into tScene.a (zero extra passes, zero conflict with Time-Stone rings @ 0.20 or hero clarity @ 0.40):
//   0: Stone / Architecture / Terrain  (a >= 0.94)  -> ' .,:;-=+/#%H' + '|-/\\'
//   1: Water / Reflections / Ripples   (a ~  0.88)  -> ' ._-~=≈+()@#' + '~-()'
//   2: Foliage / Grass / Trees / Flora (a ~  0.78)  -> " .,'`;/\\vVYK" + '|/\\v'
//   3: Shiny Metal / Armor / Chrome    (a ~  0.68)  -> ' .,:;=+x80O@' + '|-/\\'
//   4: Matte Cloth / Characters / Gods (a ~  0.58)  -> ' .,:;coxe8&@' + '|-/\\'
//   5: Atmosphere / Sky / Clouds / Fog (a ~  0.48)  -> ' .·:,-~+*oO@' + '--~/'

export const REALM_ASCII_RAMP = ' .,:;-=+*#%@'
export const REALM_EDGE_STROKES = '|-/\\'
export const REALM_ASCII_GLYPHS = REALM_ASCII_RAMP + REALM_EDGE_STROKES

export const ASCII_MATERIAL_ROWS = Object.freeze(catalog.families)

export const ASCII_MATERIAL_ALPHA = Object.freeze(
  Object.fromEntries(ASCII_MATERIAL_ROWS.map(r => [r.key, r.alpha]))
)

// Legacy callers can still protect a hand-printed surface with a high alpha tag.
export const CLOTH_ALPHA = 2.5, CLOTH_ALPHA_MIN = 1.6
/** Characters (skin and robes share one mesh) are printed finer than the world around them, like the figure in the castle clip. */
export const CHARACTER_CELL_SCALE = 0.62

/** Tags an opaque material so post.mjs writes alphaMark into tScene.a with zero extra draw calls. */
export function tagClarityMaterial(m, alphaMark = .40) {
  if (!m || m.transparent || m.userData?.asciiClarityMarked) return m
  const before = m.onBeforeCompile, key = typeof m.customProgramCacheKey === 'function' ? m.customProgramCacheKey() : ''
  m.userData = {...(m.userData || {}), asciiClarityMarked: true, asciiClarityAlpha: alphaMark}
  m.onBeforeCompile = function (s, r) {
    before?.call(this, s, r)
    s.fragmentShader = s.fragmentShader.replace('#include <opaque_fragment>', `#include <opaque_fragment>\ngl_FragColor.a=${alphaMark.toFixed(2)};`)
  }
  m.customProgramCacheKey = () => key + '|asciiAlpha' + alphaMark.toFixed(2)
  m.needsUpdate = true
  return m
}

/** Tags Doctor Strange Time-Stone hand rings & spell variable symbols for 75% less ASCII obscurity (a = 0.20). */
export function tagRingClarityMaterial(m) {
  return tagClarityMaterial(m, 0.20)
}

/** Tags an opaque mesh material with one of the 6 material-specific ASCII symbol alphabets ('stone','water','foliage','metal','character','atmosphere'). */
export function tagAsciiMaterial(m, kind = 'stone') {
  const alpha = ASCII_MATERIAL_ALPHA[kind]
  if (!alpha || !m || m.transparent) return m
  if (m.userData?.asciiClarityAlpha === 0.20) return m // never override Time-Stone ring clarity tag
  if (m.userData?.asciiMaterialKind === kind) return m
  const before = m.onBeforeCompile, key = typeof m.customProgramCacheKey === 'function' ? m.customProgramCacheKey() : ''
  m.userData = {...(m.userData || {}), asciiMaterialKind: kind, asciiMaterialAlpha: alpha}
  m.onBeforeCompile = function (s, r) {
    before?.call(this, s, r)
    s.fragmentShader = s.fragmentShader.replace('#include <opaque_fragment>', `#include <opaque_fragment>\ngl_FragColor.a=${alpha.toFixed(2)};`)
  }
  m.customProgramCacheKey = () => key + '|asciiMat_' + kind
  m.needsUpdate = true
  return m
}

/** Pure edge-stroke selector matching the live GLSL press shader (gx*gy > 0 -> '\\', gx*gy < 0 -> '/'). */
export function pickRealmEdgeStroke(gx, gy, rampCount = REALM_ASCII_RAMP.length) {
  const ax = Math.abs(gx), ay = Math.abs(gy)
  if (ax > ay * 1.9) return rampCount
  if (ay > ax * 1.9) return rampCount + 1
  return gx * gy > 0 ? rampCount + 3 : rampCount + 2
}

// Remap geometry, foreground coverage and glow by the exact same displacement
// as the color pass. A radial hyperspace smear has no unique source surface.
export const SCENE_UV = /* glsl */`
vec2 sceneUV(vec2 p){
 vec2 mid=p-.5,asp=vec2(uRes.x/uRes.y,1.);
 if(uSplit.w>.001){
   float s=dot(mid*asp,uSplit.xy)-uSplit.z;
   p+=vec2(-uSplit.y,uSplit.x)/asp*sign(s)*uSplit.w*.05;
 }
 if(uHeat!=0.)p+=(vec2(n2(vec2(uTime*31.,3.)),n2(vec2(7.,uTime*29.)))-.5)*.022*uHeat;
 return clamp(p,vec2(0.),vec2(1.));
}
`

export const REALM_PRESS_FRAGMENT = /* glsl */`
#ifdef SUITE_INPUT
 #define vUv uvScreen
 #define tDepth zBuffer
 #define uRes resolution
 #define uTime clockTime
 const float uRealmAscii=1., uWarp=0.;
 vec4 pressColor(vec2 p){return vec4(sampleColor(p),1.);}
 float pressFamily(vec2 p){return 1.;}
#else
 varying vec2 vUv;
 uniform sampler2D tDone,tGlow,tInk,tScene,tDepth,tKeep;
 uniform float uWarp,uTime,uRealmAscii,uHeat;
 uniform vec4 uSplit;
 uniform vec4 uLens,uStroke;
 uniform vec2 uRes,uInk;
 vec4 pressColor(vec2 p){return textureLod(tDone,p,0.);}
 float pressFamily(vec2 p){return textureLod(tScene,p,0.).a;}
#endif
uniform vec2 uAsciiCell,uDepthLod;
uniform float uBlackThreshold,uContrast,uColorQuantize,uGlyphCount,uAtlasTotal,uMaterialRows,uAtmosFog;
uniform vec3 uShadowTint,uFogColor;
float light(vec3 c){return dot(c,vec3(.3,.6,.1));}
float luma709(vec3 c){return dot(c,vec3(.2126,.7152,.0722));}
float h(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
float n2(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h(i),h(i+vec2(1.,0.)),f.x),mix(h(i+vec2(0.,1.)),h(i+vec2(1.,1.)),f.x),f.y);}
float fbm2(vec2 p){return n2(p)*.55+n2(p*2.05+3.7)*.30+n2(p*4.1+8.3)*.15;}
#ifdef SUITE_INPUT
vec2 sceneUV(vec2 p){return p;}
#else
${SCENE_UV}
#endif
${STRUCTURAL_GLYPH}
int decodeMaterialRow(float a){
 if(a>${CLOTH_ALPHA_MIN.toFixed(2)})return 4;   // printed cloth, only while the arrival rush smears it
 if(a>.93)return 0;   // stone / architecture / terrain
 if(a>.83)return 1;   // water / reflections / ripples
 if(a>.73)return 2;   // foliage / grass / trees
 if(a>.63)return 3;   // shiny metal / armor / chrome
 if(a>.53)return 4;   // cloth / characters / citizens / monsters
 if(a>.44)return 5;   // atmosphere / sky / clouds / mist
 return 3;            // fallback crisp metal/glyph row
}
void main(){
 vec4 own=pressColor(vUv);
 #ifndef SUITE_INPUT
  vec4 kept=texture2D(tKeep,vUv);
  own.a=kept.a;
 #endif
 #ifdef STRUCTURAL_ASCII
 if(uRealmAscii>.5){
  float asciiMix=clamp((own.a-.05)/.95,0.,1.);
  vec2 pixelUV=sceneUV(vUv);
  float ownMark=pressFamily(pixelUV);
  vec4 detail=textureLod(features,pixelUV,0.);
  float depth=detail.r>0.?detail.r:500.;
  vec4 g=textureLod(surfaces,pixelUV,0.);
  int matRow,row,stroke; vec2 coord;
  float bend,lod,density;
  float coverage=structuralInk(pixelUV,g,decodeMaterialRow(ownMark),matRow,row,coord,bend,lod,density,stroke);
  #ifndef SUITE_INPUT
    if(own.a<.05){gl_FragColor=vec4(kept.rgb,1.);return;}
  #endif
  int mask=int(round(detail.g));
  if(uWarp>.001 || (mask&13)!=0 || textureLod(coordinates,pixelUV,0.).z>.5 || ownMark>1.6){
    gl_FragColor=vec4(own.rgb,1.);return;
  }
  #ifdef SUITE_INPUT
    if(debugMode==4 && row>=0){gl_FragColor=vec4(float(row%200)/199.,float(row/200),.34,1.);return;}
    if(debugMode==5){gl_FragColor=vec4(fract(coord),clamp(bend,0.,1.),1.);return;}
    if(debugMode==8){gl_FragColor=vec4(coverage,clamp((lod+8.)/16.,0.,1.),density,1.);return;}
    if(debugMode==10){gl_FragColor=vec4(float(stroke)/255.,coverage,float(matRow)/5.,1.);return;}
  #endif
  float fogAmt=clamp(smoothstep(uDepthLod.x*1.1,uDepthLod.y*3.,depth)*uAtmosFog,0.,.72);
  float mist=fbm2(vUv*vec2(4.2,2.6)+vec2(uTime*.035,-uTime*.012));
  float mistVeil=fogAmt*(.45+.55*smoothstep(.28,.76,mist));
  vec3 luminousFog=mix(uFogColor*1.15,uFogColor*1.45+vec3(.02,.03,.05),mist);
  vec3 sceneColor=mix(own.rgb,luminousFog,mistVeil*.34);
  vec3 boosted=pow(max(sceneColor,0.),vec3(1./max(uContrast,.1)));
  if(matRow==4 && depth>=2.2)boosted=boosted*1.06+vec3(.062,.056,.075);
  float luma=luma709(boosted);
  if(matRow==0 && luma>.5){float soft=.5+(luma-.5)*.32;boosted*=soft/luma;luma=soft;}
  float normLuma=clamp((luma-uBlackThreshold)/max(1.-uBlackThreshold,.001),0.,1.);
  vec3 quantColor=floor(boosted*uColorQuantize+.5)/max(uColorQuantize,1.);
  float sat=mix(1.12,1.42,smoothstep(0.,.38,normLuma));
  float specBoost=(matRow==1||matRow==3)?(.10*pow(normLuma,2.4)):0.;
  vec3 richColor=clamp(mix(vec3(luma),quantColor,sat),0.,1.);
  vec3 pigment=clamp(richColor*(.94+.18*normLuma+specBoost),0.,1.);
  // Local material strokes carry the old engraved press's light and shadow.
  pigment=clamp((pigment*.58+sceneColor*.42)*(1.30+.16*min(bend,1.)),0.,1.);
  // Keep the original press's local pigment, light and penumbra. Eight
  // percent of the actual scene remains visible between the characters.
  vec3 cellBg=own.rgb*.08;
  // The original lamps kept a soft halo between strokes. Keep that light
  // independent of the ink weight, including when a glyph changes octave.
  #ifndef SUITE_INPUT
    vec3 halo=texture2D(tGlow,vUv).rgb;
    cellBg+=.42*halo/(1.+luma709(halo))*(1.-cellBg);
  #endif
  vec3 finalColor=mix(cellBg,max(pigment,cellBg),coverage);
  if(row<0 && luma<uBlackThreshold)finalColor=mix(cellBg,uShadowTint,.5);
  gl_FragColor=vec4(mix(own.rgb,finalColor,asciiMix),1.);
  return;
 }
 #endif
 #ifndef SUITE_INPUT
 if(own.a<.05){gl_FragColor=vec4(kept.rgb,1.);return;}
 ivec2 at=ivec2(gl_FragCoord.xy);
 ivec2 cell=ivec2(uInk),nth=at/cell,in1=at-nth*cell;vec2 id=vec2(nth);   // whole numbers: phones round a divided float down
 vec3 mean=vec3(0.);float hi=0.,lo=1.,dx=0.,dy=0.;
 for(int i=0;i<8;i++){vec3 s=textureLod(tDone,(id+vec2(.25+.5*float(i%2),(float(i/2)+.5)*.25))*uInk/uRes,0.).rgb;float v=light(s);dx+=i%2==0?v:-v;dy+=i<2?v*2.:i>5?-v*2.:0.;hi=max(hi,v);lo=min(lo,v);mean+=s*.125;}
 float base=light(mean),edge=hi-lo,key=h(id),v=clamp(((base*.76+hi*.24)*1.15-.02)/.9,0.,1.);
 float pick=floor(clamp(sqrt(v)*1.02+(key-.5)*.16,.035,.999)*95.);
 if(edge>.17&&edge>base*.6)pick=abs(dx)>abs(dy)*1.85?uStroke.x:abs(dy)>abs(dx)*1.85?uStroke.y:dx*dy>0.?uStroke.w:uStroke.z;
 float ink=texelFetch(tInk,ivec2(in1.x,(int(pick)+1)*cell.y-1-in1.y),0).r;
 vec3 c=max(vec3(0.),mean+(own.rgb-mean)*1.2);float L=clamp(light(c)*1.06,.0001,1.),lit=min(1.,L*1.25);
 float gain=(1.-exp(-2.3*pow(L,1.3)))/.9/max(L,.004)*1.02;
 float a=gain*(1.-(.86-.56*lit)*(1.-ink))*min(1.25,1.+max(0.,edge-.13)*.8);
 if(in1.y==0||in1.x==cell.x-1)a*=.5+.34*lit+.16*lit*lit;
 gl_FragColor=vec4(vec3(.024,.02,.043)+(c*.86+light(c)*vec3(.18,.15,.21))*a,1.);
 #endif
}`
