// Pure, zero-dependency Multi-Material & Depth-LOD ASCII shader source shared by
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

export const ASCII_MATERIAL_ROWS = Object.freeze([
  {id: 0, key: 'stone',      alpha: 0.98, ramp: ' .,:;-=+/#%H', edges: '|-/\\'},
  {id: 1, key: 'water',      alpha: 0.88, ramp: ' ._-~==+()@#', edges: '~-()'},
  {id: 2, key: 'foliage',    alpha: 0.78, ramp: " .,'`;/\\vVYK", edges: '|/\\v'},
  {id: 3, key: 'metal',      alpha: 0.68, ramp: ' .,:;=+x80O@', edges: '|-/\\'},
  {id: 4, key: 'character',  alpha: 0.58, ramp: ' .,:;coxe8&@', edges: '|-/\\'},
  {id: 5, key: 'atmosphere', alpha: 0.48, ramp: ' .::,-~+*oO@', edges: '--~/'},
])

export const ASCII_MATERIAL_ALPHA = Object.freeze(
  Object.fromEntries(ASCII_MATERIAL_ROWS.map(r => [r.key, r.alpha]))
)

// Printed cloth (client/src/world/sandbox/cloth.js) carries its own characters: tScene is half float, so its mark lies above every other one.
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

export const REALM_PRESS_FRAGMENT = /* glsl */`
varying vec2 vUv;
uniform sampler2D tDone,tGlow,tInk,tRealmAtlas,tScene,tDepth;uniform float uWarp;
uniform vec4 uLens;
uniform vec2 uRes,uInk,uAsciiCell,uDepthLod;
uniform vec4 uStroke;
uniform float uRealmAscii,uBlackThreshold,uContrast,uColorQuantize,uGlyphCount,uAtlasTotal,uMaterialRows,uTime,uAtmosFog;
uniform vec3 uShadowTint,uFogColor;
float light(vec3 c){return dot(c,vec3(.3,.6,.1));}
float luma709(vec3 c){return dot(c,vec3(.2126,.7152,.0722));}
float h(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
float n2(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h(i),h(i+vec2(1.,0.)),f.x),mix(h(i+vec2(0.,1.)),h(i+vec2(1.,1.)),f.x),f.y);}
float fbm2(vec2 p){return n2(p)*.55+n2(p*2.05+3.7)*.30+n2(p*4.1+8.3)*.15;}
float linearDepthAt(vec2 uv){
 float raw=textureLod(tDepth,uv,0.).r;
 float inv=uLens.x-uLens.y*raw;
 return inv>0.0004?min(500.,1./inv):500.;
}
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
 vec4 own=texture2D(tDone,vUv);if(own.a<.05){gl_FragColor=vec4(own.rgb,1.);return;}
 ivec2 at=ivec2(gl_FragCoord.xy);
 if(uRealmAscii>.5){
  float asciiMix=clamp((own.a-.05)/.95,0.,1.);
  float ownMark=texelFetch(tScene,at,0).a;
  if(uWarp<.004&&ownMark>${CLOTH_ALPHA_MIN.toFixed(2)}){gl_FragColor=vec4(max(vec3(0.),mix(vec3(luma709(own.rgb)),own.rgb,1.18)),1.);return;}
  // Depth-driven Multi-LOD cell size:
  // - Strictly ultra-tight high detail (0.72x ~ 4x6px) ONLY on first-person hands & looking down at feet (< 2.2m)
  // - Rest of the world keeps the bold near/mid/far depth hierarchy: Near 1.25x -> Mid 1.0x -> Far 0.68x!
  float pixDepth=linearDepthAt(vUv);
  float lodScale=pixDepth<2.2?0.72:(pixDepth<uDepthLod.x?1.25:(pixDepth<uDepthLod.y?1.0:0.68));
  bool figure=ownMark>.53&&ownMark<=.63;
  if(figure&&pixDepth>=2.2)lodScale=max(.55,lodScale*${CHARACTER_CELL_SCALE.toFixed(2)});
  ivec2 aCell=max(ivec2(3,5),ivec2(floor(uAsciiCell*lodScale+.5)));
  ivec2 aNth=at/aCell,aIn=at-aNth*aCell;
  vec2 cellOrigin=vec2(aNth*aCell)/uRes;
  vec2 cellStep=vec2(aCell)/uRes;
  vec2 cellCenter=clamp(cellOrigin+cellStep*.5,vec2(.001),vec2(.999));
  vec3 s00=textureLod(tDone,clamp(cellOrigin+cellStep*vec2(.22,.22),vec2(.001),vec2(.999)),0.).rgb;
  vec3 s10=textureLod(tDone,clamp(cellOrigin+cellStep*vec2(.78,.22),vec2(.001),vec2(.999)),0.).rgb;
  vec3 s01=textureLod(tDone,clamp(cellOrigin+cellStep*vec2(.22,.78),vec2(.001),vec2(.999)),0.).rgb;
  vec3 s11=textureLod(tDone,clamp(cellOrigin+cellStep*vec2(.78,.78),vec2(.001),vec2(.999)),0.).rgb;
  vec3 avgC=(s00+s10+s01+s11)*.25;
  vec3 peakC=max(max(s00,s10),max(s01,s11));
  vec3 sceneColor=mix(avgC,peakC,.32);
  // Decode material symbol family from hardware-depth-exact tScene.a
  float matAlpha=textureLod(tScene,cellCenter,0.).a;
  int matRow=decodeMaterialRow(matAlpha);
  // Subtle animated mist & atmospheric distance fog preserving each biome's unique color palette
  float cellDepth=linearDepthAt(cellCenter);
  float fogAmt=clamp(smoothstep(uDepthLod.x*1.1,uDepthLod.y*3.0,cellDepth)*uAtmosFog,0.,.72);
  float mist=fbm2(cellCenter*vec2(4.2,2.6)+vec2(uTime*.035,-uTime*.012));
  float mistVeil=fogAmt*(.45+.55*smoothstep(.28,.76,mist));
  if(cellDepth>320.){matRow=5;} // distant sky uses atmosphere alphabet
  vec3 luminousFog=mix(uFogColor*1.15,uFogColor*1.45+vec3(.02,.03,.05),mist);
  sceneColor=mix(sceneColor,luminousFog,mistVeil*.34);
  vec3 boosted=pow(max(sceneColor,0.),vec3(1./max(uContrast,.1)));
  // Dark robes keep their form: a faint print instead of a hole in the picture.
  if(figure&&matRow==4&&pixDepth>=2.2)boosted=boosted*1.06+vec3(.062,.056,.075);
  float luma=luma709(boosted);
  // Stone right under a lamp keeps its joints and its colour instead of burning white.
  if(matRow==0&&luma>.5){float soft=.5+(luma-.5)*.32;boosted*=soft/luma;luma=soft;}
  // Subtle eerie mist dots floating in far atmospheric fog shadows (Unlit Night style!)
  if(luma<uBlackThreshold){
   float mistSpark=step(.92,h(vec2(aNth)+floor(uTime*1.5)*.07))*mistVeil*.55;
   if(mistSpark>.05&&aIn.x==aCell.x/2&&aIn.y==aCell.y/2){
    gl_FragColor=vec4(mix(own.rgb,mix(uShadowTint,uFogColor*1.5,mistSpark),asciiMix),1.);return;
   }
   gl_FragColor=vec4(mix(own.rgb,uShadowTint,asciiMix),1.);return;
  }
  float normLuma=clamp((luma-uBlackThreshold)/max(1.-uBlackThreshold,.001),0.,1.);
  // Material-specific animated character jitter: water shimmers horizontally, foliage sways organically, stone stays rock-solid
  float animPhase=matRow==1?floor(uTime*5.0+float(aNth.y)*.7+sin(float(aNth.x)*.25)*1.4):matRow==2?floor(uTime*2.4+float(aNth.x)*.3):0.;
  float dither=(h(vec2(aNth)+animPhase*.13)-.5)*(matRow==1?.16:matRow==2?.11:.05);
  float glyphIdx=clamp(floor(clamp(pow(normLuma,.85)+dither,0.,.999)*uGlyphCount),1.,uGlyphCount-1.);
  // Directional edge strokes for sharp architectural, armor & silhouette contours
  float l00=luma709(pow(max(s00,0.),vec3(1./max(uContrast,.1))));
  float l10=luma709(pow(max(s10,0.),vec3(1./max(uContrast,.1))));
  float l01=luma709(pow(max(s01,0.),vec3(1./max(uContrast,.1))));
  float l11=luma709(pow(max(s11,0.),vec3(1./max(uContrast,.1))));
  float gx=(l10+l11)-(l00+l01);
  float gy=(l01+l11)-(l00+l10);
  float edge=length(vec2(gx,gy));
  float edgeThresh=matRow==1?.22:matRow==3?.23:.27;
  if(edge>edgeThresh&&edge>luma*.82&&normLuma>.14){
   float ax=abs(gx),ay=abs(gy);
   glyphIdx=ax>ay*1.9?uGlyphCount:ay>ax*1.9?uGlyphCount+1.:gx*gy>0.?uGlyphCount+3.:uGlyphCount+2.;
  }
  ivec2 atlasSize=textureSize(tRealmAtlas,0);
  int gIdx=int(clamp(glyphIdx,0.,uAtlasTotal-1.));
  int rowCount=max(1,int(uMaterialRows+.5));
  int safeRow=clamp(matRow,0,rowCount-1);
  int gw=max(1,atlasSize.x/int(uAtlasTotal+.5));
  int gh=max(1,atlasSize.y/rowCount);
  int tx=gIdx*gw+clamp((aIn.x*gw)/aCell.x,0,gw-1);
  int ty=safeRow*gh+clamp(((aCell.y-1-aIn.y)*gh)/aCell.y,0,gh-1);
  float glyphMask=texelFetch(tRealmAtlas,ivec2(tx,ty),0).r;
  // Rich natural color preservation + vibrant terminal pigment (keeps regular world/character hues saturated instead of washing to white!)
  vec3 quantColor=floor(boosted*uColorQuantize+.5)/max(uColorQuantize,1.);
  float sat=mix(1.12,1.42,smoothstep(0.,.38,normLuma));
  float specBoost=(matRow==1||matRow==3)?(.10*pow(normLuma,2.4)):0.;
  vec3 richColor=clamp(mix(vec3(luma),quantColor,sat),0.,1.);
  vec3 pigment=clamp(richColor*(0.94+0.18*normLuma+specBoost),0.,1.);
  // Subtle cell-glow bleed around bright reflections, torches & armor highlights
  vec3 cellBg=mix(uShadowTint,pigment*.26,smoothstep(.35,1.,normLuma));
  // Light itself is soft: what shines out of lamps, windows, fire and screens lies smooth behind the characters.
  vec3 shine=texture2D(tGlow,vUv).rgb;shine=shine/(1.+luma709(shine));
  cellBg+=shine*.42*(1.-cellBg);
  vec3 finalColor=mix(cellBg,max(pigment,cellBg),glyphMask);
  gl_FragColor=vec4(mix(own.rgb,finalColor,asciiMix),1.);
  return;
 }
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
 gl_FragColor=vec4(vec3(.024,.02,.043)+(c*.86+light(c)*vec3(.18,.15,.21))*a,1.);}`
