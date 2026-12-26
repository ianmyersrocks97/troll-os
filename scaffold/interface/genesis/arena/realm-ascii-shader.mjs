// Pure, zero-dependency Realm ASCII shader source & glyph constants shared by
// scaffold/interface/genesis/arena/post.mjs (live WebGL2 pass) and client/src/world/realms/ascii-shader.js.
// Single source of truth so unit tests verify the exact live GLSL fragment compiled by post.mjs.

export const REALM_ASCII_RAMP = ' .,:;-=+*#%@'
export const REALM_EDGE_STROKES = '|-/\\'
export const REALM_ASCII_GLYPHS = REALM_ASCII_RAMP + REALM_EDGE_STROKES

/** Tags an opaque cloth or hero-silhouette material so post.mjs writes alphaMark into tScene.a for depth-exact 50% ASCII clarity pull-out with zero extra draw calls. */
export function tagClarityMaterial(m, alphaMark = .40) {
  if (!m || m.transparent || m.userData?.asciiClarityMarked) return m
  const before = m.onBeforeCompile, key = typeof m.customProgramCacheKey === 'function' ? m.customProgramCacheKey() : ''
  m.userData = {...(m.userData || {}), asciiClarityMarked: true, asciiClarityAlpha: alphaMark}
  m.onBeforeCompile = function (s, r) {
    before?.call(this, s, r)
    s.fragmentShader = s.fragmentShader.replace('#include <opaque_fragment>', `#include <opaque_fragment>\ngl_FragColor.a=${alphaMark.toFixed(2)};`)
  }
  m.customProgramCacheKey = () => key + '|asciiClarity' + alphaMark
  m.needsUpdate = true
  return m
}

/** Tags Doctor Strange Time-Stone hand rings & spell variable symbols for 75% less ASCII obscurity (a = 0.20). */
export function tagRingClarityMaterial(m) {
  return tagClarityMaterial(m, 0.20)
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
uniform sampler2D tDone,tInk,tRealmAtlas;
uniform vec2 uRes,uInk,uAsciiCell;
uniform vec4 uStroke;
uniform float uRealmAscii,uBlackThreshold,uContrast,uColorQuantize,uGlyphCount,uAtlasTotal;
uniform vec3 uShadowTint;
float light(vec3 c){return dot(c,vec3(.3,.6,.1));}
float luma709(vec3 c){return dot(c,vec3(.2126,.7152,.0722));}
float h(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
void main(){
 ivec2 at=min(ivec2(vUv*uRes),ivec2(uRes)-1);
 vec4 own=texelFetch(tDone,at,0);
 if(own.a<.05){gl_FragColor=vec4(own.rgb,1.);return;}
 if(uRealmAscii>.5){
  float asciiMix=clamp((own.a-.05)/.95,0.,1.);
  // Screen-space locked high-contrast Realm ASCII pass
  ivec2 aCell=max(ivec2(4,6),ivec2(uAsciiCell+.5));
  ivec2 aNth=at/aCell;
  ivec2 aIn=at-aNth*aCell;
  vec2 cellF=vec2(aCell);
  vec2 basePx=vec2(aNth*aCell);
  // 2x2 sub-cell sampling for anti-aliased luminance + directional Sobel edge detection
  vec3 s00=textureLod(tDone,(basePx+cellF*vec2(.25,.25))/uRes,0.).rgb;
  vec3 s10=textureLod(tDone,(basePx+cellF*vec2(.75,.25))/uRes,0.).rgb;
  vec3 s01=textureLod(tDone,(basePx+cellF*vec2(.25,.75))/uRes,0.).rgb;
  vec3 s11=textureLod(tDone,(basePx+cellF*vec2(.75,.75))/uRes,0.).rgb;
  vec3 avgC=(s00+s10+s01+s11)*.25;
  vec3 peakC=max(max(s00,s10),max(s01,s11));
  vec3 sceneColor=mix(avgC,peakC,.30);
  vec3 boosted=pow(max(sceneColor,0.),vec3(1./max(uContrast,.1)));
  float luma=luma709(boosted);
  // Drop near-black shadows cleanly into negative space
  if(luma<uBlackThreshold){gl_FragColor=vec4(mix(own.rgb,uShadowTint,asciiMix),1.);return;}
  float normLuma=clamp((luma-uBlackThreshold)/max(1.-uBlackThreshold,.001),0.,1.);
  // Subtle ordered dither keeps smooth falloff gradients crisp across braziers and columns
  float dither=(h(vec2(aNth))-.5)*.05;
  float glyphIdx=clamp(floor(clamp(pow(normLuma,.86)+dither,0.,.999)*uGlyphCount),1.,uGlyphCount-1.);
  // Directional edge strokes for sharp architectural silhouettes (gx*gy > 0 -> '\\', gx*gy < 0 -> '/')
  float l00=luma709(pow(max(s00,0.),vec3(1./max(uContrast,.1))));
  float l10=luma709(pow(max(s10,0.),vec3(1./max(uContrast,.1))));
  float l01=luma709(pow(max(s01,0.),vec3(1./max(uContrast,.1))));
  float l11=luma709(pow(max(s11,0.),vec3(1./max(uContrast,.1))));
  float gx=(l10+l11)-(l00+l01);
  float gy=(l01+l11)-(l00+l10);
  float edge=length(vec2(gx,gy));
  if(edge>.28&&edge>luma*.88&&normLuma>.16){
   float ax=abs(gx),ay=abs(gy);
   glyphIdx=ax>ay*1.9?uGlyphCount:ay>ax*1.9?uGlyphCount+1.:gx*gy>0.?uGlyphCount+3.:uGlyphCount+2.;
  }
  ivec2 atlasSize=textureSize(tRealmAtlas,0);
  int gIdx=int(clamp(glyphIdx,0.,uAtlasTotal-1.));
  int gw=max(1,atlasSize.x/int(uAtlasTotal+.5));
  int gh=max(1,atlasSize.y);
  int tx=gIdx*gw+clamp((aIn.x*gw)/aCell.x,0,gw-1);
  int ty=clamp(((aCell.y-1-aIn.y)*gh)/aCell.y,0,gh-1);
  float glyphMask=texelFetch(tRealmAtlas,ivec2(tx,ty),0).r;
  // Quantized terminal pigment with deep-shadow desaturation + highlight pop
  vec3 quantColor=floor(boosted*uColorQuantize+.5)/max(uColorQuantize,1.);
  float sat=mix(.72,1.12,smoothstep(0.,.35,normLuma));
  vec3 pigment=clamp(mix(vec3(luma),quantColor,sat)*(0.98+0.28*normLuma),0.,1.);
  // Subtle cell-glow bleed around bright light pools
  vec3 cellBg=mix(uShadowTint,pigment*.22,smoothstep(.42,1.,normLuma));
  vec3 finalColor=mix(cellBg,pigment,glyphMask);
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
