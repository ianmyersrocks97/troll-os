export const fullscreen = /* glsl */`
void main() { gl_Position = vec4(position.xy, 0., 1.); }
`

export const resolveShader = /* glsl */`
uniform sampler2D source, depthInfo, surfaceInfo, paletteLut;
uniform highp usampler2D materialInfo;
uniform mat4 projection, cameraWorld, cameraView;
uniform vec4 lens;
uniform vec3 sun;
uniform vec2 planes;
uniform float texels, clockStep, clockTime, strength, waterStrength, shadeStrength, dither;
uniform float lineDarken, angleZScale, creaseBrighten, cloudShadowStrength, cloudShadowSpeed;
uniform int bands, debug;
uniform bool encoded, ortho, hasPalette;
uniform ivec2 sourceSize;
layout(location=0) out vec4 pixel;

const vec3 LUMA = vec3(.2126, .7152, .0722);
const int COUNT = SS * SS;
const int BAYER[16] = int[16](0,8,2,10,12,4,14,6,3,11,1,9,15,7,13,5);
const ivec2 CARDINAL[4] = ivec2[4](ivec2(1,0),ivec2(-1,0),ivec2(0,1),ivec2(0,-1));
const ivec2 NEIGHBOR[8] = ivec2[8](ivec2(1,0),ivec2(-1,0),ivec2(0,1),ivec2(0,-1),
  ivec2(1,1),ivec2(-1,1),ivec2(1,-1),ivec2(-1,-1));

struct Sample {
  vec3 rgb;
  vec3 n;
  float z;
  uint id;
  uint flags;
  uint mask;
  float manual;
  float importance;
};

bool onScreen(ivec2 p) { return all(greaterThanEqual(p,ivec2(0))) && all(lessThan(p,sourceSize)); }
vec2 pixelNdc(vec2 p) { return (p + .5) * 2. / vec2(sourceSize) - 1.; }
vec3 srgb(vec3 c) { return mix(c*12.92, 1.055*pow(max(c,vec3(0.)),vec3(.4166667))-.055, step(vec3(.0031308),c)); }
vec3 getColor(ivec2 p) {
  vec3 c = texelFetch(source, p, 0).rgb;
  return encoded ? c : srgb(c);
}
float readDepth(ivec2 p) { return texelFetch(depthInfo,p,0).r; }
float depthOrFar(float z) { return z > 0. ? z : planes.y; }
bool sky(float z) { return z >= planes.y; }
vec3 readNormal(vec3 n) { return n * inversesqrt(max(dot(n,n),1e-7)); }
uint row(vec4 g) { return g.a < -1.5 ? 511u : g.a < -.5 ? 510u : uint(round(g.a)); }
bool hasFlag(uint f, uint bit) { return (f & bit) != 0u; }
uint channelBits(float f) { return uint(round(max(f,0.))); }
bool bypass(vec4 data) { return hasFlag(channelBits(data.g),12u) || hasFlag(channelBits(data.a),8u); }
uvec4 infoFor(uint id) { return texelFetch(materialInfo,ivec2(int(id),0),0); }
Sample readSample(ivec2 p) {
  vec4 g = texelFetch(surfaceInfo,p,0);
  vec4 f = texelFetch(depthInfo,p,0);
  uint id = row(g);
  uvec4 info = infoFor(id);
  return Sample(getColor(p),readNormal(g.xyz),depthOrFar(f.r),id,
    channelBits(f.a) | info.g,channelBits(f.g),f.b,float(info.r)/128.);
}
vec3 viewAt(vec2 p, float z) {
  vec2 base = pixelNdc(p);
  return vec3(ortho ? (base - lens.zw) * lens.xy : (base + lens.zw) * lens.xy * z, -z);
}
vec3 worldAt(vec2 p, float z) { return (cameraWorld * vec4(viewAt(p,z),1.)).xyz; }
vec3 planeAt(vec2 center, vec3 plane, vec3 n) {
  vec3 origin = ortho ? viewAt(center,0.) : vec3(0.);
  vec3 ray = viewAt(center,1.) - origin;
  float denom = dot(ray,n);
  if (abs(denom)<.025) return plane;
  float t = dot(plane-origin,n)/denom;
  return t>planes.x ? origin+ray*t : plane;
}
vec2 projectWorld(vec3 w, out float z) {
  vec4 v = cameraView * vec4(w,1.);
  vec4 p = projection * v;
  z = -v.z;
  return (p.xy/max(p.w,1e-6)*.5 + .5) * vec2(sourceSize) - .5;
}
vec2 axisCoords(vec3 w, int axis) {
  return axis == 0 ? w.zy : axis == 1 ? w.xz : w.xy;
}
vec3 onPlane(vec2 coord, vec3 w, vec3 n, int axis) {
  vec2 d = coord - axisCoords(w, axis);
  vec3 delta;
  if (axis == 0) delta = vec3(-(d.y*n.y+d.x*n.z)/n.x,d.y,d.x);
  else if (axis == 1) delta = vec3(d.x,-(d.x*n.x+d.y*n.z)/n.y,d.y);
  else delta = vec3(d,-dot(d,n.xy)/n.z);
  return w + delta;
}

// Reproject the actual rendered texture, decals, and lighting to the centers of
// world texels. Validate color taps against the sample's plane and normals so a
// neighbor or gap never paints a different object.
vec3 projectedColor(vec3 at, Sample s, vec3 fallback) {
  float wanted;
  vec2 p = projectWorld(at,wanted);
  if (wanted <= planes.x || any(lessThan(p,vec2(-.5))) ||
      any(greaterThan(p,vec2(sourceSize)-.5))) return fallback;
  ivec2 origin = ivec2(floor(p));
  vec2 f = fract(p);
  vec2 sharp = smoothstep(vec2(.24),vec2(.76),f);
  vec4 targetView = cameraView * vec4(at,1.);
  float radius = max(.008,wanted*max(lens.x,lens.y)*2./float(sourceSize.y)*1.45);
  vec3 rgb = vec3(0.);
  float total = 0.;
  for (int i=0; i<4; i++) {
    ivec2 d = ivec2(i & 1, i >> 1);
    float weight = (d.x == 0 ? 1.-sharp.x : sharp.x) * (d.y == 0 ? 1.-sharp.y : sharp.y);
    if (weight < .002) continue;
    ivec2 pt = origin+d;
    if (!onScreen(pt)) continue;
    vec4 g = texelFetch(surfaceInfo,pt,0);
    if (row(g) != s.id || dot(s.n,readNormal(g.xyz)) < .81) continue;
    vec4 data = texelFetch(depthInfo,pt,0);
    if (bypass(data)) continue;
    float z = depthOrFar(data.r);
    if (sky(z)) continue;
    float planeError = abs(dot(viewAt(vec2(pt),z)-targetView.xyz,s.n));
    if (planeError > radius) continue;
    rgb += getColor(pt)*weight;
    total += weight;
  }
  return total > .02 ? rgb/total : fallback;
}

float bayer(ivec2 p) {
  ivec2 v = p & ivec2(3);
  return (float(BAYER[v.x + v.y*4])+.5)/16. - .5;
}

float cloudHash(vec2 p) { return fract(sin(dot(p,vec2(15.17,67.43)))*27413.35); }
float cloudNoise(vec2 p) {
  vec2 i = floor(p), f = fract(p);
  f = f*f*(3.-2.*f);
  return mix(mix(cloudHash(i),cloudHash(i+vec2(1,0)),f.x),
    mix(cloudHash(i+vec2(0,1)),cloudHash(i+1.),f.x),f.y);
}
float cloudShadow(vec3 w) {
  if (cloudShadowStrength<=0.) return 0.;
  vec2 at = w.xz*.105 + w.y*.023 + vec2(.92,.34)*cloudShadowSpeed*clockTime*.09;
  return smoothstep(.41,.78,cloudNoise(at)*.78+cloudNoise(at*2.19+4.1)*.22)*cloudShadowStrength;
}
vec3 shade(vec3 c, vec3 n, float noise, float cover) {
  float light = max(dot(n,sun),0.);
  float luma = dot(c,LUMA);
  float nBands = float(bands);
  float energy = clamp(light*.78 + smoothstep(.08,.74,luma)*.22-cover,0.,.9999);
  float band = floor(clamp(energy + noise*dither*.055,0.,.9999)*nBands)/(nBands-1.);
  vec3 cool = vec3(.69,.79,1.02), warm = vec3(1.11,1.024,.86);
  float highlight = step(.92,light)*smoothstep(.47,.87,luma);
  float cloudBand = step(cloudShadowStrength*.52,cover)*cloudShadowStrength;
  return mix(c, c * mix(cool,warm,band) * (1.-cloudBand*.60) + vec3(.06,.042,.018)*highlight, shadeStrength);
}

// For horizontal waters, mirror nearby scene color across the actual plane via
// a short, depth-tested screen trace. The source sky/water remains the fallback.
vec3 renderWater(Sample s,vec3 w,vec3 n,vec2 grid,vec3 c,out float foam,out float reflected) {
  foam = reflected = 0.;
  if (abs(n.y)<.68 || waterStrength<=0.) return c;
  vec3 surface = vec3(grid.x / texels,w.y,grid.y / texels);
  vec3 direction = ortho ? -cameraWorld[2].xyz : normalize(surface-cameraWorld[3].xyz);
  float fresnel = pow(1.-clamp(abs(direction.y),.05,1.),2.);
  float phase = floor((surface.z*4.8 + sin(surface.x*1.5)*.45 + clockStep*1.7)*4.)*.25;
  float wave = sin(phase*6.283185);
  vec3 r = normalize(reflect(direction,vec3(0.,1.,0.)) + vec3(wave*.045,0.,0.));
  vec3 reflection = c;
  #if MOBILE == 1
  const int steps = 4;
  #else
  const int steps = 7;
  #endif
  for (int j=0; j<steps; j++) {
    float reach = .22 * exp2(float(j)*.9);
    float wanted;
    vec2 px = projectWorld(surface + r * reach,wanted);
    ivec2 q = ivec2(floor(px+.5));
    if (wanted<planes.x || !onScreen(q)) break;
    float hit = depthOrFar(readDepth(q));
    uint id = row(texelFetch(surfaceInfo,q,0));
    if (!sky(hit) && id != s.id && !hasFlag(infoFor(id).g,1u) &&
        abs(wanted-hit) < .12 + reach*.36 &&
        worldAt(vec2(q),hit).y > w.y+.018) {
      reflection = getColor(q)*vec3(.81,.92,1.);
      reflected = fresnel * (1.-.6*float(j)/float(steps));
      break;
    }
  }
  for (int j=0; j<4; j++) {
    float wanted;
    vec2 p = projectWorld(surface + vec3(vec2(CARDINAL[j])*(.16+.075*wave),0.).xzy,wanted);
    ivec2 q = ivec2(floor(p+.5));
    if (!onScreen(q)) continue;
    uint id = row(texelFetch(surfaceInfo,q,0));
    if (id == s.id || hasFlag(infoFor(id).g,1u)) continue;
    float z = depthOrFar(readDepth(q));
    if (!sky(z) && abs(z-wanted)<.34 && abs(worldAt(vec2(q),z).y-w.y)<.26) foam = 1.;
  }
  float crest = step(.82,wave)*(.045+.056*fresnel);
  float breakup = step(.20,fract(sin(dot(floor(grid*.27),vec2(12.9898,78.233)))*43758.5453));
  c = mix(c,reflection,reflected*.67*waterStrength);
  c += vec3(.18,.35,.39)*crest*waterStrength;
  c = mix(c,vec3(.67,.86,.86),foam*breakup*(.32+.23*step(.1,wave))*waterStrength);
  return c;
}

float edgeTolerance(vec3 p, vec3 n) {
  vec3 eye = ortho ? vec3(0.,0.,1.) : normalize(-p);
  float grazing = 1.-clamp(abs(dot(n,eye)),0.,1.);
  return max(.021,-p.z*.015)*(1.+grazing*angleZScale);
}

// Only mark the back side of a depth edge. The line uses the closest visible
// neighbor's color so adjoining surfaces never borrow the background color.
vec3 edgeAndCrease(ivec2 origin, float depth, vec3 normal, vec3 center, vec3 c, out float line, out float ridge) {
  float edgeDepth = depth;
  ivec2 outside = origin;
  vec4 directional = vec4(0.);
  bvec4 continuous = bvec4(false);
  float tolerance = edgeTolerance(center,normal);
  for (int i=0;i<8;i++) {
    ivec2 q = origin + NEIGHBOR[i]*SS;
    if (!onScreen(q)) continue;
    vec4 d = texelFetch(depthInfo,q,0);
    if (d.r<=0. || bypass(d)) continue;
    vec3 neighbor = viewAt(vec2(q),d.r);
    float dz = depth-d.r;
    float residual = abs(dot(neighbor-center,normal));
    if (d.r<edgeDepth && (sky(depth) || (dz>tolerance && residual>tolerance))) {
      edgeDepth = d.r;
      outside = q;
    }
    // Flat faces can be adjacent to a convex crease, but a depth break must
    // never produce a false highlight along the silhouette of a separate mesh.
    if (i<4 && !sky(depth) && abs(dz)<tolerance*2. && residual<tolerance*1.35) {
      vec3 n = readNormal(texelFetch(surfaceInfo,q,0).xyz);
      directional[i] = i<2 ? n.x : n.y;
      continuous[i] = true;
    }
  }
  vec2 curvature = vec2(continuous.x && continuous.y ? directional.x-directional.y : 0.,
    continuous.z && continuous.w ? directional.z-directional.w : 0.);
  float crease = max(abs(curvature.y),abs(curvature.x));
  ridge = max(curvature.x,curvature.y)>0. ? smoothstep(.14,.55,crease) : 0.;
  line = outside==origin ? 0. : 1.;
  vec3 result = c*mix(1.,creaseBrighten,ridge);
  if (line>0. && lineDarken<1.) result = getColor(outside)*lineDarken;
  return result;
}

void main() {
  ivec2 cell = ivec2(gl_FragCoord.xy);
  ivec2 block = cell * SS;
  Sample samples[COUNT];
  float ranks[COUNT];
  vec3 mean = vec3(0.), normalSum = vec3(0.);
  float nearest = planes.y, farthest = 0.;
  int front = 0;
  for (int i=0; i<COUNT; i++) {
    ivec2 p = block+ivec2(i%SS,i/SS);
    Sample s = readSample(p);
    samples[i] = s;
    mean += s.rgb;
    if (!sky(s.z)) normalSum += s.n;
    if (s.z < nearest) { nearest = s.z; front = i; }
    farthest = max(s.z,farthest);
    ranks[i] = dot(s.rgb,LUMA);
  }
  mean /= float(COUNT);
  vec3 averageNormal = normalize(normalSum + vec3(.00001));
  // Exact median luma, used only as the fallback when the block carries no detail.
  for (int i=1; i<COUNT; i++) {
    float value = ranks[i];
    for (int j=i; j>0; j--) {
      if (ranks[j-1]<=value) break;
      ranks[j] = ranks[j-1];
      ranks[j-1] = value;
    }
  }
  float median = (ranks[COUNT/2] + ranks[COUNT/2-1])*.5;
  float medianGap = ranks[COUNT/2]-ranks[COUNT/2-1];
  Sample nearSample = samples[front];
  vec3 frontPoint = viewAt(vec2(block+ivec2(front%SS,front/SS)),nearSample.z);
  float jump = edgeTolerance(frontPoint,nearSample.n), separation = 0.;
  if (!sky(nearest) && farthest-nearest > jump) {
    for (int i=0; i<COUNT; i++) {
      vec3 v = viewAt(vec2(block+ivec2(i%SS,i/SS)),samples[i].z);
      separation = max(separation,abs(dot(v-frontPoint,nearSample.n)));
    }
  }
  bool silhouette = !sky(nearest) && farthest-nearest>jump && (sky(farthest) || separation>jump);
  int winner = 0;
  float best = -1e5, detail = 0., isCrease = 0.;
  for (int i=0; i<COUNT; i++) {
    Sample s = samples[i];
    vec2 g = vec2(i%SS,i/SS)+.5-vec2(float(SS)*.5);
    float crease = sky(s.z) ? 0. : max(0.,1.-dot(s.n,averageNormal));
    vec3 delta = s.rgb-mean;
    float lum = abs(dot(delta,LUMA));
    vec3 chroma = delta-dot(delta,LUMA);
    float contrast = max(lum,length(chroma)*.48);
    float agreement = 1.-smoothstep(.045,.14,medianGap);
    float salience = smoothstep(.085,.31,contrast)*strength*s.importance;
    salience *= s.id == nearSample.id ? agreement : 1.;
    float ink = mix(salience,max(salience,s.manual),strength);
    float score = -abs(dot(s.rgb,LUMA)-median)-.05*length(chroma)-.003*dot(g,g)
      + 2.8*ink + 6.*smoothstep(.11,.48,crease);
    if (silhouette && !sky(s.z)) {
      vec3 v = viewAt(vec2(block+ivec2(i%SS,i/SS)),s.z);
      bool sameFront = abs(dot(v-frontPoint,nearSample.n)) <= jump;
      score += sameFront ? 11. : 0.;
    }
    if (score > best) { best=score; winner=i; detail=ink; isCrease=crease; }
  }
  Sample picked = samples[winner];
  ivec2 screenPoint = block+ivec2(winner%SS,winner/SS);
  vec3 col = picked.rgb;
  bool protectedDetail = hasFlag(picked.flags,8u) || hasFlag(picked.mask,12u);
  float coverage = protectedDetail ? 0. : 1.;
  float foam = 0., reflected = 0., cover = 0., line = 0., ridge = 0.;
  ivec2 ditherPoint = cell;
  // Evaluate derivatives uniformly. Clamp plane derivatives at discontinuities,
  // where the selected subpixel and its dominant axis may differ across lanes.
  vec3 selectedPoint = viewAt(vec2(screenPoint),picked.z);
  vec2 center = vec2(block)+(float(SS)-1.)*.5;
  vec3 centerPoint = planeAt(center,selectedPoint,picked.n);
  vec3 w = (cameraWorld * vec4(centerPoint,1.)).xyz;
  vec3 n = readNormal(mat3(cameraWorld)*picked.n);
  vec3 a = abs(n);
  int axis = a.y >= max(a.x,a.z) ? 1 : a.x > a.z ? 0 : 2;
  vec2 coord = axisCoords(w,axis)*texels;
  vec2 footprint = fwidth(coord);
  if (!sky(picked.z) && !protectedDetail) {
    float projectedTexel = picked.z*max(lens.x,lens.y)*2.*float(SS)*texels/float(sourceSize.y);
    if (ortho) projectedTexel /= picked.z;
    footprint = clamp(footprint,vec2(.035),vec2(max(.035,projectedTexel*2.5)));
    vec2 base = floor(coord-.5)+.5;
    vec2 sharpMix = smoothstep(vec2(.5)-min(footprint*.5,vec2(.5)),
      vec2(.5)+min(footprint*.5,vec2(.5)),coord-base);
    float mip = smoothstep(.8,1.8,max(max(footprint.x,footprint.y),projectedTexel));
    vec3 original = col;
    if (mip < .997) {
      vec3 filtered = vec3(0.);
      for (int i=0; i<4; i++) {
        vec2 d = vec2(i&1,i>>1);
        float weight = (d.x < .5 ? 1.-sharpMix.x : sharpMix.x) * (d.y < .5 ? 1.-sharpMix.y : sharpMix.y);
        if (weight < .001) continue;
        filtered += projectedColor(onPlane((base+d)/texels,w,n,axis),picked,col)*weight;
      }
      col = mix(filtered,col,mip);
    }
    float keep = max(smoothstep(.25,.76,detail),max(silhouette ? .52 : 0.,smoothstep(.16,.48,isCrease)*.48));
    if (picked.id == 511u && picked.manual < .01 && !silhouette) keep *= .14;
    col = mix(col,original,keep);
    // For distant continuous surfaces, integrate the gathered samples over the
    // logical pixel footprint while leaving geometric and high contrast ink intact.
    col = mix(col,mean,mip*(1.-keep)*(silhouette ? 0. : .78));
    ditherPoint = ivec2(floor(coord));
    float noise = bayer(ditherPoint);
    cover = cloudShadow(onPlane((floor(coord)+.5)/texels,w,n,axis));
    col = shade(col,n,noise,cover);
    if (hasFlag(picked.flags,1u)) col = renderWater(picked,w,n,floor(w.xz*texels)+.5,col,foam,reflected);
  }
  if (!protectedDetail && (lineDarken<1. || creaseBrighten>1. || debug==6)) {
    col = edgeAndCrease(block+ivec2(SS/2),picked.z,picked.n,centerPoint,col,line,ridge);
  }
  if (hasPalette && coverage>0.) {
    vec3 q = floor(clamp(col + bayer(ditherPoint)*dither*.09,0.,.9999)*32.);
    col = texelFetch(paletteLut,ivec2(int(q.r+32.*q.b),int(q.g)),0).rgb;
  } else if (dither>0. && coverage>0.) {
    col = floor(clamp(col+bayer(ditherPoint)*dither*.05,0.,.9999)*31.+.5)/31.;
  }
  if (debug == 1) col = vec3(1.-clamp(log2(picked.z+1.)/log2(planes.y+1.),0.,1.));
  if (debug == 2) col = sky(picked.z) ? vec3(0.) : picked.n*.5+.5;
  if (debug == 3) col = vec3(silhouette ? 1. : 0.,clamp(isCrease,0.,1.),clamp(detail,0.,1.));
  if (debug == 4) col = vec3(protectedDetail ? 1. : 0.,coverage,foam);
  if (debug == 5) col = vec3(foam,reflected,hasFlag(picked.flags,1u) ? .6 : 0.);
  if (debug == 6) col = vec3(line,ridge,0.);
  if (debug == 7) col = vec3(cover);
  pixel = vec4(clamp(col,0.,1.), debug != 0 ? 1. : coverage);
}
`

export const presentShader = /* glsl */`
uniform sampler2D resolved, source, protectMask, foregroundDepth, depthInfo;
uniform ivec2 outputOrigin, sourceSize, sourceOrigin, logicalSize, _PixelPanOffset;
uniform int scale;
uniform bool hasMask, hasForeground, encoded, reversed, keepCoverage, preserveAlpha;
layout(location=0) out vec4 color;
vec3 srgb(vec3 c) { return mix(c*12.92, 1.055*pow(max(c,vec3(0.)),vec3(.4166667))-.055, step(vec3(.0031308),c)); }
void main() {
  ivec2 p = ivec2(gl_FragCoord.xy) - outputOrigin + sourceOrigin;
  ivec2 cell = clamp((p+_PixelPanOffset)/scale,ivec2(0),logicalSize-1);
  vec4 square = texelFetch(resolved,cell,0);
  vec2 uv = (vec2(p)+.5)/vec2(logicalSize*scale);
  ivec2 ss = clamp(ivec2(uv*vec2(sourceSize)),ivec2(0),sourceSize-1);
  vec4 features = texelFetch(depthInfo,ss,0);
  float mask = hasMask ? texture(protectMask,uv).r : 0.;
  if ((int(round(features.g)) & 12) != 0 || (int(round(features.a)) & 8) != 0) mask = 1.;
  if (hasForeground) {
    float z = texture(foregroundDepth,uv).r;
    if (reversed ? z > .000001 : z < .999999) mask = 1.;
  }
  float amount = square.a * (1.-mask);
  vec3 rgb = square.rgb;
  if (amount < .9999) {
    vec3 original = texture(source,uv).rgb;
    if (!encoded) original = srgb(original);
    rgb = mix(original,rgb,amount);
  }
  float alpha = keepCoverage ? amount : preserveAlpha ? texelFetch(source,ss,0).a : 1.;
  color = vec4(rgb,alpha);
}
`
