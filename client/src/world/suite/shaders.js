import {REALM_PRESS_FRAGMENT} from '../../../../scaffold/interface/genesis/arena/realm-ascii-shader.mjs'
import {SURFACE_NORMAL} from '../../../../scaffold/interface/genesis/arena/ascii/glyph.mjs'
import kit from './kit-bundled.glsl?raw'

export const screenVertex = /* glsl */`
out vec2 uvScreen;
void main() {
  uvScreen = position.xy * .5 + .5;
  gl_Position = vec4(position.xy, 0., 1.);
}`

const common = kit + /* glsl */`
precision highp usampler2D;
in vec2 uvScreen;
out vec4 result;
uniform sampler2D source;
uniform vec2 resolution;
uniform float clockTime;
uniform bool encodeColor;
uniform int debugMode;
float luma(vec3 c) { return dot(c,vec3(.2126,.7152,.0722)); }
vec3 sampleColor(vec2 uv) {
  vec3 c = max(texture(source,uv).rgb,vec3(0.));
  if (encodeColor) c = mix(c*12.92,1.055*pow(c,vec3(1./2.4))-.055,step(.0031308,c));
  return c;
}
`
const geometry = /* glsl */`
uniform sampler2D surfaces,zBuffer;
uniform float nearPlane, farPlane;
uniform bool ortho;
uniform vec4 rayScale;
uniform vec3 viewUp;
vec3 eyeRay(vec2 q) { return vec3((q * 2. - 1. + rayScale.zw)*rayScale.xy, -1.); }
float distanceAt(vec2 q) {
  float z = texture(zBuffer,q).r;
  return z>0. ? z : farPlane;
}
${SURFACE_NORMAL}
`

// Linear depth and a signed view-space normal form the four channels of the Sobel kernel.
export const paper = common + geometry + /* glsl */`
uniform float bands, fiber, depthRange, paperShadow;
uniform bool skyStrips;
uniform sampler2D coordinates;
uniform vec3 palette[5]; // ink through cream, in display space
float bandAt(float d) {
  return min(bands-1.,floor(max(0.,d-nearPlane) / depthRange * (bands-1.)));
}
// A sharp perspective gradient on a level floor is not a silhouette. Predict the
// adjacent point on its tangent plane before applying the depth Sobel filter.
float expectedAt(vec2 q, float reference, vec4 plane) {
  vec3 ray = eyeRay(q);
  float divisor = dot(plane.xyz,ray);
  if(ortho || abs(divisor)<1e-5 || plane.w*divisor<=0.) return reference;
  return clamp(plane.w/divisor, .5*reference, 2.*reference);
}
vec4 featureAt(vec2 q, float reference, vec4 plane) {
  float d = distanceAt(q);
  vec3 n = normalOf(texture(surfaces,q));
  float expected = expectedAt(q,reference,plane);
  float delta = clamp((d-expected) / max(.08,expected*.06),-1.,1.);
  return vec4(n, delta + bandAt(d) - bandAt(reference));
}
float nearer(vec2 q, float d, vec4 plane) {
  float other = distanceAt(q), expected = expectedAt(q,d,plane);
  float silhouette = smoothstep(.018,.07,(expected-other)/max(expected,.1));
  return max(step(.5,bandAt(d)-bandAt(other)), silhouette);
}
void main() {
  if((int(round(texture(zBuffer,uvScreen).g))&12)!=0 ||
     texture(coordinates,uvScreen).z>.5) {
    result=vec4(sampleColor(uvScreen),1.); return;
  }
  vec2 px = uvScreen * resolution;
  float grain = suiteHash(floor(px))-.5;
  float strand = suiteHash(floor(px*vec2(.32,1.24))) - .5;
  float warp = suiteNoise(px*.082) * 3.15 + grain*.55;
  float cut = suiteNoise(px.yx*.118 + vec2(2.59,8.1)) * 2.9 + strand*.82;
  vec2 q = uvScreen + vec2(warp,cut)*fiber*.54/resolution;
  float d = distanceAt(q);
  float layer = bandAt(d) / (bands-1.);
  vec3 normal = normalOf(texture(surfaces,q));
  vec4 plane = vec4(normal,d * dot(eyeRay(q),normal));
  if (d >= farPlane*.997) plane.w = 0.;
  float width = clamp(fiber + strand * 1.4 + grain*.65,2.,5.);
  vec2 r = vec2(width) / resolution;
  vec4 tl = featureAt(q + vec2(-r.x,r.y),d,plane), tc = featureAt(q + vec2(0,r.y),d,plane), tr = featureAt(q + r,d,plane);
  vec4 ml = featureAt(q - vec2(r.x,0),d,plane), mr = featureAt(q + vec2(r.x,0),d,plane);
  vec4 bl = featureAt(q - r,d,plane), bc = featureAt(q - vec2(0,r.y),d,plane), br = featureAt(q + vec2(r.x,-r.y),d,plane);
  vec4 dx = (tr + 2.*mr + br - tl - 2.*ml - bl) * .25;
  vec4 dy = (tl + 2.*tc + tr - bl - 2.*bc - br) * .25;
  float relief = length(vec2(dx.w,dy.w));
  float crease = max(length(dx.xyz),length(dy.xyz));
  float outside = -min(min(min(tl.w,tc.w),min(tr.w,ml.w)), min(min(mr.w,bl.w),min(bc.w,br.w)));
  float edge = smoothstep(.42,.84,relief)*smoothstep(.11,.65,outside);
  edge = max(edge,smoothstep(.46,1.24,crease)*.8*step(.02,dx.x+dy.y));
  // Pull a small shadow toward the upper left to cast it down and to the right.
  vec2 light = vec2(-.83,1.04)*r;
  float shadow = paperShadow * (nearer(q+light*1.35,d,plane)*.42 + nearer(q+light*2.1,d,plane)*.22 +
    nearer(q+light*2.8,d,plane)*.09);
  vec3 c = sampleColor(q);
  float value = dot(c,vec3(.26,.58,.16));
  float sky = step(farPlane*.997,d);
  float k = clamp(.82*value + .25*layer + (c.r-c.b)*.055,0.,1.);
  k = mix(k,.49+.39*value,sky);
  if(skyStrips && sky>.5 && !ortho) {
    float h = dot(viewUp,normalize(eyeRay(q)));
    // The angle anchors the layers to the horizon. Each has its own tear field.
    float u = px.x*.008;
    vec3 gaps = vec3(h)-vec3(.12,.345,.595)
      - .10 * vec3(suiteNoise(vec2(u,2.)), suiteNoise(vec2(u*.6,8.)), suiteNoise(vec2(u*.82,21.)));
    float strips = dot(step(vec3(0),gaps),vec3(1.));
    float seam = min(min(abs(gaps.x),abs(gaps.y)),abs(gaps.z));
    float heightPx = max(1e-5,2.*rayScale.y/resolution.y);
    edge = max(edge,.75*(1.-smoothstep(.2*width,width,seam/heightPx)));
    float beneath = min(min(abs(gaps.x + heightPx*width*1.5),abs(gaps.y + heightPx*width*1.5)),
                         abs(gaps.z + heightPx*width*1.5));
    shadow = max(shadow,paperShadow*.31*(1.-smoothstep(0.,width*1.35,beneath/heightPx)));
    k = clamp(.54 + .41 * value - .085*strips,.24,.99);
  }
  int index = int(clamp(floor(k*4.96),0.,4.));
  vec3 matte = palette[index];
  matte *= .94 + .065*fract(k*4.96) + .021*strand + .047*grain;
  matte *= 1.-shadow;
  vec3 rim = vec3(1.,.964,.851) * (1.+grain*.105+strand*.054);
  vec3 color = mix(matte,rim,clamp(edge,0.,1.));
  if(debugMode==1) color = vec3(layer);
  if(debugMode==2) color = .5+.5*normalOf(texture(surfaces,q));
  if(debugMode==3) color = vec3(edge,shadow,0.);
  result = vec4(color,1.);
}`

// Sparse spiral gather. Reject non-emitting windows and unrelated bright
// areas like snow or sky. The low resolution target interpolates the halo.
export const windowGlow = common + /* glsl */`
uniform sampler2D surfaces;
void main(){
  vec3 glow=vec3(0.);
  vec2 d=vec2(1.,0.);
  for(int i=0;i<48;i++){
    float t=(float(i)+.5)/48.;
    vec2 p=uvScreen+d*(t*clamp(resolution.y*.05,18.,54.))/resolution;
    d=mat2(-.73737,.67549,-.67549,-.73737)*d;
    if(abs(textureLod(surfaces,p,0.).a-16.)>.25) continue;
    vec3 c=textureLod(source,p,0.).rgb;
    glow+=clamp(c,0.,1.)*smoothstep(.3,1.,c.r-c.b)*(1.-t);
  }
  result=vec4(glow/24.,1.);
}
`
// Same press as World Tree, Box World and Arcane Arena. The input adapter
// handles callers without packed scene alpha, bloom or a separate titan layer.
export const ascii = common + geometry +
  '\n#define SUITE_INPUT 1\n' +
  REALM_PRESS_FRAGMENT.replaceAll('gl_FragColor','result')

// Resolve three candidates independently. The original color is retained for
// authored art, viewmodels and explicit opt-outs. The bit field is independent
// of the 0..199 material ID, so bank 2 cannot alias another material's style.
export const hybrid = common + /* glsl */`
uniform sampler2D asciiLayer,paperLayer,pixelLayer,profiles,keepColor;
uniform sampler2D surfaces,features,coordinates;
uniform bool hasMarks;
uniform vec4 crop;
void main() {
  vec2 q=uvScreen*crop.xy+crop.zw;
  vec4 info=texture(features,q);
  uint flags=uint(round(info.a));
  int mask=int(round(info.g));
  int layer=0;
  int row=int(round(texture(surfaces,q).a));
  int family=-1;
  if(row>=0 && row<300) {
    vec4 rules=texelFetch(profiles,ivec2(1,row),0);
    layer=int(rules.y); family=int(rules.z);
  }
  if(layer==0) {
    bool masonry=(row>=7 && row<=10) || row==17 || row==19 || row==48 || row==56;
    bool landscape=row==59 || family==1 || family==2 || (flags&3u)!=0u;
    layer=landscape ? 3 : masonry || info.r<=0. ? 2 : 1;
  }
  if((flags&32u)!=0u) layer=1;
  if((mask&2)!=0) layer=2;
  if((flags&128u)!=0u) layer=3;
  if((mask&12)!=0 || ((mask&1)!=0 && layer==1) ||
     texture(coordinates,q).z>.5 ||
     (hasMarks && texture(keepColor,q).a<.05)) layer=4;
  vec3 c=layer==1 ? textureLod(asciiLayer,q,0.).rgb
        :layer==2 ? textureLod(paperLayer,q,0.).rgb
        :layer==3 ? textureLod(pixelLayer,uvScreen,0.).rgb : sampleColor(q);
  if(debugMode==9) c=layer==1?vec3(.15,.82,.77):layer==2?vec3(1.,.76,.49):
                     layer==3?vec3(.48,.35,1.):vec3(.18);
  result=vec4(c,1.);
}`

export const impact = common + /* glsl */`
uniform vec2 focus;
uniform float threshold;
uniform int impactFrame;
uniform bool crimson;
void main() {
  vec3 color = sampleColor(uvScreen);
  vec2 delta = (uvScreen-focus)*resolution/resolution.y;
  float a = atan(delta.y,delta.x+1e-6)*32.;
  float r = length(delta);
  float seed = suiteHash(vec2(floor(a),3.));
  float width = .018+.115*seed;
  float line = step(abs(fract(a)-.5),width)*step(.054+seed*.30,r);
  float tone = step(threshold,luma(color));
  float black = abs(tone-line);
  if(impactFrame==2) black = 1.-black;
  vec3 accent = crimson ? vec3(1.,.012,.127) : vec3(.012,.929,1.);
  float saturation = crimson ? color.r-max(color.g,color.b) : min(color.g,color.b)-color.r;
  float reveal = step(.255,saturation)*step(.47,max(color.r,max(color.g,color.b)));
  float wave = .048+float(impactFrame)*.022;
  float flash = step(abs(r-wave*(.78+.4*seed)),.006+width*.033) + step(r,.028+.018*seed);
  result = vec4(mix(vec3(black),accent,max(reveal,clamp(flash,0.,1.))),1.);
}`
