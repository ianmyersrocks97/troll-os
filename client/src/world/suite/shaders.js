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

// AAA Realistic filter: Horizon SSAO, screen-space contact shadows, GGX microfacet specular,
// screen-space & sky Fresnel reflections, physical Rayleigh/Mie atmosphere + god rays,
// and per-pixel camera-reprojection velocity motion blur.
export const realistic = common + geometry + /* glsl */`
uniform sampler2D coordinates;
uniform vec3 sunDirection, sunViewDir, cameraWorldPos;
uniform mat4 invViewProj, prevViewProj;
uniform float aaaShadows, aaaReflections, aaaAtmosphere, motionBlur, aaaNight;
uniform bool hasPrevMatrix;

vec3 toLinear(vec3 srgb) { return pow(max(srgb, vec3(0.)), vec3(2.2)); }
vec3 toSrgb(vec3 lin) {
  lin = max(lin, vec3(0.));
  return mix(lin * 12.92, 1.055 * pow(lin, vec3(1. / 2.4)) - .055, step(vec3(.0031308), lin));
}
vec3 acesTone(vec3 x) {
  x *= 1.08;
  return clamp((x * (2.51 * x + .03)) / (x * (2.43 * x + .59) + .14), 0., 1.);
}
vec3 viewPosAt(vec2 uv, float d) { return eyeRay(uv) * d; }
vec2 projectViewPos(vec3 vp) {
  float denom = max(-vp.z, 1e-4);
  vec2 ndc = (vp.xy / denom) / rayScale.xy - rayScale.zw;
  return ndc * .5 + .5;
}
vec3 analyticSky(vec3 dir, vec3 sunDir, float night) {
  float y = clamp(dir.y * .5 + .5, 0., 1.);
  vec3 dayHoriz = vec3(.62, .78, .96), dayZen = vec3(.10, .28, .66);
  vec3 nHoriz = vec3(.14, .18, .34), nZen = vec3(.03, .05, .14);
  vec3 sky = mix(mix(dayHoriz, nHoriz, night), mix(dayZen, nZen, night), smoothstep(.45, .95, y));
  float sd = max(dot(dir, sunDir), 0.);
  vec3 sunCol = mix(vec3(1.35, 1.05, .72), vec3(.58, .76, 1.15), night);
  sky += sunCol * (pow(sd, 12.) * .22 + pow(sd, 96.) * .85);
  return sky;
}
vec2 velocityAt(vec2 uv, float d) {
  if (!hasPrevMatrix || motionBlur <= .002 || d >= farPlane * .995) return vec2(0.);
  float ndcZ = ortho
    ? (2. * d - farPlane - nearPlane) / max(farPlane - nearPlane, 1e-4)
    : ((farPlane + nearPlane) * d - 2. * farPlane * nearPlane) / max((farPlane - nearPlane) * d, 1e-4);
  vec4 worldH = invViewProj * vec4(uv * 2. - 1., ndcZ, 1.);
  if (abs(worldH.w) < 1e-5) return vec2(0.);
  vec4 prevClip = prevViewProj * (worldH / worldH.w);
  if (prevClip.w <= 1e-4) return vec2(0.);
  vec2 prevUv = prevClip.xy / prevClip.w * .5 + .5;
  vec2 vel = (uv - prevUv) * motionBlur * .72;
  float mag = length(vel);
  return mag > .034 ? vel * (.034 / mag) : vel;
}

void main() {
  vec2 uv = uvScreen;
  vec4 info = texture(zBuffer, uv);
  float d = distanceAt(uv);
  int mask = int(round(info.g));
  uint flags = uint(round(info.a));
  bool isSky = d >= farPlane * .994;
  bool isViewmodel = (mask & 8) != 0 && d < 2.2;
  bool isOverlay = texture(coordinates, uv).z > .5;
  bool isWater = (flags & 1u) != 0u;

  vec3 baseSrgb = sampleColor(uv);
  vec3 baseLin = toLinear(baseSrgb);
  float noise = suiteHash(floor(uv * resolution) + fract(clockTime * 7.3) * 19.);

  // 1) Per-pixel camera-reprojection directional velocity motion blur (depth-aware)
  vec2 vel = (isViewmodel || isOverlay) ? vec2(0.) : velocityAt(uv, d);
  if (dot(vel, vel) > 1e-7) {
    vec3 acc = baseLin;
    float wSum = 1.;
    for (int i = 1; i <= 5; i++) {
      float t = (float(i) + noise - .5) / 5.5 - .5;
      vec2 sUv = clamp(uv + vel * t * 1.4, vec2(.001), vec2(.999));
      float sd = distanceAt(sUv);
      int sm = int(round(texture(zBuffer, sUv).g));
      bool sVm = (sm & 8) != 0 && sd < 2.2;
      float w = sVm ? 0. : smoothstep(max(2.5, d * .35), 0., abs(sd - d));
      acc += toLinear(sampleColor(sUv)) * w;
      wSum += w;
    }
    baseLin = acc / max(wSum, 1e-4);
  }

  vec3 ray = eyeRay(uv);
  vec3 viewDir = normalize(-ray);
  vec3 sunV = normalize(sunViewDir);
  vec3 col = baseLin;

  if (!isSky && !isOverlay) {
    vec3 n = normalOf(texture(surfaces, uv));
    vec3 vp = ray * d;
    float nDotV = clamp(dot(n, viewDir), .02, 1.);
    float nDotL = max(dot(n, sunV), 0.);
    float upness = clamp(dot(n, normalize(viewUp)), -1., 1.);

    // 2) Horizon-style SSAO + Directional Screen-Space Contact Shadows (rich, deep grounded shading)
    float ao = 1.;
    float contactShadow = 1.;
    if (aaaShadows > .005) {
      float radPx = clamp((isViewmodel ? 12. : 28.) / max(d * .20, .6), 4., 34.);
      float occ = 0.;
      float ang0 = noise * 6.2831853;
      for (int i = 0; i < 8; i++) {
        float fi = float(i);
        float a = ang0 + fi * 2.3999632;
        float r = (fi + .65) / 8. * radPx;
        vec2 sUv = clamp(uv + vec2(cos(a), sin(a)) * r / resolution, vec2(.001), vec2(.999));
        float sd = distanceAt(sUv);
        if (sd >= farPlane * .99) continue;
        vec3 diff = viewPosAt(sUv, sd) - vp;
        float dist = length(diff);
        if (dist < 1e-4) continue;
        float rangeW = smoothstep(isViewmodel ? .35 : 3.2, .04, dist);
        float horizon = max(0., dot(n, diff / dist) - .10);
        occ += horizon * rangeW;
      }
      ao = 1. - clamp(occ * .36 * aaaShadows, 0., .80);

      // Sun-aligned screen-space contact shadows (skip on viewmodel hands to avoid self-shadow flicker)
      if (!isViewmodel && nDotL > .04) {
        float hit = 0.;
        float maxStep = clamp(d * .11, .35, 2.8);
        for (int i = 1; i <= 6; i++) {
          float frac = (float(i) + noise * .5) / 6.5;
          vec3 sp = vp + sunV * (frac * maxStep);
          vec2 sUv = projectViewPos(sp);
          if (any(lessThan(sUv, vec2(.002))) || any(greaterThan(sUv, vec2(.998)))) break;
          float sd = distanceAt(sUv);
          float rayZ = -sp.z;
          float dz = rayZ - sd;
          if (dz > .025 && dz < max(.28, maxStep * .48)) {
            hit = max(hit, (1. - frac * .48));
          }
        }
        contactShadow = 1. - hit * .68 * aaaShadows;
      }
    }

    // 3) AAA Micro-Shading: Directional Key/Shadow Contrast + GGX Specular + Cool Shadow Fill
    vec3 halfV = normalize(sunV + viewDir);
    float nDotH = max(dot(n, halfV), 0.);
    int matRow = int(round(texture(surfaces, uv).a));
    bool glossyMat = isWater || matRow == 15 || matRow == 16 || matRow == 20 || matRow == 21 || matRow == 24;
    float roughness = isWater ? .08 : glossyMat ? .22 : mix(.62, .38, smoothstep(.65, .98, upness));
    float a2 = roughness * roughness;
    float denom = nDotH * nDotH * (a2 - 1.) + 1.;
    float ggx = a2 / (3.14159 * denom * denom + 1e-4);
    float f0 = isWater ? .04 : glossyMat ? .20 : .035;
    float fresnel = f0 + (1. - f0) * pow(1. - nDotV, 5.);

    vec3 sunTint = mix(vec3(1.12, .94, .74), vec3(.55, .74, 1.08), aaaNight);
    vec3 shadowTint = mix(vec3(.56, .66, .84), vec3(.34, .40, .62), aaaNight);

    // Rich directional shadow contrast (darkens shadowed faces & contact crevices without lifting highlights!)
    float sunLit = smoothstep(-.12, .55, nDotL) * contactShadow;
    vec3 lightMod = mix(shadowTint * (.68 + .32 * ao), vec3(1.06, 1.01, .95), sunLit);
    col *= ao * mix(vec3(1.), lightMod, .38 + .42 * aaaShadows);
    col += sunTint * min(ggx, 4.0) * fresnel * nDotL * contactShadow * (isWater ? .42 : glossyMat ? .24 : .08);

    // 4) Selective Screen-Space Reflections + Grazing Sky Fresnel (never washes out diffuse stone/ground)
    if (aaaReflections > .005 && !isViewmodel) {
      vec3 reflDir = normalize(reflect(-viewDir, n));
      float grazing = pow(1. - nDotV, 3.2);
      float baseRefl = isWater ? .72 : glossyMat ? .42 : (upness > .75 ? .16 : .06);
      float reflMask = clamp((baseRefl + grazing * .34) * (1. - roughness * .6), 0., .76) * aaaReflections;
      if (reflMask > .015) {
        vec3 reflCol = analyticSky(reflDir, sunV, aaaNight) * .62;
        if (reflDir.z < .35) {
          float stride = clamp(d * .14, .45, 3.6);
          for (int i = 1; i <= 10; i++) {
            float t = (float(i) + noise * .45) / 10.5;
            vec3 sp = vp + reflDir * (t * t * stride * 5.2);
            if (sp.z >= -nearPlane) break;
            vec2 sUv = projectViewPos(sp);
            if (any(lessThan(sUv, vec2(.004))) || any(greaterThan(sUv, vec2(.996)))) break;
            float sd = distanceAt(sUv);
            float rayZ = -sp.z;
            float dz = rayZ - sd;
            if (dz > .02 && dz < max(.45, stride * .65)) {
              vec2 edge = smoothstep(vec2(0.), vec2(.08), sUv) * smoothstep(vec2(1.), vec2(.92), sUv);
              float ssrWeight = edge.x * edge.y * (1. - t * .5);
              reflCol = mix(reflCol, toLinear(sampleColor(sUv)) * .95, ssrWeight);
              break;
            }
          }
        }
        col = mix(col, reflCol, reflMask * (isWater ? .9 : .65));
      }
    }
  }

  // 5) Physical Atmosphere: Distant Aerial Perspective + Height Mist + Subtle Volumetric Sun Shafts
  if (aaaAtmosphere > .005 && !isViewmodel) {
    vec3 wRay = normalize((invViewProj * vec4(uv * 2. - 1., 1., 1.)).xyz);
    float sunAlign = max(dot(normalize(-ray), -sunV), 0.);
    float mie = pow(sunAlign, 8.) * .26 + pow(sunAlign, 48.) * .48;
    vec3 rayleighCol = mix(vec3(.24, .42, .68), vec3(.06, .09, .22), aaaNight);
    vec3 mieCol = mix(vec3(.92, .64, .36), vec3(.32, .48, .82), aaaNight);
    vec3 atmosCol = rayleighCol + mieCol * mie;

    if (!isSky) {
      // Keep foreground crisp (<14m); build cinematic atmospheric depth smoothly into the city horizon!
      float farDist = max(0., d - 14.);
      float distFactor = 1. - exp(-farDist * (.0036 + .0052 * aaaAtmosphere));
      float heightFactor = exp(-max(0., cameraWorldPos.y + wRay.y * d - 5.0) * .055);
      float fogAmt = clamp(distFactor * (.42 + .58 * heightFactor) * aaaAtmosphere, 0., .58);
      col = mix(col, atmosCol, fogAmt);
    } else {
      col += mieCol * pow(sunAlign, 20.) * .14 * aaaAtmosphere;
    }

    // Subtle volumetric crepuscular sun shafts when looking toward the sun
    if (sunV.z < -.08) {
      vec2 sunUv = projectViewPos(sunV * 10.);
      vec2 toSun = sunUv - uv;
      float sunDist = length(toSun);
      if (sunDist < 1.25) {
        float shaft = 0.;
        for (int i = 1; i <= 6; i++) {
          float t = (float(i) + noise * .5) / 6.8;
          vec2 sUv = clamp(uv + toSun * t * .52, vec2(.001), vec2(.999));
          float sd = distanceAt(sUv);
          shaft += smoothstep(farPlane * .55, farPlane * .92, sd) * (1. - t * .65);
        }
        shaft /= 6.;
        float radialFade = smoothstep(1.15, .05, sunDist);
        col += mieCol * shaft * radialFade * .14 * aaaAtmosphere * (1. - aaaNight * .45);
      }
    }
  }

  // 6) Balanced Filmic Contrast & Color Depth (avoids double-tonemap washout over post.mjs output)
  vec3 graded = col / (1. + max(col - vec3(.78), vec3(0.)) * .75);
  float lum = luma(graded);
  // Subtle S-curve contrast in linear space for punchy AAA blacks and rich color
  graded = clamp(graded * mix(.92, 1.06, smoothstep(.04, .65, lum)), 0., 1.);
  graded = mix(vec3(luma(graded)), graded, 1.12);
  vec3 outSrgb = toSrgb(graded);
  outSrgb += (noise - .5) / 210.;
  result = vec4(clamp(outSrgb, 0., 1.), 1.);
}`

// Physically-inspired Bokeh Depth of Field pass with smooth auto-focus & foreground protection.
export const dof = common + geometry + /* glsl */`
uniform float dofStrength, dofResolvedFocus, dofRange;

float cocAt(float d, bool isVm) {
  if (isVm) return 0.;
  float effD = min(d, farPlane * .95);
  float focus = max(1., dofResolvedFocus);
  float delta = abs(effD - focus);
  float sharpZone = max(.35, dofRange * .16);
  float raw = clamp((delta - sharpZone) / max(dofRange, 1.), 0., 1.);
  // Near-field blurs slightly faster than far-field for cinematic lens feel
  float nearBoost = effD < focus ? 1.25 : 1.0;
  return clamp(raw * nearBoost * dofStrength, 0., 1.);
}

void main() {
  vec3 center = sampleColor(uvScreen);
  if (dofStrength <= .004) { result = vec4(center, 1.); return; }
  vec4 info = texture(zBuffer, uvScreen);
  float d = distanceAt(uvScreen);
  int mask = int(round(info.g));
  bool isVm = (mask & 8) != 0 && d < 2.2;
  float centerCoc = cocAt(d, isVm);
  if (centerCoc <= .006) { result = vec4(center, 1.); return; }

  float maxRad = mix(2.5, 16.5, dofStrength) * centerCoc;
  vec2 texel = 1. / resolution;
  float ang0 = suiteHash(floor(uvScreen * resolution)) * 6.2831853;

  vec3 acc = center;
  float wSum = 1.;
  for (int i = 0; i < 16; i++) {
    float fi = float(i);
    float r = sqrt((fi + .5) / 16.) * maxRad;
    float a = ang0 + fi * 2.3999632;
    vec2 sUv = clamp(uvScreen + vec2(cos(a), sin(a)) * r * texel, vec2(.001), vec2(.999));
    vec4 sInfo = texture(zBuffer, sUv);
    float sd = distanceAt(sUv);
    bool sVm = (int(round(sInfo.g)) & 8) != 0 && sd < 2.2;
    if (sVm) continue;
    float sCoc = cocAt(sd, false);
    // Reject sharp foreground bleeding onto out-of-focus background
    float w = sd >= d - .35 ? 1. : smoothstep(.02, .25, sCoc);
    vec3 sc = sampleColor(sUv);
    // Creamy bokeh highlight boost
    float hi = 1. + smoothstep(.72, 1.0, luma(sc)) * centerCoc * .65;
    acc += sc * w * hi;
    wSum += w * hi;
  }
  vec3 blurred = acc / max(wSum, 1e-4);
  result = vec4(mix(center, blurred, smoothstep(.01, .16, centerCoc)), 1.);
}`
