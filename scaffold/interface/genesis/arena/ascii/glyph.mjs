// These routines are compiled into the original Symbols press for both the
// in-engine scene and a caller-supplied Three.js color buffer.
export const SURFACE_NORMAL = /* glsl */`
vec3 normalOf(uvec4 g) {
  vec2 xy = vec2(g.ba) / 127.5 - 1.;
  vec3 n = vec3(xy,1.-abs(xy.x)-abs(xy.y));
  n.xy -= sign(n.xy)*max(-n.z,0.);
  return n*inversesqrt(max(dot(n,n),1e-6));
}
`
export const STRUCTURAL_GLYPH = /* glsl */`
#ifdef STRUCTURAL_ASCII
#ifndef SUITE_INPUT
precision highp usampler2D;
uniform usampler2D surfaces;
uniform vec4 rayScale;
uniform sampler2D tForeground;
uniform bool uHasForeground;
vec3 eyeRay(vec2 q) { return vec3((q * 2. - 1. + rayScale.zw)*rayScale.xy, -1.); }
${SURFACE_NORMAL}
#endif
uniform usampler2D coordinates;
uniform sampler2D patterns, font, cloudMap;
uniform bool cloudSemantics;
uniform float uStructuralMix;
int glyphPhase(int style, vec2 plane, vec3 n, float bend, float seed) {
  vec2 c = floor(plane);
  float x = c.x, y = c.y, stagger = mod(y,2.);
  float r = h(c+seed*19.);
  float phase = x;
  if(style==0) phase = x+floor(y*.5);
  if(style==1) phase = y+floor(x*.25);
  if(style==2) phase = x+stagger*2.+floor(y*.5);
  if(style==3) phase = mod(x,2.)+2.*mod(y,2.);
  if(style==4) phase = mod(x,2.)+2.*stagger + floor(y*.5);
  if(style==5) phase = r*131.;
  if(style==6) phase = x+sign(n.z+.0001)*y;
  if(style==7) {
    vec2 t = mod(plane,8.)-4.;
    phase = atan(t.y,t.x+1e-5)*1.91 + length(t)*1.52;
  }
  if(style==8) phase = x*.5+floor(1.35*sin(plane.x*.61+seed)+y);
  if(style==9) phase = y+floor(h(vec2(x,seed))*8.)+sin(x*.6+y*.22);
  if(style==10) phase = h(floor(c/3.)+seed)*53.+r*1.7;
  if(style==11) phase = y+floor(sin(x*.9+y*.21)*1.65)+r;
  if(style==12) {
    vec2 p = mod(c,6.);
    phase = p.x==p.y ? 0. : p.x+p.y==5. ? 1. : p.x==0. ? 2. : 3.;
  }
  if(style==13) phase = abs(mod(x,6.)-3.)+floor(y*.5);
  if(style==14) phase = floor(abs(x-sin(y*.89)*2.-y*.7))+stagger;
  if(style==15) phase = r*51.;
  // A ridge changes the local structural stroke, never the lighting index.
  return int(floor(phase + floor((n.x-n.y)*1.36+.5) + min(3.,floor(bend*2.))));
}

// Project sharp depth breaks and creases onto the original alphabet's four
// directional strokes. Lighting changes never move the contour.
float crease(vec2 uv, uvec4 center, vec3 n, float depth) {
  uvec4 tap = texture(surfaces,uv);
  if (any(notEqual(tap.rg, center.rg))) return 1.;
  return max(clamp(abs(linearDepthAt(uv)-depth)/max(depth*.22,.05),0.,1.),
             1.-max(0.,dot(n,normalOf(tap))));
}
// Return -1 for a native cell, or the crisp coverage of one structural glyph.
// Categorical lookups use nearest sampling and never cross material borders.
float structuralInk(vec2 center, vec2 pixelUV, vec2 q, vec2 cellStep, uvec4 pixel, float depth,
                    out int family, out float bend, out vec2 coord, out vec2 contour, out int row) {
  family = -1; bend = 0.; coord = vec2(0.); contour = vec2(0.); row = -1;
  #ifndef SUITE_INPUT
    if (uHasForeground && (texture(tForeground,pixelUV).r < .999999 || texture(tForeground,center).r < .999999)) return -1.;
  #endif
  uvec4 g = texture(surfaces,center);
  row = int(g.r)+200*(int(g.g)-1);
  // Only visible, depth-tested cloud coverage owns catalog row 89.
  bool cloud = cloudSemantics && g.g==0u && pixel.g==0u &&
    texture(tDepth,center).r>.999999 && texture(tDepth,pixelUV).r>.999999 &&
    texture(cloudMap,center).a>.26 && texture(cloudMap,pixelUV).a>.16;
  if (cloud) row = 88;
  if (!cloud && (row < 0 || row >= 300 || any(notEqual(g.rg,pixel.rg)))) return -1.;
  vec2 halfStep = .56 * cellStep;
  ivec4 rule = ivec4(round(texelFetch(patterns,ivec2(0,row),0)*255.));
  family = int(round(texelFetch(patterns,ivec2(1,row),0).g*255.));
  vec3 n = normalOf(g);

  bend = max(length(n-normalOf(texture(surfaces,center+vec2(halfStep.x,0.)))),
                   length(n-normalOf(texture(surfaces,center+vec2(0.,halfStep.y)))));
  uvec4 packedUV = texture(coordinates,center);
  coord = vec2(packedUV.rg)+vec2(packedUV.ba)/256.;
  if(cloud) {
    vec2 gradient = vec2(texture(cloudMap,center+vec2(halfStep.x,0.)).a - texture(cloudMap,center-vec2(halfStep.x,0.)).a,
                         texture(cloudMap,center+vec2(0.,halfStep.y)).a - texture(cloudMap,center-vec2(0.,halfStep.y)).a);
    n = normalize(vec3(-gradient, .27));
    bend = length(gradient);
    coord = normalize(eyeRay(center)).xy * 14.;

  }
  vec2 plane = coord * vec2(rule.zw);
  // Stable material-space mixing. No temporal dither and no second print.
  if (uStructuralMix < 1. && h(floor(plane)+float(row)) >= uStructuralMix) return -1.;
  float seed = float(row+1);
  if(row==60 || row==70 || row==77) plane.x += sin(uTime*1.6+plane.y*.35)*.6;
  if(row>=80 && row<=83) plane += vec2(.86,row==82 ? 4. : .32)*uTime;
  if(row==84 || row==85 || row==94 || row==172) plane.y += uTime*5.;
  if(row==87 || row==96 || row==100 || row==102 || row==113) plane.y -= uTime*3.6;
  if(row==164 || row==179) plane += floor(uTime*8.);
  int j = glyphPhase(rule.y,plane,n,bend,seed);
  int count = max(1,rule.x);
  int index = int(mod(float(j),float(count)))+1;
  int glyph = int(round(texelFetch(patterns,ivec2(index,row),0).r*255.));
  ivec2 tile = ivec2(glyph%16,glyph/16)*ivec2(8,12);
  float ink = texelFetch(font,tile+ivec2(q*vec2(8,12)),0).r;
  if(rule.y==15) ink *= step(.25,h(floor(plane)));
  if (!cloud) {
    vec2 dx = vec2(halfStep.x,0.), dy = vec2(0.,halfStep.y);
    contour = vec2(crease(center+dx,g,n,depth)-crease(center-dx,g,n,depth),
                   crease(center+dy,g,n,depth)-crease(center-dy,g,n,depth));
  }
  return ink;
}
#endif
`
